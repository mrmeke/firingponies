"""Strength rating learned from who beat whom. Needs only finishing order, so it works without times.

Each horse has a rating on the log-odds scale and an uncertainty. After every race, the first three places
update both: beating strong rivals counts for more than beating weak ones. This is one approximate Bayesian
(Laplace) step on the Plackett-Luce model, with the uncertainty growing a little for every day off the track.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PRIOR_VAR = 0.6
DRIFT_PER_DAY = 0.0008
STAGES = 3  # places used; later places are decided more by effort being saved
NEWCOMER_PULL = 0.6  # a debutant starts this far towards its first rivals' average


def strength_ratings(df: pd.DataFrame) -> pd.DataFrame:
    """Post-race rating, variance and number of races for every runner with a result, aligned to ``df``."""
    out = pd.DataFrame(np.nan, index=df.index, columns=["strength", "strength_var", "strength_n", "beat"])
    ok = df["has_result"].astype(bool) & ~df["late_scratch"] & df["horse_id"].notna()
    d = df.loc[ok, ["race_id", "horse_id", "finish_position", "result_known_at", "post_time"]]
    if d.empty:
        return out
    codes, _ = pd.factorize(d["horse_id"])
    mean, var = np.zeros(codes.max() + 1), np.full(codes.max() + 1, PRIOR_VAR)
    seen, last = np.zeros(len(mean), int), np.full(len(mean), np.nan)
    day = d["post_time"].dt.as_unit("ns").astype("int64").to_numpy() / 86_400e9
    finish = d["finish_position"].to_numpy(float)
    # Races enter in the order their results became public.
    order = d.assign(row=np.arange(len(d))).groupby("race_id").agg(at=("result_known_at", "max"), rows=("row", list))
    res = np.full((len(d), 4), np.nan)
    for rows in order.sort_values("at", kind="stable")["rows"]:
        r = np.asarray(rows)
        h, f = codes[r], finish[r]
        new = seen[h] == 0
        var[h] += np.where(new, 0, DRIFT_PER_DAY * np.clip(day[r] - np.nan_to_num(last[h], nan=0), 0, 365))
        var[h] = np.minimum(var[h], PRIOR_VAR)
        if new.any() and not new.all():
            mean[h[new]] = NEWCOMER_PULL * mean[h[~new]].mean()
        before = mean[h].copy()
        grad, curve = np.zeros(len(r)), np.zeros(len(r))
        left = np.ones(len(r), bool)
        for place in range(1, STAGES + 1):
            hit = left & (f == place)
            if not hit.any() or left.sum() < 2:
                break
            p = np.where(left, np.exp(before - before[left].max()), 0)
            p /= p.sum()
            grad += hit / hit.sum() - p
            curve += p * (1 - p)
            left &= ~hit
        var[h] = 1 / (1 / var[h] + curve)
        mean[h] = before + var[h] * grad
        seen[h] += 1
        last[h] = day[r]
        rivals = (before.sum() - before) / max(len(r) - 1, 1)
        res[r] = np.column_stack([mean[h], var[h], seen[h], rivals])
    out.loc[ok, :] = res
    return out
