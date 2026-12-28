"""Run the validation protocol on stored data and save everything it produced."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..features.frame import fingerprint, load_frame, thin_market
from ..market.pools import PoolRules
from ..orm import Backtest, BacktestBet, Entry, ModelRun, PoolType, Prediction, Race
from . import simulator, walkforward

MIN_RACES = 30

# First day of each source's locked final test. Fixed on 28 December 2026, before any model was run on the source.
FINAL_FROM = {
    "kra": date(2026, 7, 1),
    "pmu_history": date(2025, 10, 1),
    "world_results": date(2026, 4, 1),
}
# The kind of racing a breed is assumed to mean unless another is asked for.
USUAL = {"thoroughbred": "thoroughbred", "trotter": "harness"}
# Share of the win pool kept back. Used only where a race has no official payout.
TAKEOUT = {"kra": 0.20}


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
    s: Session,
    breed: str,
    provider: str | None = None,
    takeout: float | None = None,
    protocol: walkforward.Protocol | None = None,
    final: bool = False,
    discipline: str | None = None,
    countries: list[str] | None = None,
) -> tuple[ModelRun, Backtest]:
    """``final=True`` scores the locked test period. Every use is counted and shown in the report."""
    cut = FINAL_FROM.get(provider)
    if final and cut is None:
        raise ValueError(f"{provider or 'this selection'} has no locked final test: too little data to spare one")
    takeout = TAKEOUT.get(provider, 0.17) if takeout is None else takeout
    discipline = discipline or USUAL.get(breed)
    df = load_frame(s, provider, breed, discipline, countries)
    if df["race_id"].nunique() < MIN_RACES:
        raise ValueError(f"only {df['race_id'].nunique()} {breed} races are stored")
    if protocol is None:
        seen = df["race_date"] if final or cut is None else df.loc[df["race_date"] < cut, "race_date"]
        protocol = walkforward.Protocol.for_length(
            seen.nunique(), final_from=cut, stage="final" if final else "development"
        )
    w = walkforward.run(df, protocol)
    look = 1 + s.scalar(
        select(func.count(Backtest.id)).where(
            Backtest.config["stage"].astext == "final",
            Backtest.config["breed"].astext == breed,
            Backtest.config["provider"].astext == provider,
            Backtest.config["discipline"].astext == str(discipline),
            Backtest.config["countries"].astext == str(countries),
        )
    )
    cfg = simulator.SimConfig(rules=PoolRules(takeout=takeout))
    sim = simulator.run_all(w.predictions, df, cfg)
    mark = fingerprint(df)
    where = "/".join(countries) if countries else {"kra": "KOR", "pmu_history": "FRA"}.get(provider, provider or "all")
    label = f"{where} {'jumps' if discipline == 'jumps' else breed}"
    config = {
        "breed": breed,
        "discipline": str(discipline),
        "countries": str(countries),
        "provider": provider,
        "protocol": {**asdict(protocol), "final_from": str(cut) if cut else None},
        "stage": protocol.stage,
        "final_look": look if final else None,
        "early_prices": bool({"morning_line", "early_price"} & set(w.columns)),
        "importance": w.importance,
        "baseline": w.metrics["baseline"],
        "features": {k: w.features.columns(k) for k in walkforward.FEATURE_SETS},
        "dropped_features": w.features.dropped,
        "coverage": w.features.coverage,
        "weights": w.weights,
        "gammas": w.gammas,
    }
    run = ModelRun(
        name=f"ensemble/{label}",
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
        name=f"{label}, {'final test' if final else 'walk-forward'}, {w.metrics['from']} to {w.metrics['to']}",
        dataset_fingerprint=mark,
        config=_clean({**config, "model_run_id": run.id, "takeout": takeout, "eligible_races": sim["eligible_races"]}),
        model_metrics=_clean(w.metrics),
        strategies=_clean(sim["strategies"]),
        warnings=_warnings(df, w, sim, look if final else 0, _withdrawn(s, provider, breed)),
    )
    s.add(bt)
    s.flush()
    _save_bets(s, bt.id, sim["ledgers"])
    return run, bt


START_PRICE = (
    "Bets are settled at the published starting price. In Britain and Ireland bookmakers set it, and they may limit or "
    "refuse bets."
)
NO_POOLS = (
    "The source gives no pool sizes, so races with very small pools cannot be screened out and the effect of a bet on "
    "its own price is not counted."
)
NO_EARLY_ODDS = (
    "No odds from before the races, only final prices. Value betting cannot be tested, and no strategy that depends on "
    "a price is shown as achievable."
)
NO_SCRATCHES = "No scratches recorded. The field shown is the final field, which slightly flatters every model."
SCRATCH_TIMES = (
    "Withdrawals are recorded without their real time and count as known an hour before the race. Any later one is "
    "treated as known too early, which slightly flatters every model."
)


def _withdrawn(s: Session, provider: str | None, breed: str) -> int:
    q = select(func.count(Entry.id)).join(Entry.race).where(Entry.scratched_at.is_not(None), Race.breed == breed)
    return s.scalar(q.where(Race.provider == provider) if provider else q)


def _warnings(df: pd.DataFrame, w: walkforward.WalkForward, sim: dict, look: int, withdrawn: int) -> list[str]:
    out = []
    if look > 1:
        out.append(f"This is look number {look} at the final test period. Only the first is a clean test.")
    days = df["race_date"].nunique()
    if days < 365:
        out.append(f"Only {days} race days of data. Too short to judge profitability or seasonal effects.")
    if df["official_win_return"].isna().all() and df["win_pool"].notna().any():
        out.append("No official payouts in the data. Returns are derived from final pools and an assumed takeout rate.")
    elif df["official_win_return"].isna().all():
        out.append(START_PRICE)
    if START_PRICE not in out and df[["win_pool", "win_paid", "win_turnover"]].isna().all(axis=None):
        out.append(NO_POOLS)
    if (few := int(df.loc[thin_market(df), "race_id"].nunique())) > 0:
        out.append(
            f"{few:,} races were open to regional or local betting only. The models learn from them, but comparisons "
            "with a price leave them out, and so does betting: their win pools are too small to bet into."
        )
    if df["live_odds"].isna().all() and "morning_line" in w.columns:
        out.append("No live odds in the data. Bets are chosen on the morning line, which nobody pays out at.")
    elif df["live_odds"].isna().all():
        out.append(NO_EARLY_ODDS)
    if df["jockey_id"].isna().all():
        out.append("No jockeys, trainers or race times. The fundamental model is missing its most useful inputs.")
    if not withdrawn:
        out.append(NO_SCRATCHES)
    elif not df["scratched_at"].notna().any():
        out.append(SCRATCH_TIMES)
    if df["post_time"].min() > pd.Timestamp("1900-01-01", tz="UTC") and df["horse_id"].nunique() == len(df):
        out.append("No horse appears twice, so there is no form to learn from.")
    for name, r in sim["strategies"].items():
        if r.get("bets") and r["achievable"] and r["roi_low"] <= 0 <= r["roi_high"]:
            out.append(f"{name}: the return interval includes zero, so this is no evidence of an edge.")
    return out


def _save_predictions(s: Session, run_id: int, d: pd.DataFrame) -> None:
    parts = [f"prerace:{m}" for m in walkforward.MODEL_NAMES]
    extra = [c for c in ("fundamental:ensemble", "morning_line", "early_price", "record_rescaled") if c in d]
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
