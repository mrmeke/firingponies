"""Read models for the dashboard.

Results, final pools and payouts are withheld until the application clock says they were public, so
replaying an old card behaves like the real afternoon did.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload, selectinload

from ..clock import now
from ..ingest import register
from ..market import odds as odds_math
from ..market.pools import win_odds_from_pool
from ..market.settlement import measured_takeout, rules_for
from ..ml.montecarlo import expected_rank, summarise
from ..orm import (
    BacktestBet,
    Entry,
    EntryChange,
    EntryStatus,
    Horse,
    Meeting,
    ModelRun,
    NewsItem,
    OddsKind,
    OddsSnapshot,
    OwnRating,
    PoolSnapshot,
    PoolType,
    Prediction,
    Race,
    RaceStatus,
    Rating,
)
from ..providers.registry import describe_all

# Countries with one time zone, for showing a race at its local time.
ZONES = {
    "KOR": "Asia/Seoul",
    "FRA": "Europe/Paris",
    "GBR": "Europe/London",
    "JEY": "Europe/London",
    "IRL": "Europe/Dublin",
}

FILTERS = {
    "country": "t.country = :country",
    "track_id": "r.track_id = :track_id",
    "discipline": "r.discipline = :discipline",
    "surface": "r.surface = :surface",
    "race_class": "r.race_class = :race_class",
    "min_yards": "r.distance_yards >= :min_yards",
    "max_yards": "r.distance_yards <= :max_yards",
}


def _where(filters: dict) -> tuple[str, dict]:
    used = {k: v for k, v in filters.items() if v not in (None, "")}
    return "".join(f" AND {FILTERS[k]}" for k in used), used


def filter_options(s: Session) -> dict:
    """What the filters can be set to: only values that occur."""

    def values(sql: str) -> list:
        return [r[0] for r in s.execute(text(sql))]

    tracks = s.execute(
        text(
            """SELECT t.id, t.name, t.country, count(*) FROM tracks t JOIN races r ON r.track_id = t.id
               GROUP BY t.id ORDER BY t.country NULLS LAST, t.name"""
        )
    )
    return {
        "countries": values("SELECT DISTINCT country FROM tracks WHERE country IS NOT NULL ORDER BY 1"),
        "tracks": [{"id": i, "name": n, "country": c, "races": k} for i, n, c, k in tracks],
        "disciplines": values("SELECT DISTINCT discipline FROM races ORDER BY 1"),
        "surfaces": values("SELECT DISTINCT surface FROM races WHERE surface IS NOT NULL ORDER BY 1"),
        "classes": values(
            "SELECT race_class FROM races WHERE race_class IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC LIMIT 60"
        ),
    }


def nearest_days(s: Session, day: date, filters: dict) -> dict:
    """The closest race days before and after, so a filter with nothing today can point somewhere useful."""
    where, args = _where(filters)
    row = s.execute(
        text(
            f"""SELECT max(r.race_date) FILTER (WHERE r.race_date < :day),
                       min(r.race_date) FILTER (WHERE r.race_date > :day)
                FROM races r JOIN tracks t ON t.id = r.track_id WHERE r.known_at <= :now{where}"""
        ),
        {"day": day, "now": now(), **args},
    ).one()
    priced = s.execute(
        text(
            f"""SELECT r.race_date FROM races r JOIN tracks t ON t.id = r.track_id
                WHERE r.known_at <= :now AND r.race_date <= :day{where} AND EXISTS (
                    SELECT 1 FROM entries e JOIN odds_snapshots o ON o.entry_id = e.id
                    WHERE e.race_id = r.id AND o.kind IN ('indicative', 'morning_line'))
                ORDER BY r.race_date DESC LIMIT 1"""
        ),
        {"day": day, "now": now(), **args},
    ).scalar()
    found = {"previous": row[0], "next": row[1], "last_priced": priced}
    return {k: v and v.isoformat() for k, v in found.items()}


def calendar(s: Session, start: date, days: int, **filters) -> list[dict]:
    where, args = _where(filters)
    rows = s.execute(
        text(
            f"""SELECT r.race_date, t.id, t.name, t.country, count(*) AS races, min(r.post_time), max(r.post_time),
                      sum((SELECT count(*) FROM entries e WHERE e.race_id = r.id AND e.status = 'entered')) AS runners,
                      array_agg(DISTINCT r.discipline)
               FROM races r JOIN tracks t ON t.id = r.track_id
               WHERE r.race_date >= :a AND r.race_date < :b AND r.known_at <= :now{where}
               GROUP BY 1, 2, 3, 4 ORDER BY 1, 6"""
        ),
        {"a": start, "b": start + timedelta(days=days), "now": now(), **args},
    )
    return [
        {
            "date": d.isoformat(),
            "track_id": tid,
            "track": name,
            "country": country,
            "races": n,
            "first_post": first.isoformat(),
            "last_post": last.isoformat(),
            "runners": int(runners or 0),
            "disciplines": kinds,
        }
        for d, tid, name, country, n, first, last, runners, kinds in rows
    ]


def date_range(s: Session) -> dict:
    lo, hi = s.execute(select(func.min(Race.race_date), func.max(Race.race_date))).one()
    return {"first": lo.isoformat() if lo else None, "last": hi.isoformat() if hi else None}


def race_list(s: Session, day: date, **filters) -> list[dict]:
    t = now()
    q = (
        select(Race)
        .options(joinedload(Race.track), selectinload(Race.entries))
        .where(Race.race_date == day, Race.known_at <= t)
        .order_by(Race.post_time, Race.id)
    )
    where, args = _where(filters)
    if where:
        found = s.scalars(
            text(f"SELECT r.id FROM races r JOIN tracks t ON t.id = r.track_id WHERE r.race_date = :day{where}"),
            {"day": day, **args},
        ).all()
        q = q.where(Race.id.in_(found))
    return [_race_head(r, t) for r in s.scalars(q)]


def _race_head(r: Race, t: datetime) -> dict:
    status = r.status.value
    if status == RaceStatus.OFFICIAL and r.post_time > t:
        status = "scheduled"
    return {
        "id": r.id,
        "track_id": r.track_id,
        "track": r.track.name,
        "country": r.track.country,
        "date": r.race_date.isoformat(),
        "race_number": r.race_number,
        "post_time": r.post_time.isoformat(),
        "timezone": None if r.timezone_uncertain else r.track.timezone or ZONES.get(r.track.country),
        "timezone_uncertain": r.timezone_uncertain,
        "breed": r.breed,
        "discipline": r.discipline.value,
        "coverage": r.coverage.value,
        "surface": r.surface,
        "distance_yards": r.distance_yards,
        "going": r.going,
        "race_class": r.race_class,
        "class_level": r.class_level,
        "restrictions": r.restrictions,
        "purse": r.purse,
        "first_prize": r.first_prize,
        "currency": r.currency,
        "actual_start": r.actual_start.isoformat() if r.actual_start and r.actual_start <= t else None,
        "runners": sum(e.status is EntryStatus.ENTERED or not _gone(e, t) for e in r.entries),
        "status": status,
        "open": status == "scheduled" and r.post_time > t,
        "provider": r.provider,
    }


def _gone(e: Entry, t: datetime) -> bool:
    return e.status is EntryStatus.SCRATCHED and (e.scratched_at is None or e.scratched_at <= t)


def latest_run_for(s: Session, race_id: int, at: datetime) -> int | None:
    """The run to show: public by now, and a forecast stored before the race ahead of a later backtest of it."""
    return s.scalar(
        select(Prediction.model_run_id)
        .join(Entry, Entry.id == Prediction.entry_id)
        .join(ModelRun, ModelRun.id == Prediction.model_run_id)
        .where(Entry.race_id == race_id)
        .order_by((Prediction.as_of <= at).desc(), ModelRun.name.like("forecast/%").desc(), ModelRun.id.desc())
        .limit(1)
    )


def race_detail(s: Session, race_id: int) -> dict | None:
    t = now()
    r = s.scalars(
        select(Race)
        .where(Race.id == race_id, Race.known_at <= t)
        .options(
            joinedload(Race.track),
            selectinload(Race.entries).options(
                joinedload(Entry.horse), joinedload(Entry.jockey), joinedload(Entry.trainer), joinedload(Entry.result)
            ),
        )
    ).first()
    if r is None:
        return None
    ids = [e.id for e in r.entries]
    snaps = s.scalars(
        select(OddsSnapshot)
        .where(OddsSnapshot.entry_id.in_(ids), OddsSnapshot.captured_at <= t)
        .order_by(OddsSnapshot.captured_at, OddsSnapshot.id)
    ).all()
    latest: dict[tuple[int, OddsKind], OddsSnapshot] = {(o.entry_id, o.kind): o for o in snaps}
    # Betting closes at post time, so the final pool counts as public only after that.
    pools = {
        p.entry_id: p.amount
        for p in s.scalars(
            select(PoolSnapshot).where(
                PoolSnapshot.entry_id.in_(ids),
                PoolSnapshot.pool_type == PoolType.WIN,
                PoolSnapshot.is_final,
                PoolSnapshot.captured_at < t,
            )
        )
    }
    run_id = latest_run_for(s, race_id, t)
    preds = (
        {
            p.entry_id: p
            for p in s.scalars(
                select(Prediction).where(
                    Prediction.model_run_id == run_id, Prediction.entry_id.in_(ids), Prediction.as_of <= t
                )
            )
        }
        if run_id
        else {}
    )
    # Before decision time a forecast from a later information set must not appear.
    preview = not preds and run_id is not None

    active = [e for e in r.entries if not _gone(e, t)]
    line = _implied(active, latest, OddsKind.MORNING_LINE)
    live = _implied(active, latest, OddsKind.INDICATIVE)
    total = sum(pools.get(e.id, 0) for e in active)
    closed = {e.id: o.decimal_odds for e in active if (o := latest.get((e.id, OddsKind.FINAL))) and r.post_time < t}
    closing = _implied(active, latest, OddsKind.FINAL, odds_math.proportional) if len(closed) == len(active) else {}
    rules = rules_for(s, r.track_id, PoolType.WIN, r.race_date)
    amounts = [pools.get(e.id, 0.0) for e in active]
    ratings: dict[int | None, list[dict]] = {}
    for x in s.scalars(
        select(Rating).where(Rating.race_id == race_id, Rating.known_at <= t).order_by(Rating.source, Rating.metric)
    ):
        ratings.setdefault(x.entry_id, []).append(_rating(x))
    own: dict[int, dict] = {}
    for x in s.scalars(select(OwnRating).where(OwnRating.entry_id.in_(ids), OwnRating.known_at <= max(t, r.post_time))):
        if x.stage == "prerace" or x.known_at <= t:
            own.setdefault(x.entry_id, {}).setdefault(x.stage, {})[x.metric] = {
                "value": x.value,
                "se": x.std_error,
                "n": x.sample_size,
            }
    ranks = _expected_ranks(preds, active)
    show_results = any(e.result and e.result.known_at <= t for e in r.entries)

    runners = []
    for i, e in enumerate(active):
        p = preds.get(e.id)
        ml, lv = latest.get((e.id, OddsKind.MORNING_LINE)), latest.get((e.id, OddsKind.INDICATIVE))
        price = lv or ml
        res = e.result if e.result and e.result.known_at <= t else None
        runners.append(
            {
                "entry_id": e.id,
                "horse_id": e.horse_id,
                "horse": e.horse.name,
                "program_number": e.program_number,
                "post_position": e.post_position,
                "age": e.age,
                "sex": e.sex,
                "weight_lbs": e.weight_lbs,
                "official_rating": e.official_rating,
                "body_weight_kg": e.body_weight_kg,
                "body_weight_change_kg": e.body_weight_change_kg,
                "sire": e.horse.sire,
                "medication": e.medication,
                "equipment": e.equipment,
                "jockey": e.jockey.name if e.jockey else None,
                "jockey_id": e.jockey_id,
                "trainer": e.trainer.name if e.trainer else None,
                "trainer_id": e.trainer_id,
                "own_ratings": own.get(e.id, {}).get("prerace", {}),
                "run_ratings": own.get(e.id, {}).get("performance", {}),
                "expected_rank": ranks.get(e.id),
                "completeness": _completeness(e, r),
                "morning_line": ml.decimal_odds if ml else None,
                "live_odds": lv.decimal_odds if lv else None,
                "live_odds_at": lv.captured_at.isoformat() if lv else None,
                "final_odds": closed.get(e.id)
                or (win_odds_from_pool(amounts, i, rules) if total and pools.get(e.id) else None),
                "p_morning_line": line.get(e.id),
                "p_live": live.get(e.id),
                "p_final": pools.get(e.id, 0) / total if total else closing.get(e.id),
                "p_win": p.p_win if p else None,
                "p_win_low": p.p_win_low if p else None,
                "p_win_high": p.p_win_high if p else None,
                "p_place": p.p_place if p else None,
                "p_show": p.p_show if p else None,
                "components": p.components if p else {},
                "factors": p.factors if p else [],
                "fair_odds": 1 / p.p_win if p else None,
                "edge": odds_math.edge(p.p_win, price.decimal_odds) if p and price else None,
                "edge_basis": price.kind.value if p and price else None,
                "finish": res.finish_position if res else None,
                "outcome": res.outcome if res else None,
                "finish_time_s": res.finish_time_s if res else None,
                "beaten_lengths": res.beaten_lengths if res else None,
                "has_result": res is not None,
                "ratings": ratings.get(e.id, []),
            }
        )
    scratched = [
        {"horse": e.horse.name, "scratched_at": e.scratched_at.isoformat() if e.scratched_at else None}
        for e in r.entries
        if _gone(e, t)
    ]
    changes = s.scalars(
        select(EntryChange)
        .where(EntryChange.race_id == race_id, EntryChange.known_at <= t)
        .order_by(EntryChange.known_at)
    )
    return {
        **_race_head(r, t),
        "weather": s.scalar(select(Meeting.weather).where(Meeting.id == r.meeting_id)) if r.meeting_id else None,
        "entries": runners,
        "race_ratings": ratings.get(None, []),
        "scratched": scratched,
        "changes": [
            {
                "field": c.field,
                "old": c.old_value,
                "new": c.new_value,
                "known_at": c.known_at.isoformat(),
                "source": c.source,
                "source_url": c.source_url,
            }
            for c in changes
        ],
        "win_pool": total or None,
        "takeout": rules.takeout,
        "takeout_basis": _takeout_basis(s, r),
        "results_public": show_results,
        "model_run_id": run_id if preds else None,
        "prediction_as_of": min(p.as_of for p in preds.values()).isoformat() if preds else None,
        "prediction_pending": preview,
        "morning_line_imputed_time": any(o.captured_at_imputed for o in snaps),
    }


# What a full racecard has. A field a source never carries still counts as missing: that is the point.
CARD_FIELDS = ("post_position", "age", "sex", "weight_lbs", "jockey_id", "trainer_id")
RACE_FIELDS = ("surface", "distance_yards", "going", "race_class")


def _completeness(e: Entry, r: Race) -> float:
    have = [getattr(e, f) is not None for f in CARD_FIELDS] + [getattr(r, f) is not None for f in RACE_FIELDS]
    return sum(have) / len(have)


def _expected_ranks(preds: dict, active: list[Entry]) -> dict[int, float]:
    """Average finishing position the model implies."""
    if not preds or any(e.id not in preds for e in active) or len(active) < 2:
        return {}
    p = np.array([preds[e.id].p_win for e in active])
    return {e.id: float(v) for e, v in zip(active, expected_rank(p / p.sum()), strict=True)}


def _rating(x: Rating) -> dict:
    return {
        "source": x.source,
        "metric": x.metric,
        "value": x.value,
        "published_before_race": x.published_before_race,
        "public_from": x.known_at.isoformat(),
        "date_estimated": x.known_at_imputed,
        "source_url": x.source_url,
        "notes": x.notes,
    }


def _takeout_basis(s: Session, r: Race) -> str:
    """published by the track, measured from the odds of past races, or assumed."""
    published = s.execute(
        text("SELECT 1 FROM takeout_schedules WHERE pool_type = 'win' AND track_id = :t AND NOT is_assumption LIMIT 1"),
        {"t": r.track_id},
    ).first()
    if published and not r.track.anonymised:
        return "published"
    return "measured" if measured_takeout(r.track.country, r.race_date) is not None else "assumed"


def _implied(entries: list[Entry], latest: dict, kind: OddsKind, method=odds_math.power) -> dict[int, float]:
    prices = [latest.get((e.id, kind)) for e in entries]
    if not prices or any(p is None for p in prices):
        return {}
    p = method(np.array([x.decimal_odds for x in prices]))
    return {e.id: float(v) for e, v in zip(entries, p, strict=True)}


def simulate_race(s: Session, race_id: int, n: int) -> dict | None:
    d = race_detail(s, race_id)
    if d is None or not d["entries"] or d["entries"][0]["p_win"] is None:
        return None
    run = s.get(ModelRun, d["model_run_id"])
    p = np.array([e["p_win"] for e in d["entries"]])
    p = p / p.sum()  # a scratch since the forecast shares its chance among the rest
    gammas = tuple(run.config.get("gammas", (1.0, 1.0, 1.0)))
    sim = summarise(p, gammas, n)
    names = [e["horse"] for e in d["entries"]]
    return {
        "simulations": n,
        "standard_error": sim["standard_error"],
        "gammas": gammas,
        "runners": [
            {
                "horse": names[i],
                "win": float(sim["win"][i]),
                "place": float(sim["place"][i]),
                "show": float(sim["show"][i]),
            }
            for i in range(len(names))
        ],
        "exactas": [
            {"first": names[a], "second": names[b], "probability": q, "fair_odds": 1 / q} for a, b, q in sim["exactas"]
        ],
    }


def odds_history(s: Session, race_id: int) -> list[dict]:
    q = (
        select(OddsSnapshot, Horse.name)
        .join(Entry, Entry.id == OddsSnapshot.entry_id)
        .join(Horse, Horse.id == Entry.horse_id)
        .where(Entry.race_id == race_id, OddsSnapshot.captured_at <= now())
        .order_by(OddsSnapshot.captured_at)
    )
    return [
        {
            "horse": name,
            "entry_id": o.entry_id,
            "kind": o.kind.value,
            "decimal_odds": o.decimal_odds,
            "at": o.captured_at.isoformat(),
            "time_imputed": o.captured_at_imputed,
            "provider": o.provider,
        }
        for o, name in s.execute(q)
    ]


def market_moves(s: Session, day: date, limit: int = 60, **filters) -> list[dict]:
    """Largest gaps between the first price known before the race and the closing (or latest) one."""
    out = []
    for head in race_list(s, day, **filters):
        d = race_detail(s, head["id"])
        line = any(e["p_morning_line"] is not None for e in d["entries"])
        early = "p_morning_line" if line else "p_live"
        for e in d["entries"]:
            later = e["p_final"] if e["p_final"] is not None else e["p_live"] if line else None
            if later and e[early]:
                out.append(
                    {
                        "race_id": d["id"],
                        "track": d["track"],
                        "country": d["country"],
                        "race_number": d["race_number"],
                        "horse": e["horse"],
                        "early_kind": "morning_line" if line else "indicative",
                        "early_at": None if line else e["live_odds_at"],
                        "p_early": e[early],
                        "p_market": later,
                        "market_is_final": e["p_final"] is not None,
                        "p_win": e["p_win"],
                        "change": later - e[early],
                        "win_pool": d["win_pool"],
                        "finish": e["finish"],
                        "has_result": e["has_result"],
                    }
                )
    return sorted(out, key=lambda r: -abs(r["change"]))[:limit]


def horse_detail(s: Session, horse_id: int) -> dict | None:
    h = s.get(Horse, horse_id)
    if h is None:
        return None
    t = now()
    rows = s.scalars(
        select(Entry)
        .join(Race)
        .where(Entry.horse_id == horse_id, Race.known_at <= t)
        .options(
            joinedload(Entry.race).joinedload(Race.track),
            joinedload(Entry.result),
            joinedload(Entry.jockey),
            joinedload(Entry.trainer),
        )
        .order_by(Race.post_time)
    ).all()
    ids = [e.id for e in rows]
    ratings: dict[int, dict] = {}
    for x in s.scalars(select(OwnRating).where(OwnRating.entry_id.in_(ids), OwnRating.known_at <= t)):
        if x.stage == "performance":
            ratings.setdefault(x.entry_id, {})[x.metric] = {"value": x.value, "se": x.std_error, "n": x.sample_size}
    published: dict[int, list[dict]] = {}
    for x in s.scalars(select(Rating).where(Rating.entry_id.in_(ids), Rating.known_at <= t)):
        published.setdefault(x.entry_id, []).append(_rating(x))
    prices = {
        (i, k): v
        for i, k, v in s.execute(
            select(OddsSnapshot.entry_id, OddsSnapshot.kind, OddsSnapshot.decimal_odds)
            .where(OddsSnapshot.entry_id.in_(ids), OddsSnapshot.captured_at <= t)
            .order_by(OddsSnapshot.captured_at)
        )
    }
    sizes = dict(
        s.execute(
            select(Entry.race_id, func.count(Entry.id))
            .where(Entry.race_id.in_([e.race_id for e in rows]), Entry.status == EntryStatus.ENTERED)
            .group_by(Entry.race_id)
        ).all()
    )
    starts = []
    for e in rows:
        r = e.race
        if _gone(e, t) or r.status is RaceStatus.CANCELLED:
            continue
        res = e.result if e.result and e.result.known_at <= t else None
        starts.append(
            {
                "race_id": r.id,
                "date": r.race_date.isoformat(),
                "track": r.track.name,
                "country": r.track.country,
                "race_number": r.race_number,
                "discipline": r.discipline.value,
                "coverage": r.coverage.value,
                "surface": r.surface,
                "distance_yards": r.distance_yards,
                "going": r.going,
                "race_class": r.race_class,
                "field_size": sizes.get(r.id),
                "post_position": e.post_position,
                "weight_lbs": e.weight_lbs,
                "official_rating": e.official_rating,
                "jockey": e.jockey.name if e.jockey else None,
                "trainer": e.trainer.name if e.trainer else None,
                "finish": res.finish_position if res else None,
                "outcome": res.outcome if res else None,
                "has_result": res is not None,
                "finish_time_s": res.finish_time_s if res else None,
                "morning_line": prices.get((e.id, OddsKind.MORNING_LINE)),
                "early_price": prices.get((e.id, OddsKind.INDICATIVE)),
                "final_price": prices.get((e.id, OddsKind.FINAL)) if res else None,
                "own_ratings": ratings.get(e.id, {}),
                "ratings": published.get(e.id, []),
            }
        )
    return {
        "id": h.id,
        "name": h.name,
        "sire": h.sire,
        "dam": h.dam,
        "damsire": h.damsire,
        "birth_year": h.birth_year,
        "starts": starts,
    }


def people(s: Session, role: str, country: str | None, discipline: str | None, days: int, limit: int) -> list[dict]:
    """Jockeys or trainers over a recent period, with what their mounts' field sizes would give by chance."""
    column = {"jockey": "e.jockey_id", "trainer": "e.trainer_id"}[role]
    where, args = _where({"country": country, "discipline": discipline})
    rows = s.execute(
        text(
            f"""SELECT p.id, p.name, count(*) AS starts, count(*) FILTER (WHERE x.finish_position = 1) AS wins,
                       count(*) FILTER (WHERE x.finish_position <= 3) AS top_three, sum(1.0 / f.n) AS expected,
                       max(r.race_date) AS last
                FROM races r JOIN tracks t ON t.id = r.track_id
                JOIN LATERAL (SELECT count(*) AS n FROM entries q WHERE q.race_id = r.id AND q.status = 'entered') f
                  ON f.n > 0
                JOIN entries e ON e.race_id = r.id AND e.status = 'entered'
                JOIN results x ON x.entry_id = e.id AND x.known_at <= :now
                JOIN people p ON p.id = {column}
                WHERE r.status = 'official' AND r.coverage = 'complete' AND r.race_date > :since{where}
                GROUP BY p.id ORDER BY wins DESC, starts LIMIT :limit"""
        ),
        {"now": now(), "since": now().date() - timedelta(days=days), "limit": limit, **args},
    )
    return [
        {
            "id": i,
            "name": n,
            "starts": k,
            "wins": w,
            "top_three": three,
            "win_rate": w / k,
            "expected_wins": float(ev),
            "last_ride": last.isoformat(),
        }
        for i, n, k, w, three, ev, last in rows
    ]


