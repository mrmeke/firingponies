"""Forecast races that have not been run yet, using a model that has already been validated.

The models are refitted on every result public now. The ensemble weights and place discounts come from the latest
walk-forward run of the same kind of racing, so nothing is forecast that was never tested. Each forecast is stored
with the time it was made and is never changed afterwards.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..backtest import pipeline, walkforward
from ..clock import now
from ..features.builder import build
from ..features.frame import fingerprint, load_frame
from ..orm import ModelRun
from .ensemble import LogPool
from .models import Design, default_models

PREFIX = "forecast/"
POST_RACE = ("finish_position", "finish_time_s", "final_price", "win_pool", "place_pool", "show_pool",
             "official_win_return", "win_paid", "win_turnover")  # fmt: skip


class NotValidated(ValueError):
    pass


def validated(s: Session, provider: str | None = None) -> list[tuple]:
    """(provider, breed, discipline, countries) for everything with a walk-forward run."""
    found = {}
    for c in s.scalars(select(ModelRun.config).where(ModelRun.name.like("ensemble/%")).order_by(ModelRun.id)):
        if provider in (None, c.get("provider")):
            countries = ast.literal_eval(c["countries"]) if c.get("countries") else None
            kind = None if c.get("discipline") in (None, "None") else c["discipline"]
            found[c["provider"], c["breed"], kind, tuple(countries or ())] = True
    return [(p, b, d, list(k) or None) for p, b, d, k in found]


def _base(s: Session, provider, breed, discipline, countries) -> ModelRun:
    c = ModelRun.config
    q = select(ModelRun).where(
        ModelRun.name.like("ensemble/%"), c["provider"].astext == provider, c["breed"].astext == breed,
        c["discipline"].astext == str(discipline), c["countries"].astext == str(countries),
    )  # fmt: skip
    run = s.scalar(q.order_by(ModelRun.id.desc()).limit(1))
    if run is None:
        raise NotValidated(f"no walk-forward run for {provider} {breed}: run 'fp validate' first")
    return run


def forecast(
    s: Session,
    provider: str,
    breed: str,
    discipline: str | None = None,
    countries: list[str] | None = None,
    days: int = 7,
    at: datetime | None = None,
    jobs: int = 4,
) -> ModelRun | None:
    """Store forecasts for races from now to ``days`` ahead. Returns None when none has a known, complete field."""
    at = at or now()
    discipline = discipline or pipeline.USUAL.get(breed)
    base = _base(s, provider, breed, discipline, countries)
    until = at + timedelta(days=days)
    if not _coming(s, provider, breed, at, until):
        return None
    df = load_frame(s, provider, breed, discipline, countries, at=at)
    df = df[df["post_time"] <= until]
    to_run = df["post_time"] > at
    if not to_run.any():
        return None
    # In replay the results of these races are in the database. They must not reach the models.
    ahead = df[to_run & df["field_size"].ge(2)].copy()
    ahead[list(POST_RACE)] = np.nan
    ahead[["won", "has_result", "late_scratch"]] = 0.0, False, False
    ahead["result_known_at"] = pd.Series(pd.NaT, ahead.index, df["result_known_at"].dtype)
    df = pd.concat([walkforward.usable(df[~to_run]), ahead], ignore_index=True)
    rows = np.flatnonzero((df["post_time"] > at).to_numpy())
    fs = build(df)
    race, won = df["race_id"].to_numpy(), df["won"].to_numpy()
    code = np.searchsorted(np.unique(df["race_date"]), df["race_date"])
    ids = {k: df[f"{k}_id"].fillna(-1).to_numpy().astype(np.int64) for k in walkforward.IDS}
    train = walkforward.training_rows(df, pd.Timestamp(at))
    train = train[~np.isin(train, rows)]
    train = train[np.isin(race[train], pd.unique(race[train])[-walkforward.Protocol.train_races :])]

    # A race without a full set of prices is forecast by the models that never look at one.
    price = df["live_odds"].fillna(df["ml_odds"]).notna().groupby(df["race_id"]).transform("all").to_numpy()
    parts = []
    for kind, asked in (("prerace", rows[price[rows]]), ("fundamental", rows[~price[rows]])):
        if len(asked):
            parts.append(_one_kind(df, fs, kind, asked, train, (race, won, code, ids), base, jobs))
    out = pd.concat(parts)

    run = ModelRun(
        name=PREFIX + base.name.split("/", 1)[1],
        train_from=df["post_time"].iloc[train].min(),
        train_until=at,
        dataset_fingerprint=fingerprint(df),
        config={"stage": "forecast", "base_run": base.id, "provider": provider, "breed": breed,
                "gammas": base.config["gammas"], "races": int(out["race_id"].nunique()), "made_at": at.isoformat()},
        metrics={},
    )  # fmt: skip
    s.add(run)
    s.flush()
    pipeline._save_predictions(s, run.id, out)
    return run


def _coming(s: Session, provider: str, breed: str, at: datetime, until: datetime) -> int:
    return s.scalar(
        text(
            "SELECT count(*) FROM races WHERE provider = :p AND breed = :b AND post_time > :a AND post_time <= :u"
            " AND known_at <= :a AND coverage = 'complete' AND status <> 'cancelled'"
        ),
        {"p": provider, "b": breed, "a": at, "u": until},
    )


def _one_kind(df, fs, kind: str, rows, train, common: tuple, base: ModelRun, jobs: int) -> pd.DataFrame:
    race, won, code, ids = common
    cols = fs.columns(kind)
    X = fs.X[cols]
    designs = {}
    for ctx in (False, True):
        full = pd.concat([X, fs.context], axis=1) if ctx else X
        designs[ctx] = (
            Design(full.to_numpy(float), race, won, code, df["finish_position"].to_numpy(float), ids),
            list(full.columns),
        )
    models = default_models()
    done = Parallel(n_jobs=jobs)(
        delayed(walkforward._fit_one)(i, designs[m.uses_context][0], train, rows, designs[m.uses_context][1])
        for i, m in enumerate(models)
    )
    names = [f"prerace:{m}" for m in walkforward.MODEL_NAMES]
    block = df.iloc[rows].copy()
    for name, r in zip(names, done, strict=True):
        block[name] = r["p"]
        if "draws" in r:
            draws, block["factors"] = r["draws"], r["factors"]
    pool, weights = LogPool(), base.config["weights"][kind]
    pool.w = np.array([weights[m] for m in walkforward.MODEL_NAMES])
    pool.cov = np.zeros((len(names), len(names)))
    P = block[names].to_numpy()
    block["prerace:ensemble"] = pool.predict(P, race[rows])
    block["p_low"], block["p_high"] = pool.predict_interval(
        P, race[rows], walkforward.MODEL_NAMES.index("bayes"), draws
    )
    walkforward._straight(block, race[rows], tuple(base.config["gammas"]))
    return block
