"""Speed figures comparable across tracks, distances and days.

1. Pace is log(time / distance), from the runner's own time.
2. Par is the average winning pace for that track, surface and distance, using earlier race days only,
   and shrunk towards the all-track average for the distance when there is little history.
3. The daily variant is how fast or slow winners ran against par at that track on that day.
4. Figure = 100 - 500 x (pace - par - variant). Higher is faster; 5 points is about 1% of time.

A figure depends on the whole day's racing, so it becomes known only when that day's last result does.

The plain variant partly absorbs class: a strong card looks like a fast track. ``class_adjusted`` removes
the average gap between each class and par, learned from earlier days, before working out the variant.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PAR_PRIOR_RACES = 10
VARIANT_PRIOR_RACES = 3
CLASS_PRIOR_RACES = 20
POINTS = 500
MIN_PAR_RACES = 5  # no figure at all until a par rests on at least this many earlier races

COLUMNS = ["raw_speed", "distance_adjusted", "track_adjusted", "figure", "class_adjusted", "std_error", "par_races"]


def prior_stats(df: pd.DataFrame, keys: list[str], value: str) -> pd.DataFrame:
    """Mean, count and spread of ``value`` by key over strictly earlier race days."""
    v = df[value]
    daily = df.assign(_sq=v**2).groupby([*keys, "race_date"], observed=True).agg(
        n=(value, "count"), total=(value, "sum"), sq=("_sq", "sum")
    ).sort_index()  # fmt: skip
    past = daily.groupby(level=list(range(len(keys)))).cumsum() - daily
    hit = past.reindex(pd.MultiIndex.from_frame(df[[*keys, "race_date"]])).set_index(df.index).fillna(0)
    n = hit["n"].replace(0, np.nan)
    mean = hit["total"] / n
    sd = np.sqrt((hit["sq"] / n - mean**2).clip(lower=0) * n / (n - 1).where(n > 1))
    return pd.DataFrame({"mean": mean, "n": hit["n"], "sd": sd})


def _variant(winners: pd.DataFrame, dev: pd.Series) -> tuple[pd.Series, pd.Series]:
    day = dev.groupby([winners["track_id"], winners["surface"], winners["race_date"]])
    k = day.transform("count")
    return day.transform("median") * k / (k + VARIANT_PRIOR_RACES), k


def speed_figures(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(np.nan, index=df.index, columns=COLUMNS)
    out["figure_known_at"] = df["result_known_at"]
    ok = df["finish_time_s"].gt(0) & df["distance_yards"].gt(0) & df["result_known_at"].notna()
    if not ok.any():
        return out.assign(variant=np.nan, variant_se=np.nan, variant_races=np.nan)
    d = df.loc[ok, ["race_id", "track_id", "surface", "distance_yards", "race_date", "finish_time_s"]].copy()
    d["race_class"] = df["race_class"] if "race_class" in df else None
    d["surface"] = d["surface"].fillna("unknown")
    d["dist"] = (d["distance_yards"] / 110).round()  # half-furlongs
    # Trotters in one race may start from different marks, so each is timed over the distance it went.
    went = df["own_distance_yards"].fillna(df["distance_yards"]) if "own_distance_yards" in df else df["distance_yards"]
    d["pace"] = np.log(d["finish_time_s"] / went[ok])
    d["known"] = df.loc[ok, "result_known_at"]
    win = d.loc[d.groupby("race_id")["pace"].idxmin()].copy()

    base = prior_stats(win, ["surface", "dist"], "pace")
    local = prior_stats(win, ["track_id", "surface", "dist"], "pace")
    w = local["n"] / (local["n"] + PAR_PRIOR_RACES)
    enough = base["n"] >= MIN_PAR_RACES
    win["base_par"] = base["mean"].where(enough)
    win["par"] = np.where(local["n"] > 0, w * local["mean"].fillna(0) + (1 - w) * base["mean"], base["mean"])
    win["par"] = win["par"].where(enough)
    win["par_races"] = local["n"]
    win["dev"] = win["pace"] - win["par"]
    win["variant"], k = _variant(win, win["dev"])

    spread = base["sd"].fillna(0.02)
    win["variant_se"] = spread / np.sqrt(k + VARIANT_PRIOR_RACES)
    win["se"] = POINTS * np.hypot(spread / np.sqrt(local["n"] + PAR_PRIOR_RACES), win["variant_se"])
    win["variant_races"] = k

    if win["race_class"].notna().any():
        c = win.assign(race_class=win["race_class"].fillna("unknown"))
        gap = prior_stats(c, ["race_class"], "dev")
        gap = (gap["mean"] * gap["n"] / (gap["n"] + CLASS_PRIOR_RACES)).fillna(0)
        win["class_variant"], _ = _variant(win, win["dev"] - gap)
    else:
        win["class_variant"] = np.nan

    per_race = ["base_par", "par", "variant", "class_variant", "se", "par_races", "variant_se", "variant_races"]
    m = d.merge(win[["race_id", *per_race]], on="race_id", how="left").set_index(d.index)
    out.loc[ok, "raw_speed"] = 0.9144 / np.exp(d["pace"])  # metres per second
    out.loc[ok, "distance_adjusted"] = 100 - POINTS * (m["pace"] - m["base_par"])
    out.loc[ok, "track_adjusted"] = 100 - POINTS * (m["pace"] - m["par"])
    out.loc[ok, "figure"] = 100 - POINTS * (m["pace"] - m["par"] - m["variant"])
    out.loc[ok, "class_adjusted"] = 100 - POINTS * (m["pace"] - m["par"] - m["class_variant"])
    out.loc[ok, "std_error"] = m["se"].where(m["par"].notna())
    out.loc[ok, "par_races"] = m["par_races"]
    out.loc[ok, "figure_known_at"] = d.groupby(["track_id", "race_date"])["known"].transform("max")
    for c in ("variant", "variant_se", "variant_races"):
        out.loc[ok, c] = m[c]
    out["variant"] *= -POINTS  # points, positive = fast surface
    out["variant_se"] *= POINTS
    return out
