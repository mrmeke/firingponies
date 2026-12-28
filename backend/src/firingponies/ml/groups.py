"""Per-race arithmetic on flat arrays. ``race`` holds integer codes and rows of a race are contiguous."""

from __future__ import annotations

import numpy as np


class Groups:
    def __init__(self, race: np.ndarray) -> None:
        race = np.asarray(race)
        change = np.flatnonzero(race[1:] != race[:-1]) + 1
        self.starts = np.concatenate([[0], change]) if len(race) else np.array([], int)
        self.sizes = np.diff(np.concatenate([self.starts, [len(race)]]))
        self.count = len(self.starts)
        if len(np.unique(race)) != self.count:
            raise ValueError("rows of a race must be contiguous")
        self.index = np.repeat(np.arange(self.count), self.sizes)

    def sum(self, x: np.ndarray) -> np.ndarray:
        return np.add.reduceat(x, self.starts, axis=0)

    def spread(self, per_race: np.ndarray) -> np.ndarray:
        return per_race[self.index]

    def normalise(self, x: np.ndarray) -> np.ndarray:
        return x / self.spread(self.sum(x))

    def softmax(self, eta: np.ndarray) -> np.ndarray:
        e = eta - self.spread(np.maximum.reduceat(eta, self.starts))
        return self.normalise(np.exp(e))

    def log_softmax(self, eta: np.ndarray) -> np.ndarray:
        m = np.maximum.reduceat(eta, self.starts)
        e = eta - self.spread(m)
        return e - self.spread(np.log(self.sum(np.exp(e))))

    def targets(self, won: np.ndarray) -> np.ndarray:
        """Share the win equally in a dead heat, so each race carries a weight of one (or zero)."""
        k = self.sum(won.astype(float))
        return won / self.spread(np.where(k > 0, k, 1))
