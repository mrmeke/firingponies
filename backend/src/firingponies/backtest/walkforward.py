"""Chronological out-of-sample predictions. See docs/05-validation-protocol.md.

Models are refitted in blocks of race days. Every block is forecast by models that saw only results already
public before it began, while each runner's history stays up to date to the minute of its own race.

The final test period is locked. Development runs drop it before anything is computed, so no model, weight or
design choice can be tuned on it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from ..features.builder import LABELS, FeatureSet, build
from ..features.frame import thin_market
from ..market.odds import power
from ..ml.ensemble import LogPool
from ..ml.evaluate import calibration_error, calibration_table, cluster_bootstrap, score
from ..ml.groups import Groups
from ..ml.models import BayesLogit, Design, default_models
from ..ml.montecarlo import exact_place_show, expected_rank, fit_gammas

FEATURE_SETS = ("fundamental", "prerace")
MODEL_NAMES = tuple(m.name for m in default_models())
IDS = ("horse", "jockey", "trainer")
ENOUGH_PRICES = 0.5  # a price is a benchmark only if at least half of all races have one for every runner


@dataclass(frozen=True)
class Protocol:
    min_train_days: int = 5  # race days before the first forecast
    refit_every: int = 1  # race days per block
    min_stack_blocks: int = 3  # out-of-sample blocks before the ensemble is scored
    stack_races: int = 3000  # latest out-of-sample races used to weight the ensemble
    train_races: int = 15_000  # latest races used to fit a model; older racing says less and costs time
    final_from: date | None = None  # first day of the locked final test
    stage: str = "development"  # or "final"
    jobs: int = 4

    @classmethod
    def for_length(cls, race_days: int, **kw) -> Protocol:
        """Fixed by the amount of data alone, so it cannot be adjusted to suit a result."""
        # About a year to start, then a refit each quarter. Korea races three days a week, France every day.
        if race_days >= 1000:
            return cls(min_train_days=365, refit_every=90, **kw)
        if race_days >= 400:
            return cls(min_train_days=150, refit_every=40, **kw)
        if race_days >= 120:
            return cls(min_train_days=60, refit_every=20, **kw)
        return cls(**kw)


@dataclass
class WalkForward:
    predictions: pd.DataFrame  # every scored row, with one probability column per model
    metrics: dict
    features: FeatureSet
    protocol: Protocol
    weights: dict = field(default_factory=dict)
    gammas: tuple = (1.0, 1.0, 1.0)
    columns: list[str] = field(default_factory=list)
    importance: dict = field(default_factory=dict)


def usable(df: pd.DataFrame) -> pd.DataFrame:
    """Races with a known winner and at least two runners."""
    ok = df.groupby("race_id")["won"].transform("sum").ge(1) & df["field_size"].ge(2)
    return df[ok].reset_index(drop=True)


def _factors(model: BayesLogit, X: np.ndarray, cols: list[str], top: int = 5) -> list[list[dict]]:
    C = model.contributions(X)
    order = np.argsort(-np.abs(C), axis=1)[:, :top]
    return [
        [
            {"factor": LABELS[cols[j]], "feature": cols[j], "effect": round(float(C[i, j]), 4)}
            for j in order[i]
            if abs(C[i, j]) >= 0.01
        ]
        for i in range(len(X))
    ]


def _fit_one(which: int, d: Design, train: np.ndarray, test: np.ndarray, cols: list[str]) -> dict:
    """Fit one model on ``train`` rows and forecast ``test`` rows. The model never receives the test results."""
    m = default_models()[which].fit(d.take(train))
    ask = Design(d.X[test], d.race[test], ids={k: v[test] for k, v in d.ids.items()})
    out = {"p": m.predict(ask)}
    if isinstance(m, BayesLogit):
        out |= {"draws": m.predict_draws(ask), "factors": _factors(m, ask.X, cols)}
        out["importance"] = np.abs(m.coef)  # effect of one standard deviation
    elif hasattr(m, "importance"):
        out["importance"] = m.importance()
    return out


def training_rows(df: pd.DataFrame, before: pd.Timestamp) -> np.ndarray:
    """Rows whose result was public before ``before``, excluding late scratches and incomplete races."""
    known = (df["result_known_at"] < before) | df["late_scratch"]
    whole = known.groupby(df["race_id"]).transform("all")
    return np.flatnonzero((whole & ~df["late_scratch"]).to_numpy())


def _implied(odds: np.ndarray, g: Groups, fallback: np.ndarray) -> np.ndarray:
    out = fallback.copy()
    for a, n in zip(g.starts, g.sizes, strict=True):
        o = odds[a : a + n]
        if np.isfinite(o).all():
            out[a : a + n] = power(o)
    return out


def benchmarks(df: pd.DataFrame, record: pd.Series) -> pd.DataFrame:
    """Forecasts that need no model: equal chances, each horse's own past record, and prices where they exist.

    A race without a full set of prices falls back to equal chances, and a ``has_`` column says so. Prices from
    regional and local pools do not count as market prices either: see ``thin_market``.
    """
    open_market = ~thin_market(df).to_numpy()
    g = Groups(df["race_id"].to_numpy())
    equal = 1 / g.spread(g.sizes)
    out = {"equal": equal, "record": record.to_numpy(float)}
    for name, column in (("morning_line", "ml_odds"), ("early_price", "live_odds")):
        priced = df[column].notna().groupby(df["race_id"]).transform("all").to_numpy()
        if priced.mean() >= ENOUGH_PRICES:
            out[name], out[f"has_{name}"] = _implied(df[column].to_numpy(float), g, equal), priced & open_market
    pool = df["win_pool"].to_numpy(float)
    total = g.spread(g.sum(pool))
    has_pool = np.isfinite(total) & (total > 0)
    # Without pools, final odds give the same shares: takeout is equal for every runner in a race.
    q = 1 / df["final_price"].to_numpy(float)
    book = g.spread(g.sum(q))
    if (has_pool | np.isfinite(book)).mean() >= ENOUGH_PRICES:
        by_odds = np.where(np.isfinite(book), q / book, equal)
        out["final_market"] = np.where(has_pool, pool / np.where(has_pool, total, 1), by_odds)
        out["has_final_market"] = (has_pool | np.isfinite(book)) & open_market
    return pd.DataFrame(out, index=df.index)


def blocks(days: np.ndarray, p: Protocol) -> list[tuple[int, int]]:
    """Ranges of race days forecast together. The final test always starts its own block."""
    edge = len(days)
    if p.stage == "final":
        edge = int(np.searchsorted(days, p.final_from))
        if edge >= len(days):
            raise ValueError(f"no race days from {p.final_from}")
    starts = [*range(p.min_train_days, edge, p.refit_every), *range(edge, len(days), p.refit_every)]
    ends = [*starts[1:], len(days)]
    return list(zip(starts, ends, strict=True))


def run(df: pd.DataFrame, protocol: Protocol | None = None) -> WalkForward:
    df = usable(df)
    protocol = protocol or Protocol.for_length(df["race_date"].nunique())
    if protocol.final_from and protocol.stage != "final":
        df = df[df["race_date"] < protocol.final_from].reset_index(drop=True)
    fs = build(df)
    dates = df["race_date"].to_numpy()
    days = np.unique(dates)
    if len(days) <= protocol.min_train_days + protocol.min_stack_blocks * protocol.refit_every:
        raise ValueError(f"{len(days)} race days are too few for this protocol")
    code = np.searchsorted(days, dates)
    race, won = df["race_id"].to_numpy(), df["won"].to_numpy()
    finish = df["finish_position"].to_numpy(float)
    ids = {k: df[f"{k}_id"].fillna(-1).to_numpy().astype(np.int64) for k in IDS}

    cols = {k: fs.columns(k) for k in FEATURE_SETS}
    # Without a price known before the race, the two feature sets are the same and are fitted once.
    fitted = FEATURE_SETS if cols["prerace"] != cols["fundamental"] else ("fundamental",)
    designs = {}
    for kind in fitted:
        X = fs.X[cols[kind]]
        for ctx in (False, True):
            full = pd.concat([X, fs.context], axis=1) if ctx else X
            designs[kind, ctx] = Design(full.to_numpy(float), race, won, code, finish, ids), list(full.columns)

    tasks, folds = [], []
    for first, last in blocks(days, protocol):
        test = np.flatnonzero((code >= first) & (code < last))
        start = df["decision_time"].iloc[test].min()
        train = training_rows(df, start)
        train = train[np.isin(race[train], pd.unique(race[train])[-protocol.train_races :])]
        assert df["result_known_at"].iloc[train].max() < start
        folds.append({"rows": test, "start": start, "first": first})
        for kind in fitted:
            for i, m in enumerate(default_models()):
                d, names = designs[kind, m.uses_context]
                tasks.append((len(folds) - 1, kind, m.name, (i, d, train, test, names)))
    done = Parallel(n_jobs=protocol.jobs)(delayed(_fit_one)(*args) for *_, args in reversed(tasks))
    importance: dict = {}
    for (f, kind, name, args), r in zip(reversed(tasks), done, strict=True):
        for k in FEATURE_SETS if len(fitted) == 1 else (kind,):
            folds[f][f"{k}:{name}"] = r["p"]
            if "draws" in r:
                folds[f][f"{k}:draws"], folds[f][f"{k}:factors"] = r["draws"], r["factors"]
        if f == len(folds) - 1 and "importance" in r and kind == fitted[-1]:
            share = r["importance"] / max(r["importance"].sum(), 1e-12)
            top = np.argsort(-share)[:20]
            importance[name] = [{"feature": args[-1][j], "share": round(float(share[j]), 4)} for j in top]

    base = [f"{k}:{m}" for k in FEATURE_SETS for m in MODEL_NAMES]
    rows = np.concatenate([f["rows"] for f in folds])
    P = pd.DataFrame({c: np.concatenate([f[c] for f in folds]) for c in base}, index=rows)
    marks = benchmarks(df, fs.record)
    P = P.join(marks)
    priced = [c for c in marks if c != "equal" and not c.startswith("has_")]
    live = ~df["late_scratch"].to_numpy()
    known_at = df["result_known_at"]

    scored: list[pd.DataFrame] = []
    weights: dict = {}
    gammas = (1.0, 1.0, 1.0)
    for i, f in enumerate(folds):
        if i < protocol.min_stack_blocks:
            continue
        test, start = f["rows"], f["start"]
        past = rows[(code[rows] < f["first"]) & live[rows] & (known_at.iloc[rows] < start).to_numpy()]
        recent = pd.unique(race[past])[-protocol.stack_races :]
        past = past[np.isin(race[past], recent)]
        block = P.loc[test].copy()
        for kind in FEATURE_SETS:
            names = [f"{kind}:{m}" for m in MODEL_NAMES]
            pool = LogPool().fit(P.loc[past, names].to_numpy(), race[past], won[past], len(names))
            block[f"{kind}:ensemble"] = pool.predict(P.loc[test, names].to_numpy(), race[test])
            weights[kind] = dict(zip(MODEL_NAMES, pool.w.round(4).tolist(), strict=True))
            if kind == "prerace":
                lo, hi = pool.predict_interval(
                    P.loc[test, names].to_numpy(), race[test], MODEL_NAMES.index("bayes"), f[f"{kind}:draws"]
                )
                block["p_low"], block["p_high"] = lo, hi
                block["factors"] = f[f"{kind}:factors"]
                # Discounts for second and third come from earlier out-of-sample ensemble predictions.
                stacked = pool.predict(P.loc[past, names].to_numpy(), race[past])
                gammas = fit_gammas(stacked, race[past], finish[past])
        _straight(block, race[test], gammas)
        # Rescaled benchmarks. Beating a badly scaled forecast may only mean the scale was wrong.
        for name in priced:
            real = past[P.loc[past, f"has_{name}"].to_numpy(bool)] if f"has_{name}" in P else past
            fit = LogPool(prior_strength=20, prior=(1.0,))
            fit.fit(P.loc[real, [name]].to_numpy(), race[real], won[real], 1) if len(real) else fit.fit(
                None, None, None, 1
            )
            block[f"{name}_rescaled"] = fit.predict(P.loc[test, [name]].to_numpy(), race[test])
            weights[f"{name}_rescaled"] = {"exponent": round(float(fit.w[0]), 4)}
        if "final_market" in marks:
            # Diagnostic: does the model add anything to the final market? Prior says no.
            two = ["prerace:ensemble", "final_market"]
            mix = LogPool(prior_strength=20, prior=(0.0, 1.0))
            hist = pd.concat(scored) if scored else block.iloc[:0]
            hist = hist[hist.index.isin(past) & hist["has_final_market"]]
            if len(hist):
                mix.fit(hist[two].to_numpy(), race[hist.index], won[hist.index], 2)
            else:
                mix.fit(None, None, None, 2)
            block["market_blend"] = mix.predict(block[two].to_numpy(), race[test])
            weights["market_blend"] = {
                "model": round(float(mix.w[0]), 4),
                "final_market": round(float(mix.w[1]), 4),
                "model_se": round(float(np.sqrt(mix.cov[0, 0])), 4),
            }
        scored.append(block)

    pred = pd.concat(scored)
    if protocol.stage == "final":
        pred = pred[df["race_date"].loc[pred.index] >= protocol.final_from]
    ours = [f"{k}:{m}" for k in FEATURE_SETS for m in (*MODEL_NAMES, "ensemble")]
    columns = ["equal", *[x for c in priced for x in (c, f"{c}_rescaled")], *ours]
    columns += ["market_blend"] if "final_market" in marks else []
    keep = [c for c in df.columns if c not in pred.columns]
    pred = pred.join(df[keep])
    return WalkForward(pred, evaluate(pred, columns), fs, protocol, weights, gammas, columns, importance)


def _straight(block: pd.DataFrame, race: np.ndarray, gammas: tuple) -> None:
    g = Groups(race)
    p = block["prerace:ensemble"].to_numpy()
    pairs = [exact_place_show(p[a : a + k], gammas) for a, k in zip(g.starts, g.sizes, strict=True)]
    block["p_place"] = np.concatenate([x[0] for x in pairs])
    block["p_show"] = np.concatenate([x[1] for x in pairs])
    block["expected_rank"] = np.concatenate(
        [expected_rank(p[a : a + k]) for a, k in zip(g.starts, g.sizes, strict=True)]
    )


def _class_bands(level: pd.Series) -> pd.Series | None:
    if level.notna().sum() == 0:
        return None
    if level.nunique() <= 6:
        return level.map(lambda v: "not stated" if pd.isna(v) else f"level {v:g}")
    cut = pd.cut(level, 4)
    names = [f"level {max(i.left, level.min()):.1f} to {i.right:.1f}" for i in cut.cat.categories]
    return cut.cat.rename_categories(names).astype(object).where(level.notna(), "not stated").astype(str)


SEGMENTS = {
    "surface": lambda d: d["surface"].fillna("unknown"),
    "distance": lambda d: pd.cut(
        d["distance_yards"], [0, 1000, 1540, 1980, 9999], labels=["under 4.5f", "4.5f to 7f", "7f to 9f", "over 9f"]
    ).astype(str),
    "field size": lambda d: pd.cut(
        d["field_size"], [0, 6, 8, 10, 99], labels=["up to 6", "7 to 8", "9 to 10", "11 or more"]
    ).astype(str),
    "class": lambda d: _class_bands(d["class_level"]),
    "track": lambda d: d["track_name"].fillna(d["track_id"].astype(str)),
}


def evaluate(pred: pd.DataFrame, columns: list[str]) -> dict:
    d = pred[~pred["late_scratch"]]
    race, won = d["race_id"].to_numpy(), d["won"].to_numpy()
    g = Groups(race)
    first = d.iloc[g.starts]
    cluster = (first["track_id"].astype(str) + "|" + first["race_date"].astype(str)).to_numpy()
    # The strongest forecast that was available before the race without any model.
    order = ("early_price_rescaled", "morning_line_rescaled", "record_rescaled")
    baseline = next(c for c in order if c in columns)
    losses, out = {}, {}
    for c in columns:
        out[c], losses[c] = score(g.normalise(d[c].to_numpy(float)), race, won, cluster)

    def with_price(*names: str) -> np.ndarray:
        """Races where every price named really existed. Judging a price where it is missing flatters the model."""
        ok = np.ones(g.count, bool)
        for c in names:
            flag = f"has_{c.removesuffix('_rescaled')}"
            if flag in first:
                ok &= first[flag].to_numpy(bool)
        return ok

    def compare(a: str, b: str) -> dict:
        ok = with_price(a, b)
        gain = (losses[a] - losses[b])[ok]
        lo, hi = cluster_bootstrap(gain, cluster[ok])
        return {"diff": float(gain.mean()), "low": lo, "high": hi, "races": int(ok.sum())}

    common = with_price(*columns)
    for c in columns:
        out[c]["log_loss_priced"] = float(losses[c][common].mean())
        if c != baseline:
            out[c]["vs_baseline"] = compare(c, baseline)

    ours = "prerace:ensemble"
    pairs = [(ours, baseline), (ours, "prerace:logistic")]
    pairs += [(ours, c) for c in ("early_price", "morning_line", "final_market") if c in columns]
    pairs += [("market_blend", "final_market_rescaled")] if "market_blend" in columns else []
    # Does each more complex model earn its place against plain logistic regression?
    simple = {m: compare(f"prerace:{m}", "prerace:logistic") for m in MODEL_NAMES if m != "logistic"}

    segments = {}
    ok = with_price(baseline)
    diff, seen, days = (losses[ours] - losses[baseline])[ok], first[ok], cluster[ok]
    for name, fn in SEGMENTS.items():
        labels = fn(seen)
        if labels is None:
            continue
        labels, rows = labels.to_numpy(), []
        for v in np.unique(labels):
            m = labels == v
            lo, hi = cluster_bootstrap(diff[m], days[m]) if m.sum() >= 30 else (None, None)
            rows.append({"value": str(v), "races": int(m.sum()), "diff": float(diff[m].mean()), "low": lo, "high": hi})
        segments[name] = sorted(rows, key=lambda r: -r["races"])

    # Averages match by construction (two of n runners place), so only the calibration by band is a test.
    straight = {}
    for col, places in (("p_place", 2), ("p_show", 3)):
        hit = d["finish_position"].le(places).to_numpy(float)
        table = calibration_table(d[col].to_numpy(), hit)
        straight[col] = {"calibration_error": calibration_error(table), "calibration": table}
    placed = d[d["finish_position"].notna()]
    order = placed.groupby("race_id")[["expected_rank", "finish_position"]].rank()
    rho = order["expected_rank"].groupby(placed["race_id"]).corr(order["finish_position"])
    return {
        "models": out,
        "baseline": baseline,
        "comparisons": {f"{a} vs {b}": compare(a, b) for a, b in pairs},
        "vs_logistic": simple,
        "segments": segments,
        "straight": straight,
        "rank_correlation": float(rho.mean()),
        "races": g.count,
        "races_priced": int(common.sum()),
        "track_days": int(len(np.unique(cluster))),
        "from": str(d["race_date"].min()),
        "to": str(d["race_date"].max()),
    }
