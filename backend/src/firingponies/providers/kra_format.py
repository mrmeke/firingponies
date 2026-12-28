"""Turn Korea Racing Authority records into canonical races.

Field names come from the official Swagger specifications on data.go.kr, read on 28 December 2026, and were
checked against real responses from all four tracks. Three things differ from what one might assume:

- Seoul, Busan and Yeongcheon publish running times at each point. Jeju publishes the time *for the last* 600 m
  and 200 m, so those are subtracted from the finishing time.
- ``ord`` above 90 is not a finishing position. It says why there is none.
- Career totals on a race card (``rcCntT``, ``ord1CntT`` and so on) are as of the day the card is *requested*.
  On an old card they include every later race, so they are look-ahead bias and are never read here.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from ..orm import Coverage, Discipline, OddsKind, PoolType, RaceStatus
from .base import (
    OddsRecord,
    PayoutRecord,
    PoolTotalRecord,
    RaceRecord,
    RunnerRecord,
    SectionalRecord,
)

KST = ZoneInfo("Asia/Seoul")
YARDS = 1 / 0.9144
LBS = 2.2046226

MEETS = {1: "Seoul", 2: "Jeju", 3: "Busan-Gyeongnam", 4: "Yeongcheon"}
MEET_NAMES = {"서울": 1, "제주": 2, "부산경남": 3, "부경": 3, "영천": 4}

SEX = {"수": "H", "거": "G", "암": "F"}
GOING = {"건조": "dry", "양호": "good", "다습": "humid", "포화": "saturated", "불량": "poor"}
WEATHER = {"맑음": "clear", "흐림": "cloudy", "비": "rain", "눈": "snow", "강풍": "strong wind", "안개": "fog"}
WEIGHTS = {"핸디캡": "handicap", "별정": "set weights with penalties", "마령": "weight for age"}
CLASS_PREFIX = {"국": "Korean-bred", "혼": "open to imports", "제": "Jeju pony", "한": "Halla horse", "": "all origins"}

# Codes above 90. A horse that was pulled up or disqualified did start. The others did not.
STARTED_NOT_PLACED = {91: "disqualified", 92: "pulled_up"}
NOT_STARTED = {93: "excluded_at_start", 94: "withdrawn", 95: "entry_cancelled"}
RACE_OFF = {96, 97, 98, 99}
ODDS_CAP = 9999.9  # the feed's largest printable value, not a price

# Order of the points round the track. Corner distances are not published, so they carry no distance.
CALLS = ["S1F", "C1", "C2", "G8F", "G6F", "C3", "G4F", "G3F", "C4", "G2F", "G1F"]
METRES_FROM_HOME = {"G8F": 1600, "G6F": 1200, "G4F": 800, "G3F": 600, "G2F": 400, "G1F": 200}

POOLS = {
    "단식": PoolType.WIN, "단승식": PoolType.WIN, "연식": PoolType.PLACE, "연승식": PoolType.PLACE,
    "복식": PoolType.QUINELLA, "복승식": PoolType.QUINELLA, "쌍식": PoolType.EXACTA, "쌍승식": PoolType.EXACTA,
    "복연": PoolType.QUINELLA_PLACE, "복연승식": PoolType.QUINELLA_PLACE, "삼복": PoolType.TRIO,
    "삼복승식": PoolType.TRIO, "삼쌍": PoolType.TRIFECTA, "삼쌍승식": PoolType.TRIFECTA,
}  # fmt: skip
# Turnover fields of raceInfo_1. The specification and the names disagree on two of them, so the
# specification's own Korean labels are followed.
SALES = {
    "winAmt": "win", "plcAmt": "place", "qnlAmt": "quinella", "exaAmt": "quinella place", "qplAmt": "exacta",
    "tlaAmt": "trio", "triAmt": "trifecta", "totalAmt": "total",
}  # fmt: skip


def number(value, positive: bool = False) -> float | None:
    """A number, or None for blanks and dashes. With ``positive``, zero also means "not given"."""
    text = str(value if value is not None else "").replace(",", "").strip()
    try:
        x = float(text)
    except ValueError:
        return None
    return None if positive and x <= 0 else x


def whole(value) -> int | None:
    x = number(value)
    return None if x is None else int(x)


def code(value, width: int) -> str | None:
    """Identity numbers sometimes arrive as integers with their leading zeros lost."""
    text = str(value if value is not None else "").strip()
    return text.zfill(width) if text.strip("0-") else None


def seconds(value) -> float | None:
    """'1:16.6' or 76.6."""
    text = str(value if value is not None else "").strip()
    if m := re.fullmatch(r"(\d+):(\d{1,2}(?:\.\d+)?)", text):
        return int(m[1]) * 60 + float(m[2])
    return number(text, positive=True)


def body_weight(value) -> tuple[float | None, float | None]:
    """'488(-6)' is 488 kg, six kilos down."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:\(\s*([+-]?\d+(?:\.\d+)?)?\s*\))?\s*", str(value or ""))
    if not m or float(m[1]) <= 0:
        return None, None
    return float(m[1]), number(m[2])


