"""Run the validation protocol on stored data and save everything it produced."""

from __future__ import annotations

from dataclasses import asdict

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from ..features.frame import fingerprint, load_frame
from ..market.pools import PoolRules
from ..orm import Backtest, BacktestBet, ModelRun, PoolType, Prediction
from . import simulator, walkforward

MIN_RACES = 30


def _clean(x):
    """Make a structure safe for JSON: no numpy types and no NaN."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_clean(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


def validate(
    s: Session, breed: str, provider: str | None = None, takeout: float = 0.17, protocol=walkforward.Protocol()
) -> tuple[ModelRun, Backtest]:
    everything = load_frame(s, provider)
    df = everything[everything["breed"] == breed].reset_index(drop=True)
    if df["race_id"].nunique() < MIN_RACES:
        raise ValueError(f"only {df['race_id'].nunique()} {breed} races are stored")
    w = walkforward.run(df, protocol)
    cfg = simulator.SimConfig(rules=PoolRules(takeout=takeout))
    sim = simulator.run_all(w.predictions, df, cfg)
    mark = fingerprint(df)
    config = {
        "breed": breed,
        "provider": provider,
        "protocol": asdict(protocol),
        "features": {k: w.features.columns(k) for k in walkforward.FEATURE_SETS},
        "dropped_features": w.features.dropped,
        "coverage": w.features.coverage,
        "weights": w.weights,
        "gammas": w.gammas,
    }
    run = ModelRun(
        name=f"ensemble/{breed}",
        train_from=df["post_time"].min(),
        train_until=w.predictions["decision_time"].max(),
        dataset_fingerprint=mark,
        config=_clean(config),
        metrics=_clean(w.metrics),
    )
    s.add(run)
    s.flush()
    _save_predictions(s, run.id, w.predictions)

    bt = Backtest(
        name=f"{breed} walk-forward, {w.metrics['from']} to {w.metrics['to']}",
        dataset_fingerprint=mark,
        config=_clean({**config, "model_run_id": run.id, "takeout": takeout, "eligible_races": sim["eligible_races"]}),
        model_metrics=_clean(w.metrics),
        strategies=_clean(sim["strategies"]),
        warnings=_warnings(df, w, sim),
    )
    s.add(bt)
    s.flush()
    _save_bets(s, bt.id, sim["ledgers"])
    return run, bt


def _warnings(df: pd.DataFrame, w: walkforward.WalkForward, sim: dict) -> list[str]:
    out = []
    days = df["race_date"].nunique()
    if days < 365:
        out.append(f"Only {days} race days of data. Too short to judge profitability or seasonal effects.")
    if df["official_win_return"].isna().all():
        out.append("No official payouts in the data. Returns are derived from final pools and an assumed takeout rate.")
    if df["live_odds"].isna().all():
        out.append("No live odds in the data. Bets are chosen on the morning line, which nobody pays out at.")
    if df["jockey_id"].isna().all():
        out.append("No jockeys, trainers or race times. The fundamental model is missing its most useful inputs.")
    if not df["scratched_at"].notna().any():
        out.append("No scratches recorded. The field shown is the final field, which slightly flatters every model.")
    if df["post_time"].min() > pd.Timestamp("1900-01-01", tz="UTC") and df["horse_id"].nunique() == len(df):
        out.append("No horse appears twice, so there is no form to learn from.")
    for name, r in sim["strategies"].items():
        if r.get("bets") and r["achievable"] and r["roi_low"] <= 0 <= r["roi_high"]:
            out.append(f"{name}: the return interval includes zero, so this is no evidence of an edge.")
    return out


def _save_predictions(s: Session, run_id: int, d: pd.DataFrame) -> None:
    parts = [f"prerace:{m}" for m in walkforward.MODEL_NAMES]
    extra = ["fundamental:ensemble", "morning_line"]
    rows = [
        {
            "model_run_id": run_id,
            "entry_id": int(r["entry_id"]),
            "as_of": r["decision_time"].to_pydatetime(),
            "p_win": float(r["prerace:ensemble"]),
            "p_win_low": float(r["p_low"]),
            "p_win_high": float(r["p_high"]),
            "p_place": float(r["p_place"]),
            "p_show": float(r["p_show"]),
            "components": {c: round(float(r[c]), 5) for c in [*parts, *extra]},
            "factors": r["factors"],
        }
        for r in d.to_dict("records")
    ]
    s.execute(Prediction.__table__.insert(), rows)


def _save_bets(s: Session, backtest_id: int, ledgers: dict[str, pd.DataFrame]) -> None:
    def num(x):
        return None if pd.isna(x) else float(x)

    rows = [
        {
            "backtest_id": backtest_id,
            "strategy": name,
            "entry_id": int(b.entry_id),
            "placed_at": b.placed_at.to_pydatetime(),
            "pool_type": PoolType.WIN,
            "stake": float(b.stake),
            "p_model": num(b.p_model),
            "decision_odds": num(b.decision_odds),
            "settled_odds": num(b.returned / b.stake) if b.returned else num(b.final_odds),
            "returned": float(b.returned),
            "payout_source": b.payout_source,
        }
        for name, bets in ledgers.items()
        # Betting every runner is a benchmark with thousands of identical rows; its summary is enough.
        if name != "bench_every_runner"
        for b in bets.itertuples()
    ]
    if rows:
        s.execute(BacktestBet.__table__.insert(), rows)
