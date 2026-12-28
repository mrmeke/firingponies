"""Compute ratings for everything held, keep the recent ones in the database, and write the rest to files.

Every rating of every run would be tens of millions of rows. The database keeps what the dashboard reads: a year of
performance figures and the last weeks of pre-race ratings. The full history goes to Parquet, one row per runner.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..features.frame import load_frame
from .engine import METHOD, Ratings, compute

MIN_RACES = 200  # below this there is no meaningful par, so nothing is rated
KEEP_PERFORMANCE = ("figure", "class_adjusted", "strength", "early", "late")
PERFORMANCE_DAYS, PRERACE_DAYS = 365, 45
IDENTITY = ["entry_id", "race_id", "horse_id", "horse_name", "race_date", "track_name", "country", "provider", "breed"]


def groups(s: Session) -> list[tuple[str, str, str]]:
    """Kinds of racing are rated apart: a trotter's figure says nothing about a galloper's."""
    found = s.execute(
        text(
            """SELECT provider, breed, discipline FROM races WHERE status = 'official' AND coverage = 'complete'
               GROUP BY 1, 2, 3 HAVING count(*) >= :n ORDER BY 1, 2, 3"""
        ),
        {"n": MIN_RACES},
    )
    return [tuple(r) for r in found]


def _long(values: pd.DataFrame, size, error, known: pd.Series, stage: str, entry: pd.Series) -> Iterator[tuple]:
    for name in values:
        v = values[name].to_numpy(float)
        n = size[name].to_numpy(float) if isinstance(size, pd.DataFrame) else np.asarray(size, float)
        e = error[name].to_numpy(float) if name in error else np.full(len(v), np.nan)
        ok = np.isfinite(v) & np.isfinite(n) & (n >= 1) & known.notna().to_numpy()
        for i in np.flatnonzero(ok):
            se = float(e[i]) if np.isfinite(e[i]) else None
            yield int(entry.iat[i]), stage, name, float(v[i]), se, int(n[i]), known.iat[i].to_pydatetime(), METHOD


def _store_variants(s: Session, df: pd.DataFrame, perf: pd.DataFrame, discipline: str) -> int:
    v = df[["track_id", "race_date", "surface"]].assign(
        value=perf["variant"], std_error=perf["variant_se"], races=perf["variant_races"], known=perf["figure_known_at"]
    )
    v = v.dropna(subset=["value", "std_error", "known"])
    v["surface"] = v["surface"].fillna("unknown")
    v = v.drop_duplicates(["track_id", "race_date", "surface"])
    rows = [
        {
            "track_id": int(r.track_id), "race_date": r.race_date, "surface": r.surface, "discipline": discipline,
            "value": float(r.value), "std_error": float(r.std_error), "races": int(r.races),
            "known_at": r.known.to_pydatetime(), "method": METHOD,
        }
        for r in v.itertuples()
    ]  # fmt: skip
    if rows:
        s.execute(
            text(
                """INSERT INTO track_variants
                     (track_id, race_date, surface, discipline, value, std_error, races, known_at, method)
                   VALUES (:track_id, :race_date, :surface, :discipline, :value, :std_error, :races, :known_at, :method)
                   ON CONFLICT (track_id, race_date, surface, discipline, method) DO UPDATE SET
                     value = excluded.value, std_error = excluded.std_error, races = excluded.races,
                     known_at = excluded.known_at"""
            ),
            rows,
        )
    return len(rows)


def _store_ratings(s: Session, df: pd.DataFrame, r: Ratings, provider: str) -> int:
    entry, last = df["entry_id"], df["race_date"].max()
    day = pd.to_datetime(df["race_date"])
    year = (day > pd.Timestamp(last) - timedelta(days=PERFORMANCE_DAYS)).to_numpy()
    weeks = (day > pd.Timestamp(last) - timedelta(days=PRERACE_DAYS)).to_numpy()
    keep = [c for c in KEEP_PERFORMANCE if c in r.performance and r.performance[c].notna().any()]
    known = r.performance["figure_known_at"]
    s.execute(
        text(
            """DELETE FROM own_ratings o USING entries e, races r WHERE e.id = o.entry_id AND r.id = e.race_id
               AND r.provider = :p AND r.breed = :b AND r.discipline = :d AND o.method = :m"""
        ),
        {"p": provider, "b": df["breed"].iat[0], "d": df["discipline"].iat[0], "m": METHOD},
    )
    n = 0
    cur = s.connection().connection.driver_connection.cursor()
    columns = "entry_id, stage, metric, value, std_error, sample_size, known_at, method"
    with cur.copy(f"COPY own_ratings ({columns}) FROM STDIN") as copy:
        one = pd.Series(1.0, index=entry[year].index)
        done = r.performance.loc[year, keep]
        error = r.performance.loc[year, ["std_error"]].rename(columns={"std_error": "figure"})
        for row in _long(done, one, error, known[year], "performance", entry[year]):
            copy.write_row(row)
            n += 1
        before = (r.prerace[weeks], r.prerace_n[weeks], r.prerace_se[weeks])
        for row in _long(*before, df.loc[weeks, "decision_time"], "prerace", entry[weeks]):
            copy.write_row(row)
            n += 1
    return n


def rate(
    s: Session, provider: str, breed: str, discipline: str, folder: Path | None = None, at: datetime | None = None
) -> dict:
    """``at`` is the time now. Runners in races still to come are rated on what is known by then."""
    df = load_frame(s, provider, breed, discipline, at=at)
    r = compute(df)
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
        after = r.performance.add_prefix("run_")
        before = r.prerace.add_prefix("pre_").join(r.prerace_n.add_prefix("n_")).join(r.prerace_se.add_prefix("se_"))
        whole = pd.concat([df[IDENTITY], after, before], axis=1)
        whole.to_parquet(folder / f"{provider}-{breed}-{discipline}.parquet", compression="zstd", index=False)
    return {
        "races": int(df["race_id"].nunique()),
        "runners": len(df),
        "with_speed_figure": int(r.performance["figure"].notna().sum()),
        "variants": _store_variants(s, df, r.performance, discipline),
        "stored": _store_ratings(s, df, r, provider),
    }