def search_horses(s: Session, term: str) -> list[dict]:
    pattern = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    q = (
        select(Horse.id, Horse.name, func.count(Entry.id))
        .join(Entry, Entry.horse_id == Horse.id)
        .where(Horse.name.ilike(pattern))
        .group_by(Horse.id)
        .order_by(func.count(Entry.id).desc(), Horse.name)
        .limit(20)
    )
    return [{"id": i, "name": n, "starts": c} for i, n, c in s.execute(q)]


def news(s: Session, category: str | None, limit: int) -> list[dict]:
    items = s.scalars(
        select(NewsItem)
        .options(selectinload(NewsItem.claims))
        .order_by(func.coalesce(NewsItem.published_at, NewsItem.fetched_at).desc())
        .limit(limit)
    )
    out = []
    for i in items:
        if category and not any(c.category == category for c in i.claims):
            continue
        out.append(
            {
                "id": i.id,
                "url": i.url,
                "source": i.source,
                "official_source": i.source_is_official,
                "title": i.title,
                "summary": i.summary,
                "published_at": i.published_at.isoformat() if i.published_at else None,
                "fetched_at": i.fetched_at.isoformat(),
                "claims": [
                    {
                        "id": c.id,
                        "category": c.category,
                        "subject": c.subject,
                        "horse_id": c.horse_id,
                        "asserts": c.polarity > 0,
                        "verification": c.verification.value,
                        "evidence": c.evidence,
                        "conflicts_with": c.conflicts_with,
                    }
                    for c in i.claims
                ],
            }
        )
    return out


