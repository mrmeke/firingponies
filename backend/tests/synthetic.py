"""Simulated races with known true probabilities, for testing the maths only.

Nothing here is racing data. It must never be loaded into an application database or quoted as a result.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from firingponies.features.frame import prepare


def make(days=16, races_per_day=30, horses=900, seed=1, skill=0.8, noise_market=0.35, signal=True) -> pd.DataFrame:
    """``skill`` scales how much ability matters. ``signal=False`` makes every race a pure lottery."""
    rng = np.random.default_rng(seed)
    ability = rng.normal(0, 1, horses)
    jockey_skill = rng.normal(0, 0.3, 40)
    start = pd.Timestamp("2020-01-01T17:00Z")
    rows, race_id, entry_id = [], 0, 0
    for d in range(days):
        for r in range(races_per_day):
            race_id += 1
            n = int(rng.integers(5, 13))
            hs = rng.choice(horses, n, replace=False)
            js = rng.choice(40, n, replace=False)
            weight = rng.normal(120, 3, n)
            eta = skill * ability[hs] + jockey_skill[js] - 0.05 * (weight - 120)
            if not signal:
                eta = np.zeros(n)
            p = np.exp(eta) / np.exp(eta).sum()
            order = np.argsort(-(np.log(p) + rng.gumbel(size=n)))
            finish = np.empty(n, int)
            finish[order] = np.arange(1, n + 1)
            crowd = eta + rng.normal(0, noise_market, n)
            share = np.exp(crowd) / np.exp(crowd).sum()
            line = eta + rng.normal(0, 2 * noise_market, n)
            line = np.exp(line) / np.exp(line).sum()
            post = start + pd.Timedelta(days=d, minutes=25 * (r % 12))
            for i in range(n):
                entry_id += 1
                rows.append(
                    {
                        "entry_id": entry_id, "race_id": race_id, "horse_id": int(hs[i]) + 1,
                        "jockey_id": int(js[i]) + 1, "trainer_id": None, "sire": None, "horse_name": f"H{hs[i]}",
                        "track_id": r // 12 + 1, "track_name": f"T{r // 12 + 1}",
                        "race_date": (start + pd.Timedelta(days=d)).date(), "post_time": post,
                        "breed": "thoroughbred", "surface": "dirt", "distance_yards": 1320, "going": None,
                        "class_level": None, "purse": None, "race_status": "official", "post_position": i + 1,
                        "program_number": str(i + 1), "age": 4, "sex": "G", "weight_lbs": weight[i],
                        "medication": None, "scratched_at": pd.NaT, "known_at": post - pd.Timedelta(days=1),
                        "finish_position": int(finish[i]), "finish_time_s": 70 - 0.4 * eta[i] + 0.1 * finish[i],
                        "dead_heat": False, "result_known_at": post + pd.Timedelta(minutes=15), "has_result": True,
                        "ml_odds": max(1.05, 0.83 / line[i]), "live_odds": None, "final_price": None,
                        "win_pool": 50_000 * share[i],
                        "place_pool": 20_000 * share[i], "show_pool": 10_000 * share[i],
                        "official_win_return": None, "true_p": p[i],
                    }
                )  # fmt: skip
    return prepare(pd.DataFrame(rows), 10)
