"""Combine models by a log-linear pool: p is proportional to the product of p_k ** w_k.

Fitting the weights on out-of-sample predictions both combines and calibrates. If the inputs are
overconfident the weights sum to less than one, which flattens the result. A Gaussian prior holds the
weights near an equal split, because a few days of predictions cannot support much more.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize

from .groups import Groups


class LogPool:
    def __init__(self, prior_strength: float = 50.0, prior: tuple[float, ...] | None = None) -> None:
        self.prior_strength = prior_strength
        self.prior = prior  # None means an equal split

    def fit(self, P: np.ndarray | None, race: np.ndarray | None, won: np.ndarray | None, k: int) -> LogPool:
        """``P`` has one column of probabilities per model. With no data, use equal weights."""
        prior = np.full(k, 1 / k) if self.prior is None else np.asarray(self.prior, float)
        self.w, self.cov = prior, np.eye(k) / self.prior_strength
        if P is None or len(P) == 0:
            return self
        L, g = np.log(np.clip(P, 1e-9, 1)), Groups(race)
        y = g.targets(won)
        weight = g.spread(g.sum(y))
        tau = self.prior_strength

        def objective(w):
            lp = g.log_softmax(L @ w)
            d = w - prior
            return -(y @ lp) + 0.5 * tau * d @ d, L.T @ (np.exp(lp) * weight - y) + tau * d

        self.w = minimize(objective, prior, jac=True, method="L-BFGS-B").x
        p = g.softmax(L @ self.w)
        mean = g.sum(L * p[:, None])
        H = (L * (p * weight)[:, None]).T @ L - (mean * g.sum(y)[:, None]).T @ mean + tau * np.eye(k)
        self.cov = np.linalg.inv(H)
        return self

    def predict(self, P: np.ndarray, race: np.ndarray) -> np.ndarray:
        return Groups(race).softmax(np.log(np.clip(P, 1e-9, 1)) @ self.w)

    def predict_interval(
        self, P: np.ndarray, race: np.ndarray, col: int, draws: np.ndarray, seed: int = 7, level: float = 0.90
    ) -> tuple[np.ndarray, np.ndarray]:
        """Interval from two sources: posterior draws of one component, and the pool weights.

        It leaves out error in the tree models and in the choice of features, so it is a lower bound
        on the real uncertainty.
        """
        rng = np.random.default_rng(seed)
        n = draws.shape[1]
        W = rng.multivariate_normal(self.w, self.cov, size=n)
        L = np.log(np.clip(P, 1e-9, 1))
        g = Groups(race)
        out = np.empty((len(P), n))
        for i in range(n):
            Li = L.copy()
            Li[:, col] = np.log(np.clip(draws[:, i], 1e-9, 1))
            out[:, i] = g.softmax(Li @ W[i])
        a = (1 - level) / 2
        return np.quantile(out, a, axis=1), np.quantile(out, 1 - a, axis=1)
