"""Paper-betting simulator.

A strategy sees only the price available at decision time. The bet is settled later at the official
payout if there is one, or else from the final pool. Where the size of the pool is known, the bet itself
is added to it first, because a real bet would have lowered its own return.
Stakes leave the bankroll when the bet is placed and winnings return when the result is known, so
overlapping races compete for the same money. Flat-stake strategies are measured over every selection
even if a real bankroll would have run out, because stopping early would bias the return; the date the
money would have gone is reported instead. Kelly stakes are always limited by the bankroll.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from ..market.pools import PoolRules, shared_return
from ..ml.evaluate import ratio_bootstrap


@dataclass(frozen=True)
class Strategy:
    name: str
    description: str
    select: Callable[[pd.DataFrame], pd.Series]  # rows to bet, given the eligible frame
    price: str = "decision_odds"
    stake: float = 10.0
    kelly_fraction: float | None = None
    max_fraction: float = 0.02
    achievable: bool = True


@dataclass(frozen=True)
class SimConfig:
    bankroll: float = 5_000.0
    rules: PoolRules = field(default_factory=PoolRules)
    min_prior_track_pool: float = 5_000.0
    model: str = "prerace:ensemble"
    stop_when_broke: bool = False  # apply the bankroll limit to flat stakes too


def _best_in_race(d: pd.DataFrame, col: str, highest: bool) -> pd.Series:
    v = d[col] if highest else -d[col]
    return v.eq(v.groupby(d["race_id"]).transform("max")) & ~v.isna()


def _one_per_race(d: pd.DataFrame, mask: pd.Series) -> pd.Series:
    """Break ties by post position, which is known in advance."""
    hit = d[mask]
    return pd.Series(d.index.isin(hit.groupby("race_id").head(1).index), index=d.index)


EDGE = 1.20

STRATEGIES = [
    Strategy(
        "edge_flat",
        "Ensemble chance x price before the race is above 1.20",
        lambda d: d["p"] * d["decision_odds"] > EDGE,
    ),
    Strategy(
        "edge_kelly",
        "Same selections, quarter-Kelly stakes, at most 2% of bankroll",
        lambda d: d["p"] * d["decision_odds"] > EDGE,
        kelly_fraction=0.25,
    ),
    Strategy("top_pick", "Ensemble's top choice", lambda d: _one_per_race(d, _best_in_race(d, "p", True))),
    Strategy(
        "bench_ml_favourite",
        "Benchmark: favourite at the price before the race",
        lambda d: _one_per_race(d, _best_in_race(d, "decision_odds", False)),
    ),
    Strategy(
        "bench_final_favourite",
        "Not achievable: the favourite at FINAL odds",
        lambda d: _one_per_race(d, _best_in_race(d, "final_odds", False)),
        price="final_odds",
        achievable=False,
    ),
    Strategy("bench_every_runner", "Benchmark: every runner", lambda d: pd.Series(True, index=d.index)),
    Strategy(
        "lookahead_edge",
        "Not achievable: ensemble chance x FINAL odds is above 1.20",
        lambda d: d["p"] * d["final_odds"] > EDGE,
        price="final_odds",
        achievable=False,
    ),
]


def attach_prices(pred: pd.DataFrame, history: pd.DataFrame, cfg: SimConfig) -> pd.DataFrame:
    """Add decision price, final price (for reporting and settlement) and track eligibility."""
    d = pred.copy()
    d["p"] = d[cfg.model]
    d["decision_odds"] = d["live_odds"].fillna(d["ml_odds"])
    # Race-level settlement facts, computed over runners that actually ran.
    pool = d["win_pool"].where(~d["late_scratch"], 0.0)
    hit = d["finish_position"].eq(1) & ~d["late_scratch"]
    by = d["race_id"]
    d["race_pool"] = pool.groupby(by).transform(lambda x: x.sum(skipna=False))
    d["is_winner"] = hit
    d["winners"] = hit.groupby(by).transform("sum")
    d["winner_pool"] = pool.where(hit, 0.0).groupby(by).transform("sum")
    unit = cfg.rules.breakage_unit
    odds = d["race_pool"] * (1 - cfg.rules.takeout) / pool.where(pool > 0)
    if unit > 0:
        odds = np.floor(odds / unit + 1e-9) * unit
    d["final_odds"] = odds.clip(lower=cfg.rules.minimum_return).fillna(d["final_price"])

    d["race_total"] = d["race_pool"].fillna(_turnover(d, cfg.rules.takeout))
    # Usual pool size at the track for races of the same reach, measured on earlier days only.
    where = ["track_id", "reach"]
    past_races = history.assign(reach=history["pool_reach"].fillna(""))
    by_race = past_races.groupby([*where, "race_date", "race_id"])
    totals = by_race["win_pool"].sum(min_count=1).to_frame()
    first = by_race[["win_paid", "win_turnover"]].first()
    totals["win_pool"] = totals["win_pool"].fillna(_turnover(first, cfg.rules.takeout))
    totals = totals.reset_index().dropna()
    by_track = {t: g for t, g in totals.groupby(where)}

    def usual(track, reach, day) -> float:
        g = by_track.get((track, reach))
        past = g.loc[g["race_date"] < day, "win_pool"] if g is not None else pd.Series(dtype=float)
        return float(past.median()) if len(past) >= 5 else np.nan

    d["reach"] = d["pool_reach"].fillna("")
    keys = d[[*where, "race_date"]].drop_duplicates()
    keys["prior_pool"] = [usual(*k) for k in keys.itertuples(index=False)]
    d = d.merge(keys, on=[*where, "race_date"], how="left").set_index(d.index)
    # Where pool sizes are never published there is nothing to filter on. The report warns about it.
    d["eligible"] = d["prior_pool"].ge(cfg.min_prior_track_pool) if len(totals) else True
    return d


def _turnover(d: pd.DataFrame, takeout: float) -> pd.Series:
    """Money bet on the race to win: as published, or worked back from what winning tickets were paid."""
    return d["win_turnover"].fillna(d["win_paid"] / (1 - takeout))


def simulate(d: pd.DataFrame, strategy: Strategy, cfg: SimConfig) -> pd.DataFrame:
    """Return one row per bet, in the order placed."""
    e = d[d["eligible"]]
    picked = strategy.select(e).fillna(False).astype(bool)
    picks = e[picked].sort_values(["decision_time", "race_id", "post_position"], kind="stable")
    bankroll, pending, bets = cfg.bankroll, [], []
    for seq, row in enumerate(picks.itertuples()):
        while pending and pending[0][0] <= row.decision_time:
            bankroll += heapq.heappop(pending)[2]
        price = getattr(row, strategy.price)
        if strategy.kelly_fraction is None:
            stake = strategy.stake
        else:
            full = (row.p * price - 1) / (price - 1) if price > 1 else 0.0
            stake = bankroll * min(strategy.max_fraction, max(0.0, full) * strategy.kelly_fraction)
        stake = float(np.floor(stake))  # whole dollars
        limited = cfg.stop_when_broke or strategy.kelly_fraction is not None
        if stake < 1 or (limited and stake > bankroll):
            continue
        unit, source = _settle(row, stake, cfg.rules)
        if unit is None:
            continue
        returned = stake * unit
        bankroll -= stake
        known = row.result_known_at if pd.notna(row.result_known_at) else row.post_time
        heapq.heappush(pending, (known, seq, returned))
        bets.append(
            {
                "entry_id": row.entry_id, "race_id": row.race_id, "track_id": row.track_id,
                "track_name": row.track_name, "race_date": row.race_date,
                "placed_at": row.decision_time, "settled_at": known, "surface": row.surface,
                "distance_yards": row.distance_yards, "field_size": row.field_size, "class_level": row.class_level,
                "p_model": row.p, "decision_odds": row.decision_odds, "final_odds": row.final_odds,
                "stake": stake, "returned": returned, "payout_source": source,
                "official": row.official_win_return if row.is_winner else None,
            }
        )  # fmt: skip
    return pd.DataFrame(bets)


def _settle(row, stake: float, rules: PoolRules) -> tuple[float | None, str]:
    """Return per 1 staked, and where the figure came from. None if a winner cannot be priced."""
    if row.late_scratch:
        return 1.0, "refund"
    if not row.is_winner:
        return 0.0, "derived"
    if pd.notna(row.official_win_return):
        unit = float(row.official_win_return)
        if np.isfinite(row.race_total) and row.race_total > 0 and unit > 1:
            paid = row.race_total * (1 - rules.takeout) / row.winners
            ours = (paid + stake * (1 - rules.takeout) / row.winners) / (paid / unit + stake)
            unit = min(unit, max(rules.round_down(ours + rules.breakage_unit / 2), 1.0))
        return unit, "official"
    if not np.isfinite(row.race_pool) or row.race_pool <= 0:
        return (float(row.final_price), "derived") if np.isfinite(row.final_price) else (None, "unpriced")
    return shared_return(row.race_pool, row.winner_pool, row.winners, row.win_pool, rules, stake), "derived"


def equity_curve(bets: pd.DataFrame, bankroll: float) -> pd.DataFrame:
    """Realised balance after each race day."""
    pnl = (bets["returned"] - bets["stake"]).groupby(bets["race_date"]).sum().sort_index()
    return pd.DataFrame({"date": pnl.index.astype(str), "balance": (bankroll + pnl.cumsum()).to_numpy()})


def summarise_bets(bets: pd.DataFrame, bankroll: float) -> dict:
    if bets.empty:
        return {"bets": 0}
    b = bets.sort_values(["settled_at", "race_id"], kind="stable")
    pnl = (b["returned"] - b["stake"]).to_numpy()
    balance = np.concatenate([[bankroll], bankroll + pnl.cumsum()])
    peak = np.maximum.accumulate(balance)
    cluster = (b["track_id"].astype(str) + "|" + b["race_date"].astype(str)).to_numpy()
    lo, hi = ratio_bootstrap(pnl, b["stake"].to_numpy(), cluster)
    won = b["returned"].to_numpy() > 0
    longest = run = 0
    for w in won:
        run = 0 if w else run + 1
        longest = max(longest, run)
    live = b[b["payout_source"] != "refund"]
    broke = np.flatnonzero(balance[1:] <= 0)
    out = {
        "bets": int(len(b)),
        "races": int(b["race_id"].nunique()),
        "staked": float(b["stake"].sum()),
        "returned": float(b["returned"].sum()),
        "profit": float(pnl.sum()),
        "roi": float(pnl.sum() / b["stake"].sum()),
        "roi_low": lo,
        "roi_high": hi,
        # How many bets like these it would take to pin the return down to within 5 points either way.
        "bets_for_5_points": int((1.96 * float((b["returned"] / b["stake"]).std()) / 0.05) ** 2)
        if len(b) > 1
        else None,
        "win_rate": float(won.mean()),
        "expected_win_rate": float(b["p_model"].mean()),
        "max_drawdown": float((peak - balance).max()),
        "max_drawdown_pct": float(min(1.0, ((peak - balance) / peak).max())),
        "longest_losing_run": int(longest),
        "median_decision_odds": float(live["decision_odds"].median()),
        "median_final_odds": float(live["final_odds"].median()),
        "bankroll": bankroll,
        "bankroll_gone_on": str(b["race_date"].iloc[broke[0]]) if len(broke) else None,
        "refunds": int((b["payout_source"] == "refund").sum()),
        "official_payouts": int((b["payout_source"] == "official").sum()),
        "equity": equity_curve(b, bankroll).to_dict("records"),
    }
    return out


def segment_returns(bets: pd.DataFrame, segments: dict, min_bets: int = 50) -> dict:
    out = {}
    for name, fn in segments.items():
        labels = fn(bets)
        if labels is None:
            continue
        rows = []
        for v, g in bets.groupby(labels.to_numpy()):
            rows.append(
                {
                    "value": str(v),
                    "bets": int(len(g)),
                    "roi": float(g["returned"].sum() / g["stake"].sum() - 1),
                    "too_few": len(g) < min_bets,
                }
            )
        out[name] = sorted(rows, key=lambda r: -r["bets"])
    return out


def run_all(pred: pd.DataFrame, history: pd.DataFrame, cfg: SimConfig = SimConfig()) -> dict:
    """Run every pre-registered strategy, plus takeout sensitivity for the bettable ones."""
    from .walkforward import SEGMENTS

    d = attach_prices(pred, history, cfg)
    results, ledgers = {}, {}
    for st in STRATEGIES:
        bets = simulate(d, st, cfg)
        r = summarise_bets(bets, cfg.bankroll)
        r |= {"description": st.description, "achievable": st.achievable}
        if len(bets):
            r["segments"] = segment_returns(bets, SEGMENTS)
        ledgers[st.name] = bets
        results[st.name] = r
    for rate in (0.0, 0.15, 0.20, 0.22):
        alt = replace(cfg, rules=replace(cfg.rules, takeout=rate))
        da = attach_prices(pred, history, alt)
        for st in STRATEGIES:
            # Official payouts already contain the real takeout, so there is nothing to vary.
            paid = ledgers[st.name]
            derived = len(paid) and (paid["payout_source"] == "derived").any() and paid["official"].isna().all()
            if st.achievable and st.kelly_fraction is None and derived:
                bets = simulate(da, st, alt)
                results[st.name].setdefault("roi_by_takeout", {})[f"{rate:.2f}"] = (
                    float(bets["returned"].sum() / bets["stake"].sum() - 1) if len(bets) else None
                )
    for st in STRATEGIES:
        if "roi_by_takeout" in results[st.name]:
            results[st.name]["roi_by_takeout"][f"{cfg.rules.takeout:.2f}"] = results[st.name].get("roi")
    return {"strategies": results, "ledgers": ledgers, "eligible_races": int(d.loc[d["eligible"], "race_id"].nunique())}