def clean_name(value) -> str | None:
    """Drop a leading origin tag such as '[부산경남]'."""
    return re.sub(r"^\s*\[[^\]]*\]\s*", "", str(value or "")).strip() or None


def clock(value) -> time | None:
    """'출발 :17:58', '17:58' or '1758'."""
    m = re.search(r"([01]?\d|2[0-3]):?([0-5]\d)\s*$", str(value or "").strip())
    return time(int(m[1]), int(m[2])) if m else None


def going(value) -> str | None:
    text = str(value or "").strip()
    for ko, en in GOING.items():
        if text.startswith(ko):
            moisture = re.search(r"\d+\s*%", text)
            return f"{en} ({moisture[0]})" if moisture else en
    return text or None


def race_class(value) -> tuple[str | None, float | None, str]:
    """('Korean-bred, grade 5', 2.0, prefix). Level runs from 1 (grade 6) to 7 (open)."""
    text = str(value or "").replace(" ", "")
    prefix = text[:1] if text[:1] in CLASS_PREFIX else ""
    if m := re.search(r"([1-6])등급", text):
        return f"{CLASS_PREFIX[prefix]}, grade {m[1]}", 7.0 - int(m[1]), prefix
    if re.search(r"OPEN|오픈", text, re.I):
        return f"{CLASS_PREFIX[prefix]}, open", 7.0, prefix
    return (text or None), None, prefix


def restrictions(row: dict) -> str | None:
    weights = str(row.get("budam") or "")
    weights = next((en + weights[len(ko) :] for ko, en in WEIGHTS.items() if weights.startswith(ko)), weights)
    age = str(row.get("ageCond") or "")
    age = "any age" if age == "연령오픈" else re.sub(r"세이상", "+ years", re.sub(r"세이하", " years or less", age))
    rating = str(row.get("prizeCond") or "")
    rating = rating if re.fullmatch(r"R\d+~\d*", rating) else ""
    return " · ".join(x.replace("세", " years").strip() for x in (age, weights, rating) if x.strip("- ")) or None


def meet_number(value) -> int:
    text = str(value).strip()
    return int(text) if text.isdigit() else MEET_NAMES[text]


def race_key(row: dict) -> tuple[int, date, int]:
    day = re.sub(r"\D", "", str(row["rcDate"]))
    return meet_number(row["meet"]), datetime.strptime(day, "%Y%m%d").date(), int(row["rcNo"])


def race_id(key: tuple[int, date, int]) -> str:
    return f"{key[0]}-{key[1]:%Y%m%d}-{key[2]:02d}"


def calls_from_row(row: dict, meet: int, metres: float | None, finish: float | None) -> list[SectionalRecord]:
    """Each runner's own times and positions at the published points."""
    times: dict[str, float | None] = {}
    if meet == 2:
        times["S1F"] = seconds(row.get("jeS1fTime"))
        for p in ("G3F", "G1F"):
            last = seconds(row.get(f"je{p.replace('F', 'f')}Time"))
            times[p] = finish - last if last and finish and finish > last else None
    else:
        side = "se" if meet == 1 else "bu"
        for p in ("S1F", "G8F", "G6F", "G4F", "G3F", "G2F", "G1F"):
            times[p] = seconds(row.get(f"{side}{p.replace('F', 'f')}AccTime"))
        if meet == 1:
            for i in range(1, 5):
                times[f"C{i}"] = seconds(row.get(f"se_{i}cAccTime"))
    spots: dict[str, int | None] = {}
    for p in ("S1F", "G8F", "G6F", "G4F", "G3F", "G2F", "G1F"):
        side = "sj" if meet in (1, 2) else "bu"
        spots[p] = whole(number(row.get(f"{side}{p.replace('F', 'f')}Ord"), positive=True))
    for i in range(1, 5):
        spots[f"C{i}"] = whole(number(row.get(f"sj_{i}cOrd"), positive=True))
    return build_calls(times, spots, metres, finish)


