"""Pari-mutuel arithmetic: takeout, breakage, minimum payouts, dead heats and own-bet impact."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PoolRules:
    takeout: float = 0.17
    breakage_unit: float = 0.10  # returns are rounded down to this step, per 1 staked
    minimum_return: float = 1.05  # a winning ticket is topped up to at least this

    def __post_init__(self) -> None:
        if not 0 <= self.takeout < 1:
            raise ValueError("takeout must be in [0, 1)")

    def round_down(self, value: float) -> float:
        if self.breakage_unit <= 0:
            return value
        # The small constant stops 2.30 becoming 2.20 through floating-point error.
        return math.floor(value / self.breakage_unit + 1e-9) * self.breakage_unit

    def finish(self, value: float) -> float:
        return max(self.round_down(value), self.minimum_return)


def shared_return(
    total: float, on_winners: float, winners: int, on_selection: float, rules: PoolRules, own_stake: float = 0.0
) -> float:
    """Return per 1 staked on a winning selection.

    Covers win (one winner, or several in a dead heat), place (top two) and show (top three). The net pool
    less the winners' own stakes is split equally between winners, then paid pro rata to their backers.
    ``own_stake`` joins the pool on the selection, which is what your bet would really have done.
    """
    if on_selection + own_stake <= 0:
        return 0.0
    net = (total + own_stake) * (1 - rules.takeout)
    profit = net - (on_winners + own_stake)
    if profit <= 0:
        return rules.minimum_return
    return rules.finish(1 + profit / winners / (on_selection + own_stake))


def share_pool_returns(
    amounts: Sequence[float],
    selection: int,
    winners: Sequence[int],
    rules: PoolRules,
    own_stake: float = 0.0,
) -> float:
    """Return per 1 staked on ``selection``, given every runner's pool and which runners are paid."""
    if selection not in winners:
        return 0.0
    a = [float(x) for x in amounts]
    return shared_return(sum(a), sum(a[w] for w in winners), len(winners), a[selection], rules, own_stake)


def win_odds_from_pool(amounts: Sequence[float], selection: int, rules: PoolRules, own_stake: float = 0.0) -> float:
    """Tote win odds as total return per 1, after breakage."""
    return share_pool_returns(amounts, selection, [selection], rules, own_stake)


def paying_places(pool: str, field_size: int) -> int:
    """How many finishing positions a pool pays. North American convention; small fields vary by track."""
    if pool == "win":
        return 1
    if pool == "place":
        return 2 if field_size >= 4 else 1
    if pool == "show":
        return 3 if field_size >= 5 else (2 if field_size == 4 else 1)
    raise ValueError(f"not a straight pool: {pool}")


def winning_selections(finish: Sequence[int | None], places: int) -> list[int]:
    """Indexes paid by a pool. Dead heats for the last place are all paid."""
    return [i for i, f in enumerate(finish) if f is not None and f <= places]
