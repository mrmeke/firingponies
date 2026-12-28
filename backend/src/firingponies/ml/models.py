"""Win-probability models. Every one returns probabilities that sum to one within each race."""

from __future__ import annotations

from abc import ABC, abstractmethod

import lightgbm as lgb
import numpy as np
from scipy.optimize import minimize
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression

from .groups import Groups

EPS = 1e-6


class RaceModel(ABC):
    name: str
    uses_context = False  # tree models also see race-level values

    @abstractmethod
    def fit(self, X: np.ndarray, race: np.ndarray, won: np.ndarray, day: np.ndarray) -> RaceModel: ...

    @abstractmethod
    def predict(self, X: np.ndarray, race: np.ndarray) -> np.ndarray: ...


def _scale(X: np.ndarray) -> np.ndarray:
    s = X.std(axis=0)
    return np.where(s > 1e-12, s, 1.0)


class Logistic(RaceModel):
    name = "logistic"

    def __init__(self, alpha: float = 10.0) -> None:
        self.alpha = alpha

    def fit(self, X, race, won, day):
        self.scale = _scale(X)
        g = Groups(race)
        # Field size sets the base rate, so it enters as a feature and cancels when normalised.
        Z = np.column_stack([X / self.scale, np.log(g.spread(g.sizes))])
        self.m = LogisticRegression(alpha=self.alpha, max_iter=1000).fit(Z, won)
        return self

    def predict(self, X, race):
        g = Groups(race)
        Z = np.column_stack([X / self.scale, np.log(g.spread(g.sizes))])
        return g.normalise(np.clip(self.m.predict_proba(Z)[:, 1], EPS, None))


class BayesLogit(RaceModel):
    """Conditional logit with a Gaussian prior and a Laplace (normal) approximation to the posterior.

    The prior precision is chosen by maximising the approximate marginal likelihood, so the amount of
    shrinkage comes from the training data rather than from a hand-set constant.
    """

    name = "bayes"
    PRECISIONS = (1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0, 3000.0)

    def __init__(self, draws: int = 200, seed: int = 7) -> None:
        self.draws, self.seed = draws, seed

    @staticmethod
    def _solve(X, g: Groups, y, tau: float, start):
        def objective(b):
            lp = g.log_softmax(X @ b)
            return -(y @ lp) + 0.5 * tau * b @ b, X.T @ (np.exp(lp) * g.spread(g.sum(y)) - y) + tau * b

        b = minimize(objective, start, jac=True, method="L-BFGS-B", options={"maxiter": 500}).x
        p = g.softmax(X @ b)
        w = g.spread(g.sum(y))
        mean = g.sum(X * p[:, None])
        H = (X * (p * w)[:, None]).T @ X - (mean * g.sum(y)[:, None]).T @ mean + tau * np.eye(len(b))
        sign, logdet = np.linalg.slogdet(H)
        evidence = y @ g.log_softmax(X @ b) - 0.5 * tau * b @ b + 0.5 * len(b) * np.log(tau) - 0.5 * logdet
        return b, H, evidence

    def fit(self, X, race, won, day):
        self.scale = _scale(X)
        Z, g = X / self.scale, Groups(race)
        y = g.targets(won)
        best, b = None, np.zeros(Z.shape[1])
        for tau in sorted(self.PRECISIONS, reverse=True):
            b, H, ev = self._solve(Z, g, y, tau, b)
            if best is None or ev > best[2]:
                best = (b, H, ev, tau)
        self.coef, H, _, self.tau = best
        L = np.linalg.cholesky(H)
        z = np.random.default_rng(self.seed).standard_normal((len(self.coef), self.draws))
        self.samples = self.coef[:, None] + np.linalg.solve(L.T, z)
        return self

    def predict_draws(self, X, race) -> np.ndarray:
        """Posterior draws of each runner's probability, shape (runners, draws)."""
        g = Groups(race)
        eta = (X / self.scale) @ self.samples
        eta -= np.maximum.reduceat(eta, g.starts, axis=0)[g.index]
        e = np.exp(eta)
        return e / g.sum(e)[g.index]

    def predict(self, X, race):
        return self.predict_draws(X, race).mean(axis=1)

    def contributions(self, X) -> np.ndarray:
        """Each feature's effect on log-odds, relative to the average rival."""
        return X / self.scale * self.coef


class GradientBoosting(RaceModel):
    """LightGBM trained on the race-level softmax likelihood, not on independent win/lose rows."""

    name = "gbm"
    uses_context = True

    def __init__(self, max_rounds: int = 400, seed: int = 7) -> None:
        self.max_rounds, self.seed = max_rounds, seed

    def _params(self, g: Groups, y):
        weight = g.spread(g.sum(y))

        def objective(pred, _data):
            p = g.softmax(pred)
            return (p - y) * weight, np.maximum(p * (1 - p) * weight, 1e-6)

        return {
            "objective": objective,
            "learning_rate": 0.03,
            "num_leaves": 8,
            "min_data_in_leaf": 200,
            "min_sum_hessian_in_leaf": 5.0,
            "lambda_l2": 20.0,
            "feature_fraction": 0.7,
            "bagging_fraction": 0.8,
            "bagging_freq": 1,
            "seed": self.seed,
            "deterministic": True,
            "force_row_wise": True,
            "num_threads": 1,
            "verbosity": -1,
        }

    def fit(self, X, race, won, day):
        # Choose the number of trees on the latest fifth of the training days, then refit on all of them.
        days = np.unique(day)
        cut = days[-max(1, len(days) // 5)]
        a, b = day < cut, day >= cut
        ga, gb = Groups(race[a]), Groups(race[b])
        ya, yb = ga.targets(won[a]), gb.targets(won[b])

        def loss(pred, _data):
            return "race_logloss", -(yb @ gb.log_softmax(pred)) / max(gb.count, 1), False

        tr = lgb.Dataset(X[a], ya)
        probe = lgb.train(
            self._params(ga, ya),
            tr,
            self.max_rounds,
            valid_sets=[lgb.Dataset(X[b], yb, reference=tr)],
            feval=loss,
            callbacks=[lgb.early_stopping(40, verbose=False)],
        )
        self.rounds = max(1, probe.best_iteration)
        g = Groups(race)
        y = g.targets(won)
        self.m = lgb.train(self._params(g, y), lgb.Dataset(X, y), self.rounds)
        return self

    def predict(self, X, race):
        return Groups(race).softmax(self.m.predict(X, raw_score=True))


class Forest(RaceModel):
    name = "forest"
    uses_context = True

    def __init__(self, trees: int = 300, seed: int = 7) -> None:
        self.trees, self.seed = trees, seed

    def fit(self, X, race, won, day):
        self.m = RandomForestClassifier(
            self.trees, min_samples_leaf=40, max_features="sqrt", random_state=self.seed, n_jobs=1
        ).fit(X, won)
        return self

    def predict(self, X, race):
        return Groups(race).normalise(np.clip(self.m.predict_proba(X)[:, 1], EPS, None))


def default_models() -> list[RaceModel]:
    return [Logistic(), GradientBoosting(), Forest(), BayesLogit()]
