"""Results from about 35 countries since 2015: a public Kaggle dataset, mostly Britain and Ireland.

Source: kaggle.com/datasets/deltaromeo/horse-racing-results-ukireland-2015-2025, file ``raceform.parquet``.

Kept out on purpose:
- RPR and TS, which are Racing Post's own ratings, and its race comments;
- French and Korean races, which come from better sources here and would count twice.

Read with care:
- race numbers are reused: about 700 stand for two or more different races, so a race is known by its number,
  date, course and off time together;
- country codes stop on 15 October 2025. After that a bare name is looked up among the names tagged before, and a
  course that cannot be placed is left out. The all-weather tag also stops meaning much abroad, where it is
  attached to dirt tracks, so there the surface is left empty unless the race name states it;
- off times use a 12-hour clock, and British time even abroad. Britain and Ireland can be worked out. Elsewhere
  the hour is uncertain, so results there count as known only once the day is over;
- beaten horses' times are worked out by the source from the distances between them, not measured;
- the starting price is a bookmakers' price fixed at the off. It is never available earlier.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from itertools import groupby
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

from ..config import get_settings
from ..orm import Coverage, Discipline, OddsKind, RaceStatus
from .base import Capability, Licence, LicenceStatus, OddsRecord, RaceProvider, RaceRecord, RunnerRecord

URL = "https://www.kaggle.com/datasets/deltaromeo/horse-racing-results-ukireland-2015-2025"
LONDON = ZoneInfo("Europe/London")
SKIP = ("FR", "KOR")
COUNTRIES = {
    "": "GBR", "IRE": "IRL", "HK": "HKG", "USA": "USA", "AUS": "AUS", "UAE": "ARE", "JPN": "JPN", "GER": "DEU",
    "CAN": "CAN", "SAF": "ZAF", "JER": "JEY", "ARG": "ARG", "ITY": "ITA", "BRZ": "BRA", "NZ": "NZL", "CHI": "CHL",
    "SWE": "SWE", "BHR": "BHR", "PER": "PER", "URU": "URY", "QA": "QAT", "TUR": "TUR", "SWI": "CHE", "KSA": "SAU",
    "NOR": "NOR", "GUE": "GGY", "DEN": "DNK", "SPA": "ESP", "CZE": "CZE", "CHN": "CHN", "BEL": "BEL", "HUN": "HUN",
    "SIN": "SGP", "POL": "POL",
}  # fmt: skip
OUTCOMES = {
    "PU": "pulled_up", "F": "fell", "UR": "unseated", "BD": "brought_down", "RR": "refused_to_race",
    "DSQ": "disqualified", "RO": "ran_out", "SU": "slipped_up", "REF": "refused", "CO": "carried_out",
    "LFT": "left_at_start",
}  # fmt: skip
HOME = ("", "IRE", "JER", "GUE")  # places whose off times are certain
TAGS_STOP = date(2025, 10, 15)
SAME = {
    "Epsom Downs": "Epsom", "Chelmsford City": "Chelmsford", "Royal Ascot": "Ascot", "ParisLongchamp": "Longchamp",
    "Los Alamitos Racecourse": "Los Alamitos", "Gulfstream": "Gulfstream Park",
    "Mountaineer": "Mountaineer Park",
}  # fmt: skip
ADDED = {  # first seen after the tags stopped
    "Charles Town": "USA", "Firenze": "ITY", "Lyon-Parilly": "FR", "Marseille-borely": "FR",
    "Salon-De-Provence": "FR", "Cagnes-sur-Mer": "FR",
}  # fmt: skip
PATTERNS = {"1": 10.0, "2": 9.0, "3": 8.0, "Listed": 7.5}


def folder() -> Path:
    return get_settings().data_dir / "world_results"


def yards(text: str | None) -> int | None:
    m = re.fullmatch(r"(?:(\d+)m)?(?:(\d*)(½?)f)?", text or "")
    if not m or not text:
        return None
    furlongs = int(m[1] or 0) * 8 + int(m[2] or 0) + (0.5 if m[3] else 0)
    return round(furlongs * 220) or None


def price(sp: str | None) -> float | None:
    """'9/4F' is 9/4 joint, co or outright favourite: decimal 3.25."""
    if not sp:
        return None
    if sp.startswith(("Ev", "ev")):
        return 2.0
    m = re.match(r"(\d+)/(\d+)", sp)
    return 1 + int(m[1]) / int(m[2]) if m and int(m[2]) else None


def seconds(text: str | None) -> float | None:
    m = re.fullmatch(r"(\d+):(\d+\.\d+)", text or "")
    return int(m[1]) * 60 + float(m[2]) if m else None


def pounds(text: str | None) -> float | None:
    m = re.fullmatch(r"(\d+)-(\d+)", text or "")
    return int(m[1]) * 14.0 + int(m[2]) if m else None


def number(text: str | None) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def place(course: str) -> tuple[str, str, bool]:
    """Track name, country code as given ("" for none), and whether it is tagged all-weather."""
    tags = re.findall(r"\(([^)]*)\)", course)
    code = next((t for t in tags if t in COUNTRIES or t in SKIP), "")
    return re.sub(r"\s*\([^)]*\)", "", course).strip(), code, "AW" in tags


def locate(r: dict, known: dict[str, set[str]]) -> tuple[str, str, bool] | None:
    """Track, country code and all-weather flag, or None when the country cannot be told."""
    name, code, aw = place(r["course"])
    name = SAME.get(name, name)
    if code or r["date"] < TAGS_STOP:
        return name, code, aw
    seen = known.get(name) or ({ADDED[name]} if name in ADDED else set())
    if len(seen) == 1:
        code = next(iter(seen))
    elif name in ("Ascot", "Sandown", "Newcastle"):
        code = "" if r["class"] else "AUS"  # every British race has a class, and 99% of Australian ones do not
    elif name == "Belmont Park":
        code = "USA"  # the Australian Belmont does not appear after the change
    else:
        return None
    return name, code, aw and code in HOME


def off_time(day: date, off: str, certain: bool) -> datetime:
    h, m = (int(x) for x in off.split(":"))
    if h < 10:  # nobody races before ten in Britain, so 1:30 is half past one in the afternoon
        h += 12
    return datetime.combine(day, time(h % 24, m), LONDON if certain else UTC).astimezone(UTC)


def _surface(name: str, home: bool, aw: bool) -> str | None:
    tag = " ".join(re.findall(r"\(([^)]*)\)", name)).lower()
    if aw or re.search(r"all.weather|polytrack|tapeta|synthetic", tag):
        return "all-weather"
    if "dirt" in tag or "main track" in tag:
        return "dirt"
    return "turf" if home or "turf" in tag else None


def _class(r: dict) -> tuple[str | None, float | None]:
    if r["pattern"]:
        return r["pattern"].lower(), PATTERNS.get(r["pattern"].split()[-1])
    if r["class"]:
        return r["class"].lower(), 8.0 - int(r["class"].split()[-1])
    return None, None


def build_race(rows: list[dict], known: dict[str, set[str]] | None = None) -> RaceRecord | None:
    r = rows[0]
    where = locate(r, known or {})
    if where is None or where[1] in SKIP or not r["off"]:
        return None
    track, code, aw = where
    home = code in HOME
    post = off_time(r["date"], r["off"], home)
    # Abroad the hour may be wrong, so nothing from the day may inform another race on the same day.
    settled = post + timedelta(minutes=15) if home else datetime.combine(r["date"] + timedelta(1), time(12), UTC)
    public = post - timedelta(days=1)
    winners = [x for x in rows if x["pos"] == "1"]
    label, level = _class(r)
    name = r["race_name"] or ""
    kind = "claiming" if re.search("claim", name, re.I) else "handicap" if re.search("handicap", name, re.I) else None
    limits = [x for x in (kind, r["age_band"], r["sex_rest"], r["rating_band"]) if x]
    key = f"{r['date']}|{r['course']}|{r['off']}|{r['race_id']}"
    runners = {}
    for x in rows:
        pos = int(x["pos"]) if (x["pos"] or "").isdigit() else None
        sp = price(x["sp"])
        horse = f"{x['horse']}|{x['sire'] or ''}|{x['dam'] or ''}".upper()
        jockey, trainer = (x["jockey"] or "").strip(), (x["trainer"] or "").strip()
        runners[horse] = RunnerRecord(
            horse_id=horse, horse_name=re.sub(r"\s*\([A-Z]{2,3}\)$", "", x["horse"]), known_at=public,
            known_at_imputed=True, program_number=f"{x['num']:g}" if x["num"] else None,
            post_position=int(x["draw"]) if x["draw"] else None, age=x["age"], sex=x["sex"] or None,
            weight_lbs=pounds(x["wgt"]), official_rating=number(x["or"]), equipment=x["hg"],
            jockey_id=jockey.upper() or None, jockey_name=jockey or None,
            trainer_id=trainer.upper() or None, trainer_name=trainer or None,
            owner_id=(x["owner"] or "").upper()[:80] or None, owner_name=(x["owner"] or "")[:120] or None,
            sire=x["sire"], dam=x["dam"], damsire=x["damsire"], has_result=bool(winners),
            finish_position=pos if winners else None, finish_time_s=seconds(x["time"]) if pos and winners else None,
            beaten_lengths=number(x["ovr_btn"]) if pos and winners else None,
            dead_heat=len(winners) > 1 and pos == 1, outcome=OUTCOMES.get(x["pos"]) if winners else None,
            odds=[OddsRecord(OddsKind.FINAL, round(sp, 4), post, True)] if sp and winners else [],
        )  # fmt: skip
    return RaceRecord(
        race_id=key[:80], track_id=f"{COUNTRIES[code]}:{track.upper()}{':AW' if aw else ''}",
        track_name=track + (" (AW)" if aw else ""), race_date=r["date"], post_time=post, breed="thoroughbred",
        known_at=public, known_at_imputed=True, runners=list(runners.values()),
        discipline=Discipline.THOROUGHBRED if r["type"] == "Flat" else Discipline.JUMPS, coverage=Coverage.COMPLETE,
        official_starters=r["ran"], currency="GBP", restrictions=", ".join(limits) or None, source_url=URL,
        track_country=COUNTRIES[code], timezone_uncertain=not home, surface=_surface(name, home, aw),
        distance_yards=yards(r["dist"]), going=(r["going"] or "").lower() or None, race_class=label, class_level=level,
        first_prize=next((number(w["prize"]) for w in winners if w["prize"]), None),
        status=RaceStatus.OFFICIAL if winners else RaceStatus.CANCELLED,
        result_known_at=settled if winners else None, result_known_at_imputed=True,
    )  # fmt: skip


class WorldResultsProvider(RaceProvider):
    key = "world_results"
    name = "World racing results, 2015 onward (Kaggle)"
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    licence = Licence(
        status=LicenceStatus.CAUTION,
        summary=(
            "Published under the Community Data License Agreement (Sharing 1.0) by its uploader, but collected from "
            "Racing Post, whose own terms restrict reuse. Use rests on the platform owner's statement of 28 December "
            "2026 that every data provider has authorised use. Do not publish the data."
        ),
        terms_url=URL,
        may_redistribute=False,
        may_use_commercially=None,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, file: Path | None = None, abroad_only: bool = False) -> None:
        super().__init__()
        self.file, self.abroad_only = file or folder() / "raceform.parquet", abroad_only

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        if not self.file.exists():
            raise FileNotFoundError(f"{self.file} is missing. Run `fp load-world <raceform.parquet>` first.")
        self.files.append((f"{URL} raceform.parquet", self.file))
        known, lost = self._tagged(), Counter()
        for rows in self._races(since.date() if since else date.min, until.date() if until else date.max):
            where = locate(rows[0], known)
            if where is None:
                lost[rows[0]["course"]] += 1
            elif self.abroad_only and where[1] in HOME:
                continue
            elif race := build_race(rows, known):
                yield race
        if lost:
            names = ", ".join(f"{k} ({v})" for k, v in lost.most_common(20))
            self.note("unknown_course", "warning", f"Races left out, country not known: {names}", lost.total())
        self.note(
            "times_from_margins", "info",
            "Only the winner's time was measured. The source works out the others from the distances between horses.",
        )  # fmt: skip
        self.note(
            "field_is_final", "info",
            "Non-runners are not listed. The field shown is the one that ran, which slightly flatters every model.",
        )  # fmt: skip

    def _tagged(self) -> dict[str, set[str]]:
        """Country codes seen for each course name while the source still gave them."""
        q = duckdb.connect().execute(
            "SELECT DISTINCT course FROM read_parquet(?) WHERE date < ?", [str(self.file), TAGS_STOP]
        )
        out: dict[str, set[str]] = {}
        for (course,) in q.fetchall():
            name, code, _ = place(course)
            out.setdefault(SAME.get(name, name), set()).add(code)
        return out

    def _races(self, lo: date, hi: date) -> Iterator[list[dict]]:
        con = duckdb.connect()
        q = con.execute(
            """SELECT date, course, race_id, "off", race_name, type, class, pattern, rating_band, age_band, sex_rest,
                      dist, going, ran, num, pos, draw, ovr_btn, horse, age, sex, wgt, hg, time, sp, jockey, trainer,
                      prize, "or", sire, dam, damsire, owner
               FROM read_parquet(?) WHERE date >= ? AND date < ? ORDER BY date, race_id, course, "off", pos""",
            [str(self.file), lo, hi],
        )
        names = [d[0] for d in q.description]

        def rows() -> Iterator[dict]:
            while part := q.fetchmany(20_000):
                yield from (dict(zip(names, x, strict=True)) for x in part)

        for _, race in groupby(rows(), key=lambda r: (r["date"], r["race_id"], r["course"], r["off"])):
            yield list(race)
