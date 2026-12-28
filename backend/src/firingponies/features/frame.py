"""Load one row per runner, with prices as they stood at decision time."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..ratings.pace import summarise_calls

_SQL = """
SELECT e.id AS entry_id, r.id AS race_id, e.horse_id, e.jockey_id, e.trainer_id, h.sire, h.name AS horse_name,
       r.track_id, t.name AS track_name, t.country, r.race_date, r.post_time, r.breed, r.discipline, r.surface,
       r.distance_yards, r.going, r.race_class, r.class_level, coalesce(r.first_prize, r.purse) AS purse, r.provider,
       r.status AS race_status, r.pool_reach, pt.win_paid, pt.win_turnover,
       e.post_position, e.program_number, e.age, e.sex, e.weight_lbs, e.medication,
       e.official_rating, e.own_distance_yards, e.body_weight_kg, e.body_weight_change_kg,
       e.scratched_at, e.known_at, x.finish_position, x.finish_time_s, x.dead_heat, x.known_at AS result_known_at,
       (x.entry_id IS NOT NULL) AS has_result,
       ml.decimal_odds AS ml_odds, lv.decimal_odds AS live_odds, fo.decimal_odds AS final_price,
       pw.amount AS win_pool, pp.amount AS place_pool, ps.amount AS show_pool,
       po.return_per_unit AS official_win_return
FROM races r
JOIN entries e ON e.race_id = r.id
JOIN horses h ON h.id = e.horse_id
JOIN tracks t ON t.id = r.track_id
LEFT JOIN results x ON x.entry_id = e.id
LEFT JOIN LATERAL (SELECT decimal_odds FROM odds_snapshots o WHERE o.entry_id = e.id AND o.kind = 'morning_line'
    AND o.captured_at <= least(r.post_time - make_interval(mins => :lead), CAST(:at AS timestamptz))
    ORDER BY captured_at DESC LIMIT 1) ml ON true
LEFT JOIN LATERAL (SELECT decimal_odds FROM odds_snapshots o WHERE o.entry_id = e.id AND o.kind = 'indicative'
    AND o.captured_at <= least(r.post_time - make_interval(mins => :lead), CAST(:at AS timestamptz))
    ORDER BY captured_at DESC LIMIT 1) lv ON true
LEFT JOIN LATERAL (SELECT decimal_odds FROM odds_snapshots o WHERE o.entry_id = e.id AND o.kind = 'final'
    ORDER BY captured_at DESC LIMIT 1) fo ON true
LEFT JOIN pool_snapshots pw ON pw.entry_id = e.id AND pw.pool_type = 'win' AND pw.is_final
LEFT JOIN pool_snapshots pp ON pp.entry_id = e.id AND pp.pool_type = 'place' AND pp.is_final
LEFT JOIN pool_snapshots ps ON ps.entry_id = e.id AND ps.pool_type = 'show' AND ps.is_final
LEFT JOIN LATERAL (SELECT max(amount) FILTER (WHERE q.pool_name = 'win_paid') AS win_paid,
    max(amount) FILTER (WHERE q.pool_name = 'win') AS win_turnover
    FROM pool_totals q WHERE q.race_id = r.id AND q.is_final) pt ON true
LEFT JOIN payouts po ON po.race_id = r.id AND po.pool_type = 'win' AND po.combination = e.program_number
WHERE r.status <> 'cancelled' AND r.coverage = 'complete'
  AND (CAST(:provider AS text) IS NULL OR r.provider = :provider) {where}
ORDER BY r.post_time, r.id, e.post_position NULLS LAST, e.id
"""


_CALLS = """
SELECT s.entry_id, s.distance_yards, s.elapsed_s, s.position
FROM sectionals s JOIN entries e ON e.id = s.entry_id JOIN races r ON r.id = e.race_id
JOIN tracks t ON t.id = r.track_id
WHERE r.status <> 'cancelled' AND r.coverage = 'complete'
  AND (CAST(:provider AS text) IS NULL OR r.provider = :provider) {where}
