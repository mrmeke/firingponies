"""Chronological out-of-sample predictions. See docs/05-validation-protocol.md."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from ..features.builder import LABELS, FeatureSet, build
from ..market.odds import power
from ..ml.ensemble import LogPool
from ..ml.evaluate import calibration_error, calibration_table, cluster_bootstrap, score
from ..ml.groups import Groups
from ..ml.models import BayesLogit, default_models
from ..ml.montecarlo import exact_place_show, fit_gammas

FEATURE_SETS = ("fundamental", "prerace")
MODEL_NAMES = tuple(m.name for m in default_models())


@dataclass(frozen=True)
class Protocol:
    min_train_days: int = 5
    min_stack_days: int = 3
    jobs: int = 4


@dataclass
class WalkForward:
    predictions: pd.DataFrame  # every out-of-sample row, with one probability column per model
    metrics: dict
    features: FeatureSet
    protocol: Protocol
    weights: dict = field(default_factory=dict)
    gammas: tuple = (1.0, 1.0, 1.0)


def usable(df: pd.DataFrame) -> pd.DataFrame:
    """Races with a known winner and at least two runners."""
    ok = df.groupby("race_id")["won"].transform("sum").ge(1) & df["field_size"].ge(2)
    return df[ok].reset_index(drop=True)


def _design(fs: FeatureSet, model, kind: str, rows: np.ndarray) -> np.ndarray:
    X = fs.X.loc[rows, fs.columns(kind)]
    if model.uses_context:
        X = pd.concat([X, fs.context.loc[rows]], axis=1)
    return X.to_numpy(float)


def _factors(model: BayesLogit, fs: FeatureSet, kind: str, rows: np.ndarray, top: int = 5) -> list[list[dict]]:
    cols = fs.columns(kind)
    C = model.contributions(fs.X.loc[rows, cols].to_numpy(float))
    order = np.argsort(-np.abs(C), axis=1)[:, :top]
    return [
        [
            {"factor": LABELS[cols[j]], "feature": cols[j], "effect": round(float(C[i, j]), 4)}
            for j in order[i]
            if abs(C[i, j]) >= 0.01
        ]
        for i in range(len(rows))
    ]


def fit_predict(df: pd.DataFrame, fs: FeatureSet, train: np.ndarray, test: np.ndarray, day: np.ndarray) -> dict:
    """Fit every base model on ``train`` rows and predict ``test`` rows."""
    race, won = df["race_id"].to_numpy(), df["won"].to_numpy()
    out: dict = {"rows": test}
    for kind in FEATURE_SETS:
        for m in default_models():
            m.fit(_design(fs, m, kind, train), race[train], won[train], day[train])
            Xt = _design(fs, m, kind, test)
            out[f"{kind}:{m.name}"] = m.predict(Xt, race[test])
            if isinstance(m, BayesLogit):
                out[f"{kind}:draws"] = m.predict_draws(Xt, race[test])
                out[f"{kind}:factors"] = _factors(m, fs, kind, test)
    return out


def training_rows(df: pd.DataFrame, before: pd.Timestamp) -> np.ndarray:
    """Rows whose result was public before ``before``, excluding late scratches and incomplete races."""
    known = (df["result_known_at"] < before) | df["late_scratch"]
    whole = known.groupby(df["race_id"]).transform("all")
    return np.flatnonzero((whole & ~df["late_scratch"]).to_numpy())


def benchmarks(df: pd.DataFrame) -> pd.DataFrame:
    g = Groups(df["race_id"].to_numpy())
    equal = 1 / g.spread(g.sizes)
    ml = equal.copy()
    odds = df["ml_odds"].to_numpy(float)
    for a, n in zip(g.starts, g.sizes, strict=True):
        o = odds[a : a + n]
        if np.isfinite(o).all():
            ml[a : a + n] = power(o)
    pool = df["win_pool"].to_numpy(float)
    total = g.spread(g.sum(pool))
    has_pool = np.isfinite(total) & (total > 0)
    # Without pools, final odds give the same shares: takeout is equal for every runner in a race.
    q = 1 / df["final_price"].to_numpy(float)
    book = g.spread(g.sum(q))
    market = np.where(has_pool, pool / np.where(has_pool, total, 1), np.where(np.isfinite(book), q / book, equal))
    return pd.DataFrame({"equal": equal, "morning_line": ml, "final_market": market}, index=df.index)


def run(df: pd.DataFrame, protocol: Protocol = Protocol()) -> WalkForward:
    df = usable(df)
    fs = build(df)
    dates = df["race_date"].to_numpy()
    days = np.unique(dates)
    if len(days) < protocol.min_train_days + protocol.min_stack_days + 1:
        raise ValueError(f"need more than {protocol.min_train_days + protocol.min_stack_days} race days")
    code = np.searchsorted(days, dates)

    def fold(d: int) -> dict:
        test = np.flatnonzero(code == d)
        start = df["decision_time"].iloc[test].min()
        train = training_rows(df, start)
        assert df["result_known_at"].iloc[train].max() < start
        return fit_predict(df, fs, train, test, code)

    folds = Parallel(n_jobs=protocol.jobs)(delayed(fold)(d) for d in range(protocol.min_train_days, len(days)))

    base = [f"{k}:{m}" for k in FEATURE_SETS for m in MODEL_NAMES]
    rows = np.concatenate([f["rows"] for f in folds])
    P = pd.DataFrame({c: np.concatenate([f[c] for f in folds]) for c in base}, index=rows)
    P = P.join(benchmarks(df))
    race, won, live = df["race_id"].to_numpy(), df["won"].to_numpy(), ~df["late_scratch"].to_numpy()
    known_at = df["result_known_at"]

    scored: list[pd.DataFrame] = []
    weights: dict = {}
    gammas = (1.0, 1.0, 1.0)
    for i, f in enumerate(folds):
        if i < protocol.min_stack_days:
            continue
        d, test = protocol.min_train_days + i, f["rows"]
        start = df["decision_time"].iloc[test].min()
        past = rows[(code[rows] < d) & live[rows] & (known_at.iloc[rows] < start).to_numpy()]
        block = P.loc[test].copy()
        for kind in FEATURE_SETS:
            cols = [f"{kind}:{m}" for m in MODEL_NAMES]
            pool = LogPool().fit(P.loc[past, cols].to_numpy(), race[past], won[past], len(cols))
            block[f"{kind}:ensemble"] = pool.predict(P.loc[test, cols].to_numpy(), race[test])
            weights[kind] = dict(zip(MODEL_NAMES, pool.w.round(4).tolist(), strict=True))
            if kind == "prerace":
                lo, hi = pool.predict_interval(
                    P.loc[test, cols].to_numpy(), race[test], MODEL_NAMES.index("bayes"), f[f"{kind}:draws"]
                )
                block["p_low"], block["p_high"] = lo, hi
                block["factors"] = f[f"{kind}:factors"]
                # Discounts for second and third come from earlier out-of-sample ensemble predictions.
                stacked = pool.predict(P.loc[past, cols].to_numpy(), race[past])
                gammas = fit_gammas(stacked, race[past], df["finish_position"].to_numpy(float)[past])
        _straight(block, race[test], gammas)
        # Rescaled benchmarks. Beating a badly scaled price may only mean the scale was wrong.
        for name in ("morning_line", "final_market"):
            fit = LogPool(prior_strength=20, prior=(1.0,)).fit(P.loc[past, [name]].to_numpy(), race[past], won[past], 1)
            block[f"{name}_rescaled"] = fit.predict(P.loc[test, [name]].to_numpy(), race[test])
            weights[f"{name}_rescaled"] = {"exponent": round(float(fit.w[0]), 4)}
        # Diagnostic: does the model add anything to the final market? Prior says no.
        if scored:
            hist = pd.concat(scored)
            hist = hist[hist.index.isin(past)]
            two = ["prerace:ensemble", "final_market"]
            mix = LogPool(prior_strength=20, prior=(0.0, 1.0)).fit(
                hist[two].to_numpy(), race[hist.index], won[hist.index], 2
            )
        else:
            mix = LogPool(prior=(0.0, 1.0)).fit(None, None, None, 2)
        block["market_blend"] = mix.predict(block[["prerace:ensemble", "final_market"]].to_numpy(), race[test])
        weights["market_blend"] = {"model": round(float(mix.w[0]), 4), "final_market": round(float(mix.w[1]), 4)}
        weights["market_blend"]["model_se"] = round(float(np.sqrt(mix.cov[0, 0])), 4)
        scored.append(block)

    pred = pd.concat(scored)
    keep = [c for c in df.columns if c not in pred.columns]
    pred = pred.join(df[keep])
    return WalkForward(pred, evaluate(pred), fs, protocol, weights, gammas)


def _straight(block: pd.DataFrame, race: np.ndarray, gammas: tuple) -> None:
    g = Groups(race)
    p = block["prerace:ensemble"].to_numpy()
    pairs = [exact_place_show(p[a : a + k], gammas) for a, k in zip(g.starts, g.sizes, strict=True)]
    block["p_place"] = np.concatenate([x[0] for x in pairs])
    block["p_show"] = np.concatenate([x[1] for x in pairs])


BENCHMARKS = ["equal", "morning_line", "morning_line_rescaled", "final_market", "final_market_rescaled"]


def model_columns() -> list[str]:
    ours = [f"{k}:{m}" for k in FEATURE_SETS for m in (*MODEL_NAMES, "ensemble")]
    return [*BENCHMARKS, *ours, "market_blend"]


SEGMENTS = {
    "surface": lambda d: d["surface"].fillna("unknown"),
    "distance": lambda d: pd.cut(
        d["distance_yards"], [0, 1000, 1540, 1980, 9999], labels=["under 4.5f", "4.5f to 7f", "7f to 9f", "over 9f"]
    ).astype(str),
    "field size": lambda d: pd.cut(
        d["field_size"], [0, 6, 8, 10, 99], labels=["up to 6", "7 to 8", "9 to 10", "11 or more"]
    ).astype(str),
    "class": lambda d: pd.cut(d["class_level"], 4).astype(str) if d["class_level"].notna().any() else None,
    "track": lambda d: d["track_id"].astype(str),
}


def evaluate(pred: pd.DataFrame) -> dict:
    d = pred[~pred["late_scratch"]]
    race, won = d["race_id"].to_numpy(), d["won"].to_numpy()
    g = Groups(race)
    first = d.iloc[g.starts]
    cluster = (first["track_id"].astype(str) + "|" + first["race_date"].astype(str)).to_numpy()
    losses, out = {}, {}
    for c in ["morning_line", *[m for m in model_columns() if m != "morning_line"]]:
        p = g.normalise(d[c].to_numpy(float))
        out[c], losses[c] = score(p, race, won, cluster, losses.get("morning_line"))
    # The questions that matter, each against the fair (rescaled) version of the benchmark.
    comparisons = {}
    for ours, bench in (
        ("prerace:ensemble", "morning_line"),
        ("prerace:ensemble", "morning_line_rescaled"),
        ("prerace:ensemble", "final_market"),
        ("market_blend", "final_market_rescaled"),
    ):
        gain = losses[ours] - losses[bench]
        lo, hi = cluster_bootstrap(gain, cluster)
        comparisons[f"{ours} vs {bench}"] = {"diff": float(gain.mean()), "low": lo, "high": hi}

    segments = {}
    diff = losses["prerace:ensemble"] - losses["morning_line_rescaled"]
    for name, fn in SEGMENTS.items():
        labels = fn(first)
        if labels is None:
            continue
        labels, rows = labels.to_numpy(), []
        for v in np.unique(labels):
            m = labels == v
            lo, hi = cluster_bootstrap(diff[m], cluster[m]) if m.sum() >= 30 else (None, None)
            rows.append({"value": str(v), "races": int(m.sum()), "diff": float(diff[m].mean()), "low": lo, "high": hi})
        segments[name] = sorted(rows, key=lambda r: -r["races"])

    # Averages match by construction (two of n runners place), so only the calibration by band is a test.
    straight = {}
    for col, places in (("p_place", 2), ("p_show", 3)):
        hit = d["finish_position"].le(places).to_numpy(float)
        table = calibration_table(d[col].to_numpy(), hit)
        straight[col] = {"calibration_error": calibration_error(table), "calibration": table}
    return {
        "models": out,
        "comparisons": comparisons,
        "segments": segments,
        "straight": straight,
        "races": g.count,
        "track_days": int(len(np.unique(cluster))),
        "from": str(d["race_date"].min()),
        "to": str(d["race_date"].max()),
    }
