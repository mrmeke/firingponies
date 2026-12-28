"""Turning prices into probabilities, one race at a time."""

from __future__ import annotations

import numpy as np
from scipy.optimize import brentq


def book(decimal_odds: np.ndarray) -> float:
    """Sum of raw implied probabilities. Above 1 by the operator's margin."""
    return float(np.sum(1.0 / np.asarray(decimal_odds, float)))


def proportional(decimal_odds: np.ndarray) -> np.ndarray:
    """Scale implied probabilities to sum to one.

    Exact for pari-mutuel final odds, where takeout is the same for every runner.
    """
    q = 1.0 / np.asarray(decimal_odds, float)
    return q / q.sum()


def power(decimal_odds: np.ndarray) -> np.ndarray:
    """Raise implied probabilities to the exponent that makes them sum to one.

    Shifts more of the margin onto longshots than proportional scaling does. Better suited to quoted
    prices such as a morning line, where the margin is not spread evenly.
    """
    q = 1.0 / np.asarray(decimal_odds, float)
    if len(q) < 2 or abs(q.sum() - 1) < 1e-12:
        return q / q.sum()
    k = brentq(lambda k: np.sum(q**k) - 1, 1e-3, 100)
    return q**k


def from_pool(amounts: np.ndarray) -> np.ndarray:
    a = np.asarray(amounts, float)
    return a / a.sum()


def fair_odds(p: float) -> float:
    return float("inf") if p <= 0 else 1.0 / p


def edge(p: float, decimal_odds: float) -> float:
    """Expected profit per 1 staked if the price were guaranteed. In a pari-mutuel pool it is not."""
    return p * decimal_odds - 1.0