def build_calls(times: dict, spots: dict, metres: float | None, finish: float | None) -> list[SectionalRecord]:
    out, before = [], 0.0
    for i, p in enumerate(CALLS, 1):
        t, pos = times.get(p), spots.get(p)
        if p == "S1F":
            at = 200.0
        else:
            at = metres - METRES_FROM_HOME[p] if metres and p in METRES_FROM_HOME else None
        # A point before the start, or a clock running backwards, is a filler or a typing error.
        if at is not None and at <= 0:
            continue
        if t is not None and (t <= before or (finish and t >= finish)):
            t = None
        before = t or before
        if t is None and pos is None:
            continue
        out.append(SectionalRecord(i, round(at * YARDS, 1) if at else None, round(t, 2) if t else None, pos))
    return out


def runner_from_row(row: dict, meet: int, post: datetime, known: datetime, result_at: datetime) -> RunnerRecord | None:
    """One runner from raceResult_3, RaceDetailResult_1 or entrySheet_2, which share field names."""
    horse = code(row.get("hrNo"), 7)
    if horse is None:
        return None
    status = whole(row.get("ord")) or 0
    finish = seconds(row.get("rcTime"))
    metres = number(row.get("rcDist"), positive=True)
    weight, change = body_weight(row.get("wgHr"))
    ran = 0 < status <= 90 or status in STARTED_NOT_PLACED
    kg = number(row.get("wgBudam"), positive=True)
    program = whole(row.get("chulNo"))
    off = None
    if status in NOT_STARTED:
        # The record gives the reason but not the hour. A horse excluded at the gate goes after betting opens.
        off = {93: post, 94: post - timedelta(hours=1), 95: post - timedelta(days=1)}[status]
    h = RunnerRecord(
        horse_id=horse,
        horse_name=clean_name(row.get("hrName")) or horse,
        known_at=known,
        known_at_imputed=True,
        program_number=str(program) if program else None,
        post_position=program,  # Korean horses start from the stall that matches their number
        age=whole(re.sub(r"\D", "", str(row.get("age") or "")) or None),
        sex=SEX.get(str(row.get("sex") or "").strip()),
        weight_lbs=round(kg * LBS, 1) if kg else None,
        official_rating=number(row.get("rating"), positive=True),
        body_weight_kg=weight,
        body_weight_change_kg=change,
        equipment=(str(row.get("hrTool") or "").strip("- ") or None),
        jockey_id=code(row.get("jkNo"), 6),
        jockey_name=clean_name(row.get("jkName")),
        trainer_id=code(row.get("trNo"), 6),
        trainer_name=clean_name(row.get("trName")),
        owner_id=code(row.get("owNo"), 6),
        owner_name=clean_name(row.get("owName")),
        scratched_at=off,
        has_result=ran,
        finish_position=status if 0 < status <= 90 else None,
        finish_time_s=finish if ran else None,
        outcome=STARTED_NOT_PLACED.get(status) or NOT_STARTED.get(status),
    )
    if ran:
        h.sectionals = row["_calls"] if "_calls" in row else calls_from_row(row, meet, metres, finish)
        win = number(row.get("winOdds"), positive=True)
        if win and win < ODDS_CAP:
            h.odds.append(OddsRecord(OddsKind.FINAL, win, result_at, captured_at_imputed=True))
    return h


def parse_dividend(pool, text) -> list[tuple[PoolType, str, float]]:
    """'⑪③⑥-1077.1' in the trifecta pool is horses 11, 3 and 6 paying 1,077.1. A place entry lists several."""
    kind = POOLS.get(str(pool).strip())
    if kind is None:
        return []
    out = []
    for horses, paid in re.findall(r"([①-⑳]+)\s*-\s*([\d,]+(?:\.\d+)?)", str(text or "")):
        nums = [ord(c) - 0x2460 + 1 for c in horses]
        value = number(paid, positive=True)
        if value:
            out.append((kind, "-".join(map(str, nums)), value))
    return out