"""


def load_frame(
    s: Session,
    provider: str | None = None,
    breed: str | None = None,
    discipline: str | None = None,
    countries: list[str] | None = None,
    at: datetime | None = None,
) -> pd.DataFrame:
    """``at`` is the moment of asking. For races still to come, nothing published after it is used."""
    where, args = "", {"provider": provider}
    for name, column, value in (
        ("breed", "r.breed", breed), ("discipline", "r.discipline", discipline), ("countries", "t.country", countries)
    ):  # fmt: skip
        if value:
            where += f" AND CAST({column} AS text) = " + (f"ANY(:{name})" if name == "countries" else f":{name}")
            args[name] = value
    lead = get_settings().decision_minutes_before_post
    df = pd.read_sql(text(_SQL.format(where=where)), s.connection(), params={"lead": lead, "at": at, **args})
    calls = pd.read_sql(text(_CALLS.format(where=where)), s.connection(), params=args)
    if len(calls):
        runners = df.set_index("entry_id")[["distance_yards", "finish_time_s"]].astype(float)
        df = df.join(summarise_calls(calls, runners), on="entry_id")
    return prepare(df, lead, at)


# A column that is entirely NULL arrives as objects, so numeric columns are coerced explicitly.
_NUMERIC = (
    "jockey_id trainer_id distance_yards class_level purse post_position age weight_lbs finish_position "
    "official_rating own_distance_yards body_weight_kg body_weight_change_kg v_early v_middle v_late early_pos "
    "finish_time_s ml_odds live_odds final_price win_pool place_pool show_pool official_win_return "
    "win_paid win_turnover"
).split()


def prepare(df: pd.DataFrame, lead_minutes: int, at: datetime | None = None) -> pd.DataFrame:
    df = df.copy()
    for c in (*_NUMERIC, "race_class", "track_name", "country", "pool_reach"):
        if c not in df:
            df[c] = None
    df[_NUMERIC] = df[_NUMERIC].apply(pd.to_numeric).astype("float64")
    df["has_result"] = df["has_result"].fillna(False).astype(bool)
    for c in ("post_time", "result_known_at", "scratched_at", "known_at"):
        df[c] = pd.to_datetime(df[c], utc=True)
    df["decision_time"] = df["post_time"] - timedelta(minutes=lead_minutes)
    if at is not None:
        df["decision_time"] = df["decision_time"].clip(upper=pd.Timestamp(at))
    # Gone before we decide: never part of the field. Gone after: we would have bet, then been refunded.
    df = df[~(df["scratched_at"].notna() & (df["scratched_at"] <= df["decision_time"]))].copy()
    df["late_scratch"] = df["scratched_at"].notna()
    # A runner we could not have known about at decision time makes the race unusable.
    late = df["known_at"] > df["decision_time"]
    df = df[~df["race_id"].isin(df.loc[late, "race_id"])]
    df = df.sort_values(["post_time", "race_id", "post_position", "entry_id"], kind="stable").reset_index(drop=True)
    df["field_size"] = df.groupby("race_id")["entry_id"].transform("size")
    df["won"] = (df["finish_position"] == 1).astype(float)
    return df


THIN = ("regional", "local")


def thin_market(df: pd.DataFrame) -> pd.Series:
    """Races bet on only regionally or locally. Their whole win pool can be a few hundred euros.

    A price from such a pool says little, and an ordinary bet would move it.
    """
    if "pool_reach" not in df:
        return pd.Series(False, index=df.index)
    return df["pool_reach"].isin(THIN)


def fingerprint(df: pd.DataFrame) -> str:
    """Identify exactly which data a result came from."""
    cols = ["entry_id", "race_id", "finish_position", "ml_odds", "live_odds", "final_price", "win_pool"]
    return hashlib.sha256(pd.util.hash_pandas_object(df[cols], index=False).values.tobytes()).hexdigest()
