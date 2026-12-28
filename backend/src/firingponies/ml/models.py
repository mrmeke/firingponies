"""Win-probability models. Every one returns probabilities that sum to one within each race."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import lightgbm as lgb
import numpy as np
import xgboost as xgb
from catboost import CatBoost, Pool
from scipy import sparse
from scipy.optimize import minimize
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression

from .groups import Groups

EPS = 1e-6


@dataclass
class Design:
    """What a model sees. ``finish`` and ``won`` are for fitting only; ``predict`` never reads them."""

    X: np.ndarray
    race: np.ndarray
    won: np.ndarray | None = None
    day: np.ndarray | None = None
    finish: np.ndarray | None = None
    ids: dict[str, np.ndarray] = field(default_factory=dict)  # horse, jockey and trainer codes; -1 = unknown

    def take(self, rows: np.ndarray) -> Design:
        cut = lambda a: None if a is None else a[rows]  # noqa: E731
        return Design(
            self.X[rows], self.race[rows], cut(self.won), cut(self.day), cut(self.finish),
            {k: v[rows] for k, v in self.ids.items()},
        )  # fmt: skip


class RaceModel(ABC):
    name: str
    uses_context = False  # tree models also see race-level values

    @abstractmethod
    def fit(self, d: Design) -> RaceModel: ...

    @abstractmethod
    def predict(self, d: Design) -> np.ndarray: ...


def _scale(X: np.ndarray) -> np.ndarray:
    s = X.std(axis=0)
    return np.where(s > 1e-12, s, 1.0)


def latest_fifth(day: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Boosted models pick their number of trees on the latest fifth of the training days, then refit on all."""
    days = np.unique(day)
    cut = days[-max(1, len(days) // 5)]
    return day < cut, day >= cut


class Logistic(RaceModel):
    name = "logistic"

    def __init__(self, alpha: float = 10.0) -> None:
        self.alpha = alpha

    def fit(self, d):
        X, race, won = d.X, d.race, d.won
        self.scale = _scale(X)
        g = Groups(race)
        # Field size sets the base rate, so it enters as a feature and cancels when normalised.
        Z = np.column_stack([X / self.scale, np.log(g.spread(g.sizes))])
        self.m = LogisticRegression(alpha=self.alpha, max_iter=1000).fit(Z, won)
        return self

    def predict(self, d):
        X, g = d.X, Groups(d.race)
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

    def fit(self, d):
        self.scale = _scale(d.X)
        Z, g = d.X / self.scale, Groups(d.race)
        y = g.targets(d.won)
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

    def predict_draws(self, d: Design) -> np.ndarray:
        """Posterior draws of each runner's probability, shape (runners, draws)."""
        g = Groups(d.race)
        eta = (d.X / self.scale) @ self.samples
        eta -= np.maximum.reduceat(eta, g.starts, axis=0)[g.index]
        e = np.exp(eta)
        return e / g.sum(e)[g.index]

    def predict(self, d):
        return self.predict_draws(d).mean(axis=1)

    def contributions(self, X) -> np.ndarray:
        """Each feature's effect on log-odds, relative to the average rival."""
        return X / self.scale * self.coef


class RankLogit(RaceModel):
    """Plackett-Luce ranking model: learns from who came second and third, not only from who won.

    Lower places say less about ability, because beaten horses are often eased, so they count for less.
    A final scale fitted on wins alone puts the probabilities back on the win scale.
    """

    name = "rank"
    STAGE_WEIGHTS = (1.0, 0.5, 0.25)

    def __init__(self, precision: float = 100.0) -> None:
        self.precision = precision

    def fit(self, d):
        self.scale = _scale(d.X)
        Z = d.X / self.scale
        finish = d.finish if d.finish is not None else np.where(d.won > 0, 1.0, np.nan)
        rows, race, y, weight = [], [], [], []
        left = np.ones(len(Z), bool)
        for place, w in enumerate(self.STAGE_WEIGHTS, 1):
            idx = np.flatnonzero(left)
            hit = (finish[idx] == place).astype(float)
            rows.append(idx), race.append(d.race[idx].astype(np.int64) * 4 + place), y.append(hit)
            weight.append(np.full(len(idx), w))
            left &= finish != place
        rows, race, y = np.concatenate(rows), np.concatenate(race), np.concatenate(y)
        g = Groups(race)
        S, y, w = Z[rows], g.targets(y), np.concatenate(weight)
        total = g.spread(g.sum(y))

        def objective(b):
            lp = g.log_softmax(S @ b)
            loss = -((w * y) @ lp) + 0.5 * self.precision * b @ b
            return loss, S.T @ (w * (np.exp(lp) * total - y)) + self.precision * b

        self.coef = minimize(objective, np.zeros(Z.shape[1]), jac=True, method="L-BFGS-B").x
        g, eta = Groups(d.race), Z @ self.coef
        t = g.targets(d.won)
        self.power = float(minimize(lambda k: -(t @ g.log_softmax(k[0] * eta)), [1.0], method="Nelder-Mead").x[0])
        return self

    def predict(self, d):
        return Groups(d.race).softmax(self.power * (d.X / self.scale) @ self.coef)


class HierarchicalBayes(RaceModel):
    """Conditional logit in which every horse, jockey and trainer also has its own effect.

    Each family of effects has its own spread, learned from the data (empirical Bayes). A family that explains
    nothing shrinks to zero, and a jockey with four rides stays near the average. The posterior uses a diagonal
    approximation, so intervals ignore correlation between effects.
    """

    name = "hierarchical"

    def __init__(self, em_steps: int = 6, draws: int = 60, seed: int = 7) -> None:
        self.em_steps, self.draws, self.seed = em_steps, draws, seed

    def _matrix(self, d: Design) -> sparse.csr_matrix:
        blocks = [sparse.csr_matrix(d.X / self.scale)]
        for name, levels in self.levels.items():
            pos = np.searchsorted(levels, d.ids[name])
            pos = np.minimum(pos, len(levels) - 1)
            known = levels[pos] == d.ids[name]
            blocks.append(sparse.csr_matrix((known.astype(float), (np.arange(len(pos)), pos)), (len(pos), len(levels))))
        return sparse.hstack(blocks, format="csr")

    def fit(self, d):
        self.scale = _scale(d.X)
        self.levels = {k: np.unique(v[v >= 0]) for k, v in d.ids.items() if (v >= 0).any()}
        sizes = [d.X.shape[1], *(len(v) for v in self.levels.values())]
        family = np.repeat(np.arange(len(sizes)), sizes)
        M, g = self._matrix(d), Groups(d.race)
        y = g.targets(d.won)
        w = g.spread(g.sum(y))
        MT, M2 = M.T.tocsr(), M.multiply(M).T.tocsr()
        spread = np.full(len(sizes), 0.05)
        b = np.zeros(M.shape[1])
        for _ in range(self.em_steps):
            tau = (1 / spread)[family]

            def objective(b, tau=tau):
                lp = g.log_softmax(M @ b)
                return -(y @ lp) + 0.5 * (tau * b) @ b, MT @ (np.exp(lp) * w - y) + tau * b

            b = minimize(objective, b, jac=True, method="L-BFGS-B", options={"maxiter": 200}).x
            p = g.softmax(M @ b)
            var = 1 / (M2 @ (p * (1 - p) * w) + tau)
            spread = np.clip(np.bincount(family, b**2 + var) / np.maximum(sizes, 1), 1e-6, 2.0)
        self.coef, self.var = b, var
        self.spread = dict(zip(["features", *self.levels], np.sqrt(spread).round(4).tolist(), strict=True))
        # What an unknown horse, jockey or trainer could be worth.
        self.family_var = dict(zip(self.levels, spread[1:], strict=True))
        return self

    def predict(self, d):
        rng, M, g = np.random.default_rng(self.seed), self._matrix(d), Groups(d.race)
        mean, var = M @ self.coef, M.multiply(M) @ self.var
        for name, levels in self.levels.items():
            var = var + np.where(np.isin(d.ids[name], levels), 0, self.family_var[name])
        z = rng.standard_normal((len(mean), self.draws))
        return np.mean([g.softmax(mean + np.sqrt(var) * z[:, i]) for i in range(self.draws)], axis=0)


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

    def fit(self, d):
        X, race = d.X, d.race
        a, b = latest_fifth(d.day)
        ga, gb = Groups(race[a]), Groups(race[b])
        ya, yb = ga.targets(d.won[a]), gb.targets(d.won[b])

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
        y = g.targets(d.won)
        self.m = lgb.train(self._params(g, y), lgb.Dataset(X, y), self.rounds)
        return self

    def predict(self, d):
        return Groups(d.race).softmax(self.m.predict(d.X, raw_score=True))

    def importance(self) -> np.ndarray:
        return self.m.feature_importance("gain")


class XgBoosting(RaceModel):
    """XGBoost on the same race-level likelihood as the LightGBM model."""

    name = "xgboost"
    uses_context = True

    def __init__(self, max_rounds: int = 400, seed: int = 7) -> None:
        self.max_rounds, self.seed = max_rounds, seed

    def fit(self, d):
        params = {
            "eta": 0.03, "max_depth": 3, "min_child_weight": 5.0, "lambda": 20.0, "subsample": 0.8,
            "colsample_bytree": 0.7, "tree_method": "hist", "max_bin": 64, "seed": self.seed, "nthread": 1,
            "base_score": 0.0, "disable_default_eval_metric": 1,
        }  # fmt: skip

        def softmax_loss(g, y):
            weight = g.spread(g.sum(y))

            def objective(pred, _data):
                p = g.softmax(pred)
                return (p - y) * weight, np.maximum(p * (1 - p) * weight, 1e-6)

            return objective

        a, b = latest_fifth(d.day)
        ga, gb = Groups(d.race[a]), Groups(d.race[b])
        ya, yb = ga.targets(d.won[a]), gb.targets(d.won[b])
        probe = xgb.train(
            params, xgb.DMatrix(d.X[a], ya), self.max_rounds, evals=[(xgb.DMatrix(d.X[b], yb), "later")],
            obj=softmax_loss(ga, ya), early_stopping_rounds=40, verbose_eval=False,
            custom_metric=lambda pred, _: ("loss", -(yb @ gb.log_softmax(pred)) / max(gb.count, 1)),
        )  # fmt: skip
        g = Groups(d.race)
        y = g.targets(d.won)
        self.m = xgb.train(params, xgb.DMatrix(d.X, y), probe.best_iteration + 1, obj=softmax_loss(g, y))
        return self

    def predict(self, d):
        return Groups(d.race).softmax(self.m.predict(xgb.DMatrix(d.X), output_margin=True).astype(float))


class CatBoosting(RaceModel):
    """CatBoost with its built-in race-level softmax loss."""

    name = "catboost"
    uses_context = True

    def __init__(self, max_rounds: int = 120, seed: int = 7) -> None:
        self.max_rounds, self.seed = max_rounds, seed

    def fit(self, d):
        params = {
            "loss_function": "QuerySoftMax", "learning_rate": 0.12, "depth": 4, "l2_leaf_reg": 20.0,
            "border_count": 32, "random_seed": self.seed, "thread_count": 1, "verbose": False,
            "allow_writing_files": False,
        }  # fmt: skip
        # Races nobody is recorded as winning carry no information for this loss.
        won = Groups(d.race).targets(d.won)
        a, b = latest_fifth(d.day)
        probe = CatBoost({**params, "iterations": self.max_rounds, "early_stopping_rounds": 15}).fit(
            Pool(d.X[a], won[a], group_id=d.race[a]), eval_set=Pool(d.X[b], won[b], group_id=d.race[b])
        )
        rounds = max(1, probe.get_best_iteration() + 1)
        self.m = CatBoost({**params, "iterations": rounds}).fit(Pool(d.X, won, group_id=d.race))
        return self

    def predict(self, d):
        return Groups(d.race).softmax(self.m.predict(d.X, prediction_type="RawFormulaVal"))


class Forest(RaceModel):
    name = "forest"
    uses_context = True

    def __init__(self, trees: int = 120, seed: int = 7) -> None:
        self.trees, self.seed = trees, seed

    def fit(self, d):
        # Leaves grow with the data; tiny leaves on a big sample cost time and add nothing.
        leaf = max(40, len(d.X) // 1000)
        self.m = RandomForestClassifier(
            self.trees, min_samples_leaf=leaf, max_features="sqrt", max_samples=0.5, random_state=self.seed, n_jobs=1
        ).fit(d.X, d.won)
        return self

    def predict(self, d):
        return Groups(d.race).normalise(np.clip(self.m.predict_proba(d.X)[:, 1], EPS, None))


def default_models() -> list[RaceModel]:
    """Simple models first. The question is always whether the later ones earn their complexity."""
    return [
        Logistic(), BayesLogit(), RankLogit(), HierarchicalBayes(),
        GradientBoosting(), XgBoosting(), CatBoosting(), Forest(),
    ]  # fmt: skip