def build_races(
    rows: Iterable[dict],
    cards: Iterable[dict] = (),
    overview: Iterable[dict] = (),
    starts: Iterable[dict] = (),
    dividends: Iterable[dict] = (),
    source_url: str | None = None,
) -> list[RaceRecord]:
    """Combine result rows with whatever else is known about the same races."""
    results, card_rows = defaultdict(list), defaultdict(list)
    for r in rows:
        results[race_key(r)].append(r)
    for r in cards:
        card_rows[race_key(r)].append(r)
    info = {race_key(r): r for r in overview}
    gate = {race_key(r): r for r in starts}
    paid = defaultdict(list)
    for r in dividends:
        paid[race_key(r)].extend(parse_dividend(r.get("pool"), r.get("odds")))
    out = []
    for key in sorted(set(results) | set(card_rows)):
        rec = _race(key, results[key], card_rows[key], info.get(key, {}), gate.get(key, {}), paid[key], source_url)
        if rec:
            out.append(rec)
    return out


def _race(key, rows, card, info, gate, paid, url) -> RaceRecord | None:
    meet, day, no = key
    head = {**(card[0] if card else {}), **{k: v for k, v in (rows[0] if rows else {}).items() if v not in (None, "")}}
    scheduled = clock(gate.get("schStTime")) or clock((card[0] if card else head).get("stTime"))
    post = datetime.combine(day, scheduled or time(12), KST).astimezone(UTC)
    known, result_at = post - timedelta(days=2), post + timedelta(minutes=20)
    actual = clock(gate.get("stTime"))

    by_horse = {}
    for r in [*card, *rows]:  # a result row replaces the card row for the same horse
        h = runner_from_row(r, meet, post, known, result_at)
        if h:
            by_horse[h.horse_id] = h
    runners = sorted(by_horse.values(), key=lambda h: h.post_position or 99)
    if not runners:
        return None
    codes = [whole(r.get("ord")) or 0 for r in rows]
    placed = [h for h in runners if h.finish_position]
    winners = [h for h in placed if h.finish_position == 1]
    for h in winners:
        h.dead_heat = len(winners) > 1
    off = bool(rows) and not any(h.has_result for h in runners) and any(c > 90 for c in codes)
    status = RaceStatus.CANCELLED if off else RaceStatus.OFFICIAL if winners else RaceStatus.SCHEDULED

    # The official number of runners is sometimes left at the number declared.
    dusu, started = whole(head.get("dusu")), sum(h.scratched_at is None for h in runners)
    # Before the race, a card is complete when it lists every horse declared.
    whole_card = dusu == len(runners)
    if dusu == len(runners):
        dusu = started
    name, level, prefix = race_class(head.get("rank"))
    pony = prefix in ("제", "한") or meet == 2
    metres = number(head.get("rcDist"), positive=True)
    prizes = [number(head.get(f"chaksun{i}")) for i in range(1, 6)]
    if status is RaceStatus.OFFICIAL and not any(k is PoolType.WIN for k, _, _ in paid):
        # The winner's final win odds are its official dividend.
        paid = [*paid, *((PoolType.WIN, h.program_number, h.odds[0].decimal_odds) for h in winners if h.odds)]
    title = str(head.get("rcName") or "").strip("- ")
    return RaceRecord(
        race_id=race_id(key),
        track_id=str(meet),
        track_name=MEETS[meet],
        track_country="KOR",
        race_date=day,
        race_number=no,
        post_time=post,
        timezone_uncertain=scheduled is None,
        actual_start=datetime.combine(day, actual, KST).astimezone(UTC) if actual else None,
        breed={"제": "jeju pony", "한": "halla horse"}.get(prefix, "jeju pony" if pony else "thoroughbred"),
        discipline=Discipline.PONY if pony else Discipline.THOROUGHBRED,
        coverage=Coverage.COMPLETE if rows or whole_card else Coverage.UNVERIFIED,
        official_starters=dusu,
        surface="dirt",  # every Korean track races on sand
        distance_yards=round(metres * YARDS) if metres else None,
        going=going(info.get("track") or head.get("track")),
        weather=WEATHER.get(w := str(info.get("weather") or head.get("weather") or "").strip(), w or None),
        race_class=" · ".join(x for x in (name, None if title in ("", "일반") else title) if x) or None,
        class_level=level,
        restrictions=restrictions(head),
        first_prize=prizes[0],
        purse=sum(prizes) if all(p is not None for p in prizes) else None,
        currency="KRW",
        source_url=url,
        status=status,
        known_at=known,
        known_at_imputed=True,
        result_known_at=result_at if winners else None,
        result_known_at_imputed=True,
        runners=runners,
        payouts=[PayoutRecord(k, c, v, result_at) for k, c, v in paid] if winners else [],
        pool_totals=[
            PoolTotalRecord(pool, amount, True, result_at, "KRW")
            for field_, pool in SALES.items()
            if (amount := number(info.get(field_), positive=True))
        ],
    )
