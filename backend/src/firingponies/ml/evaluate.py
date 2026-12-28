"""Scoring, calibration and honest uncertainty."""

from __future__ import annotations

import numpy as np

from .groups import Groups


def race_log_loss(p: np.ndarray, race: np.ndarray, won: np.ndarray) -> np.ndarray:
    """Minus log probability given to the winner, one value per race."""
    g = Groups(race)
    return -g.sum(g.targets(won) * np.log(np.clip(p, 1e-9, 1)))


def calibration_table(p: np.ndarray, won: np.ndarray, edges=(0, 0.03, 0.06, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 1)):
    rows = []
    b = np.digitize(p, edges[1:-1])
    for i in range(len(edges) - 1):
        m = b == i
        n = int(m.sum())
        if n:
            rate = float(won[m].mean())
            rows.append(
                {
                    "low": edges[i],
                    "high": edges[i + 1],
                    "n": n,
                    "predicted": float(p[m].mean()),
                    "observed": rate,
                    "se": float(np.sqrt(max(rate * (1 - rate), 1 / n) / n)),
                }
            )
    return rows


def calibration_error(table: list[dict]) -> float:
    total = sum(r["n"] for r in table)
    return sum(r["n"] * abs(r["predicted"] - r["observed"]) for r in table) / total


def calibration_slope(p: np.ndarray, race: np.ndarray, won: np.ndarray) -> float:
    """Exponent that best rescales p. 1 is ideal, below 1 is overconfident, above 1 is too timid."""
    from scipy.optimize import minimize_scalar

    g, lp = Groups(race), np.log(np.clip(p, 1e-9, 1))
    y = g.targets(won)
    return float(minimize_scalar(lambda a: -(y @ g.log_softmax(a * lp)), bounds=(0.05, 5), method="bounded").x)


def cluster_bootstrap(values: np.ndarray, cluster: np.ndarray, n: int = 2000, seed: int = 7) -> tuple[float, float]:
    """95% interval for a mean, resampling whole clusters."""
    _, code = np.unique(cluster, return_inverse=True)
    s, c = np.bincount(code, values), np.bincount(code)
    idx = np.random.default_rng(seed).integers(0, len(s), (n, len(s)))
    means = s[idx].sum(axis=1) / c[idx].sum(axis=1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def ratio_bootstrap(num: np.ndarray, den: np.ndarray, cluster: np.ndarray, n: int = 2000, seed: int = 7):
    """95% interval for sum(num) / sum(den), resampling whole clusters. Used for return on stakes."""
    _, code = np.unique(cluster, return_inverse=True)
    a, b = np.bincount(code, num), np.bincount(code, den)
    idx = np.random.default_rng(seed).integers(0, len(a), (n, len(a)))
    r = a[idx].sum(axis=1) / b[idx].sum(axis=1)
    return float(np.quantile(r, 0.025)), float(np.quantile(r, 0.975))


def score(p: np.ndarray, race: np.ndarray, won: np.ndarray, cluster: np.ndarray, baseline: np.ndarray | None = None):
    """Metrics for one model. ``cluster`` is per race. ``baseline`` is another model's per-race loss."""
    g = Groups(race)
    loss = race_log_loss(p, race, won)
    uniform = np.log(g.sizes)
    top = np.zeros(len(p))
    best = np.maximum.reduceat(p, g.starts)
    tied = p >= g.spread(best) - 1e-12
    top[tied] = 1
    top = g.normalise(top)
    table = calibration_table(p, won)
    out = {
        "races": g.count,
        "log_loss": float(loss.mean()),
        "r2_vs_equal_chance": float(1 - loss.sum() / uniform.sum()),
        "brier": float(np.mean((p - won) ** 2)),
        "calibration_error": calibration_error(table),
        "calibration_slope": calibration_slope(p, race, won),
        "top_pick_win_rate": float(g.sum(top * won).mean()),
        "calibration": table,
    }
    if baseline is not None:
        d = loss - baseline
        lo, hi = cluster_bootstrap(d, cluster)
        out["vs_morning_line"] = {"diff": float(d.mean()), "low": lo, "high": hi}
    return out, loss
