"""Speed figures comparable across tracks, distances and days.

1. Pace is log(time / distance).
2. Par is the average winning pace for that track, surface and distance, using earlier race days only,
   and shrunk towards the all-track average for the distance when there is little history.
3. The daily variant is how fast or slow winners ran against par at that track on that day.
4. Figure = 100 - 500 x (pace - par - variant). Higher is faster; 5 points is about 1% of time.

A figure depends on the whole day's racing, so it becomes known only when that day's last result does.
Limitation: the variant partly absorbs class. A strong card looks like a fast track.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PAR_PRIOR_RACES = 10
VARIANT_PRIOR_RACES = 3


def _prior_mean(df: pd.DataFrame, keys: list[str], value: str) -> tuple[pd.Series, pd.Series]:
    """Mean and count of ``value`` by key over strictly earlier race days."""
    daily = df.groupby([*keys, "race_date"], observed=True)[value].agg(["sum", "count"]).sort_index()
    past = daily.groupby(level=list(range(len(keys)))).cumsum() - daily
    idx = pd.MultiIndex.from_frame(df[[*keys, "race_date"]])
    hit = past.reindex(idx)
    n = pd.Series(hit["count"].to_numpy(), index=df.index).fillna(0)
    total = pd.Series(hit["sum"].to_numpy(), index=df.index).fillna(0)
    return total / n.replace(0, np.nan), n


def speed_figures(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame({"figure": np.nan, "figure_known_at": df["result_known_at"]}, index=df.index)
    ok = df["finish_time_s"].gt(0) & df["distance_yards"].gt(0) & df["result_known_at"].notna()
    if not ok.any():
        return out
    d = df.loc[ok, ["race_id", "track_id", "surface", "distance_yards", "race_date", "finish_time_s"]].copy()
    d["surface"] = d["surface"].fillna("unknown")
    d["dist"] = (d["distance_yards"] / 110).round()  # half-furlongs
    d["pace"] = np.log(d["finish_time_s"] / d["distance_yards"])
    d["known"] = df.loc[ok, "result_known_at"]
    winners = d.loc[d.groupby("race_id")["finish_time_s"].idxmin()].copy()

    base, _ = _prior_mean(winners, ["surface", "dist"], "pace")
    local, n = _prior_mean(winners, ["track_id", "surface", "dist"], "pace")
    w = n / (n + PAR_PRIOR_RACES)
    winners["par"] = np.where(local.notna(), w * local.fillna(0) + (1 - w) * base, base)
    winners["dev"] = winners["pace"] - winners["par"]
    day = winners.groupby(["track_id", "surface", "race_date"])["dev"]
    k = day.transform("count")
    winners["variant"] = day.transform("median") * k / (k + VARIANT_PRIOR_RACES)

    m = d.merge(winners[["race_id", "par", "variant"]], on="race_id", how="left").set_index(d.index)
    out.loc[ok, "figure"] = 100 - 500 * (m["pace"] - m["par"] - m["variant"])
    out.loc[ok, "figure_known_at"] = d.groupby(["track_id", "race_date"])["known"].transform("max")
    return out
