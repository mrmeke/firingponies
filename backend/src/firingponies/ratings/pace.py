"""Pace figures from each runner's own sectional times.

A runner with no sectional times of its own gets no pace figure. The leader's fractions are never used
to stand in for another horse: how far back a horse was says nothing exact about its time.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .speed import MIN_PAR_RACES, POINTS, prior_stats

EARLY_UP_TO = 0.45  # share of the race the early call may cover
LATE_FROM_HOME = (330, 880)  # yards left at the late call: roughly the last 300 to 800 metres
LATE_TARGET = 656  # 600 metres
COLUMNS = ["early", "middle", "late", "finish_kick", "early_share", "style", "pace_se"]


def summarise_calls(calls: pd.DataFrame, runners: pd.DataFrame) -> pd.DataFrame:
    """Turn call-by-call times into early, middle and late speeds in metres per second.

    ``calls``: entry_id, distance_yards (from the start), elapsed_s, position.
    ``runners``: indexed by entry_id with race distance_yards and finish_time_s.
    """
    out = pd.DataFrame(index=runners.index, columns=["v_early", "v_middle", "v_late", "early_pos"], dtype=float)
    c = calls.dropna(subset=["distance_yards", "elapsed_s"])
    c = c[(c["elapsed_s"] > 0) & (c["distance_yards"] > 0)].merge(
        runners[["distance_yards", "finish_time_s"]].add_prefix("race_"), left_on="entry_id", right_index=True
    )
    c["to_go"] = c["race_distance_yards"] - c["distance_yards"]
    first = c[c["distance_yards"] <= EARLY_UP_TO * c["race_distance_yards"]]
    first = first.sort_values("distance_yards").groupby("entry_id").last()
    last = c[c["to_go"].between(*LATE_FROM_HOME)]
    last = last.assign(gap=(last["to_go"] - LATE_TARGET).abs()).sort_values("gap").groupby("entry_id").first()

    out["v_early"] = first["distance_yards"] / first["elapsed_s"]
    out["early_pos"] = first["position"]
    out["v_late"] = last["to_go"] / (last["race_finish_time_s"] - last["elapsed_s"])
    both = first.join(last, how="inner", rsuffix="_l")
    dist, secs = both["distance_yards_l"] - both["distance_yards"], both["elapsed_s_l"] - both["elapsed_s"]
    out["v_middle"] = (dist / secs).where((dist > 0) & (secs > 0))
    out[["v_early", "v_middle", "v_late"]] *= 0.9144
    # Anything outside a horse's physical range is a data error, not a performance.
    for v in ("v_early", "v_middle", "v_late"):
        out[v] = out[v].where(out[v].between(8, 22))
    return out


def pace_figures(df: pd.DataFrame) -> pd.DataFrame:
    """``df`` carries the columns from ``summarise_calls``. Pars use earlier race days only."""
    out = pd.DataFrame(np.nan, index=df.index, columns=COLUMNS)
    have = df["v_early"].notna() | df["v_late"].notna()
    if not have.any():
        return out
    d = df[have].copy()
    d["surface"] = d["surface"].fillna("unknown")
    d["dist"] = (d["distance_yards"] / 110).round()
    keys = ["track_id", "surface", "dist"]
    for part in ("early", "middle", "late"):
        d["lp"] = np.log(d[f"v_{part}"])
        par = prior_stats(d, keys, "lp")
        enough = par["n"] >= MIN_PAR_RACES * 5  # counted in runners here, not races
        out.loc[have, part] = (100 + POINTS * (d["lp"] - par["mean"])).where(enough)
        if part == "late":
            out.loc[have, "pace_se"] = (POINTS * par["sd"] / np.sqrt(par["n"])).where(enough)
    whole = d["distance_yards"] * 0.9144 / d["finish_time_s"]
    out.loc[have, "early_share"] = d["v_early"] / whole
    out.loc[have, "finish_kick"] = 100 * (d["v_late"] / d["v_middle"].fillna(d["v_early"]) - 1)

    n = d.groupby("race_id")["entry_id"].transform("size")
    given = d["early_pos"]
    # Without a stated position, rank runners by their own early times, if every runner has one.
    whole_field = d["v_early"].notna().groupby(d["race_id"]).transform("all") & (n == d["field_size"])
    ranked = d.groupby("race_id")["v_early"].rank(ascending=False, method="min").where(whole_field)
    out.loc[have, "style"] = ((given.fillna(ranked) - 1) / (d["field_size"] - 1).clip(lower=1)).clip(0, 1)
    return out