def weather(s: Session) -> list[dict]:
    t = now()
    rows = s.execute(
        text(
            """SELECT DISTINCT ON (w.track_id, w.valid_from) t.name, w.* FROM weather_forecasts w
               JOIN tracks t ON t.id = w.track_id
               WHERE w.valid_to > :a AND w.valid_from < :b ORDER BY w.track_id, w.valid_from, w.issued_at DESC"""
        ),
        {"a": t, "b": t + timedelta(hours=24)},
    ).mappings()
    out: dict[str, dict] = {}
    for r in rows:
        entry = out.setdefault(r["name"], {"track": r["name"], "issued_at": r["issued_at"].isoformat(), "hours": []})
        entry["hours"].append(
            {
                "from": r["valid_from"].isoformat(),
                "temperature_f": r["temperature_f"],
                "precip_probability": r["precip_probability"],
                "wind": r["wind"],
                "summary": r["summary"],
            }
        )
    return list(out.values())


def backtest_bets(s: Session, backtest_id: int, strategy: str, limit: int) -> list[dict]:
    q = (
        select(BacktestBet, Horse.name, Race)
        .join(Entry, Entry.id == BacktestBet.entry_id)
        .join(Horse, Horse.id == Entry.horse_id)
        .join(Race, Race.id == Entry.race_id)
        .where(BacktestBet.backtest_id == backtest_id, BacktestBet.strategy == strategy)
        .order_by(BacktestBet.placed_at.desc(), BacktestBet.id.desc())
        .limit(limit)
    )
    return [
        {
            "race_id": r.id,
            "date": r.race_date.isoformat(),
            "horse": name,
            "stake": b.stake,
            "p_model": b.p_model,
            "decision_odds": b.decision_odds,
            "settled_odds": b.settled_odds,
            "returned": b.returned,
            "payout_source": b.payout_source,
        }
        for b, name, r in s.execute(q)
    ]


def source_status(s: Session) -> list[dict]:
    """Every source: whether it is switched on, what it has given us, and when it last did."""
    active = {p["key"]: p for p in describe_all()}
    held = {
        k: (n, last)
        for k, n, last in s.execute(text("SELECT provider, count(*), max(race_date) FROM races GROUP BY 1"))
    }
    fetched = dict(s.execute(text("SELECT provider, max(fetched_at) FROM raw_documents GROUP BY 1")).all())
    # Races from the public Korean copy are filed under KRA until the official download replaces them.
    if "kra" in held and "kra" not in fetched:
        held["kra_copy"] = held.pop("kra")
    out = []
    for r in register.rows():
        n, last = held.get(r["key"], (0, None))
        p = active.get(r["key"], {})
        at = fetched.get(r["key"])
        out.append(
            {
                **r,
                "status_label": register.STATUSES[r["status"]],
                "switched_on": bool(p.get("active")),
                "races": n,
                "last_race": last.isoformat() if last else None,
                "last_fetched": at.isoformat() if at else None,
            }
        )
    return out
