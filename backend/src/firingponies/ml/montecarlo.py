"""Simulate finishing orders from win probabilities.

Each finishing position is drawn in turn from the runners left, with chance proportional to
p ** gamma. With every gamma at 1 this is the Harville model, which overrates favourites for second and
third. Gammas below 1 correct that and are estimated from past races.
"""

from __future__ import annotations

from collections import Counter

import numpy as np
from scipy.optimize import minimize_scalar

from .groups import Groups


def simulate_orders(p: np.ndarray, gammas: tuple[float, ...] = (1.0, 1.0, 1.0), n: int = 20_000, seed: int = 7):
    """Return an (n, places) array of runner indexes in finishing order."""
    p = np.asarray(p, float)
    if not np.isclose(p.sum(), 1):
        raise ValueError("win probabilities must sum to one")
    places = min(len(gammas), len(p))
    rng = np.random.default_rng(seed)
    logp = np.log(np.clip(p, 1e-12, 1))
    gone = np.zeros((n, len(p)), bool)
    order = np.empty((n, places), int)
    rows = np.arange(n)
    for j in range(places):
        # Adding Gumbel noise to log-weights and taking the largest samples in proportion to the weights.
        score = gammas[j] * logp + rng.gumbel(size=(n, len(p)))
        score[gone] = -np.inf
        pick = score.argmax(axis=1)
        order[:, j] = pick
        gone[rows, pick] = True
    return order


def summarise(p: np.ndarray, gammas=(1.0, 1.0, 1.0), n: int = 20_000, seed: int = 7, top: int = 10) -> dict:
    """Win, place and show chances with simulation error, plus the likeliest exactas."""
    order = simulate_orders(p, gammas, n, seed)
    k = len(p)
    hit = np.array([np.bincount(order[:, j], minlength=k) for j in range(order.shape[1])]) / n
    cum = hit.cumsum(axis=0)
    place = cum[min(1, len(cum) - 1)]
    show = cum[min(2, len(cum) - 1)]
    exactas = Counter(map(tuple, order[:, :2].tolist())).most_common(top) if order.shape[1] > 1 else []
    return {
        "win": cum[0],
        "place": place,
        "show": show,
        "standard_error": float(np.sqrt(0.25 / n)),  # worst case, at a probability of one half
        "exactas": [(a, b, c / n) for (a, b), c in exactas],
        "simulations": n,
    }


def exact_place_show(p: np.ndarray, gammas=(1.0, 1.0, 1.0)) -> tuple[np.ndarray, np.ndarray]:
    """Chances of finishing in the first two and first three under the same model, without simulation."""
    p = np.asarray(p, float)
    n = len(p)
    if n <= 2:
        return np.ones(n), np.ones(n)
    logp = np.log(np.clip(p, 1e-12, 1))
    w2, w3 = np.exp(gammas[1] * (logp - logp.max())), np.exp(gammas[2] * (logp - logp.max()))
    off = 1 - np.eye(n)
    pair = p[:, None] * (w2[None, :] * off) / (w2.sum() - w2)[:, None]  # [first, second]
    place = p + pair.sum(axis=0)
    left = w3.sum() - w3[:, None] - w3[None, :]
    with np.errstate(divide="ignore", invalid="ignore"):
        rate = np.where(off > 0, pair / left, 0.0)
    # Third place: every ordered pair in front that does not include the runner.
    third = w3 * (rate.sum() - rate.sum(axis=0) - rate.sum(axis=1))
    return place, np.minimum(place + third, 1.0)


def expected_rank(p: np.ndarray) -> np.ndarray:
    """Average finishing position implied by win chances: i beats j with probability p_i / (p_i + p_j)."""
    beaten_by = p[None, :] / (p[:, None] + p[None, :])
    return 0.5 + beaten_by.sum(axis=1)  # the 0.5 counts each runner against itself


def fit_gammas(p: np.ndarray, race: np.ndarray, finish: np.ndarray, prior_races: float = 200.0) -> tuple:
    """Estimate the discounts for second and third by maximum likelihood, shrunk lightly towards 1."""
    finish = np.asarray(finish, float)
    p = np.asarray(p, float)
    out = [1.0]
    for place in (2, 3):
        keep = ~(finish < place)  # runners still in contention; unknown finishes are behind third
        r, q, f = np.asarray(race)[keep], p[keep], finish[keep]
        if len(r) == 0:
            out.append(1.0)
            continue
        g = Groups(r)
        valid = g.sum((f == place).astype(float)) == 1
        mask = valid[g.index]
        if mask.sum() == 0:
            out.append(1.0)
            continue
        g, lq, y = Groups(r[mask]), np.log(np.clip(q[mask], 1e-12, 1)), (f[mask] == place).astype(float)

        def nll(gamma, g=g, lq=lq, y=y):
            return -(y @ g.log_softmax(gamma * lq)) + 0.5 * prior_races * (gamma - 1) ** 2

        out.append(float(minimize_scalar(nll, bounds=(0.2, 1.5), method="bounded").x))
    return tuple(out)
