"""Paper-betting simulator.

A strategy sees only the price available at decision time. The bet is settled later at the official
payout if there is one, or else from the final pool with the bet itself added to that pool.
Stakes leave the bankroll when the bet is placed and winnings return when the result is known, so
overlapping races compete for the same money.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..market.pools import PoolRules, share_pool_returns, winning_selections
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
        "Benchmark: morning-line favourite",
        lambda d: _one_per_race(d, _best_in_race(d, "ml_odds", False)),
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
    d["final_odds"] = np.nan
    for _, g in d[~d["late_scratch"]].groupby("race_id", sort=False):
        pool = g["win_pool"].to_numpy(float)
        if np.isfinite(pool).all() and pool.sum() > 0:
            net = pool.sum() * (1 - cfg.rules.takeout)
            odds = [cfg.rules.finish(net / x) if x > 0 else np.nan for x in pool]
            d.loc[g.index, "final_odds"] = odds

    # Usual pool size at the track, measured on earlier days only.
    totals = (
        history.groupby(["track_id", "race_date", "race_id"])["win_pool"].sum(min_count=1).reset_index().dropna()
    )
    by_track = {t: g for t, g in totals.groupby("track_id")}

    def usual(track, day) -> float:
        g = by_track.get(track)
        past = g.loc[g["race_date"] < day, "win_pool"] if g is not None else pd.Series(dtype=float)
        return float(past.median()) if len(past) >= 5 else np.nan

    keys = d[["track_id", "race_date"]].drop_duplicates()
    keys["prior_pool"] = [usual(t, day) for t, day in keys.itertuples(index=False)]
    d = d.merge(keys, on=["track_id", "race_date"], how="left").set_index(d.index)
    d["eligible"] = d["prior_pool"] >= cfg.min_prior_track_pool
    return d


def simulate(d: pd.DataFrame, strategy: Strategy, cfg: SimConfig) -> pd.DataFrame:
    """Return one row per bet, in the order placed."""
    e = d[d["eligible"]]
    picked = strategy.select(e).fillna(False).astype(bool)
    picks = e[picked].sort_values(["decision_time", "race_id", "post_position"], kind="stable")
    fields = {r: g for r, g in d[d["race_id"].isin(picks["race_id"])].groupby("race_id", sort=False)}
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
        if stake < 1 or stake > bankroll:
            continue
        unit, source = _settle(fields[row.race_id], row.Index, stake, cfg.rules)
        if unit is None:
            continue
        returned = stake * unit
        bankroll -= stake
        known = row.result_known_at if pd.notna(row.result_known_at) else row.post_time
        heapq.heappush(pending, (known, seq, returned))
        bets.append(
            {
                "entry_id": row.entry_id, "race_id": row.race_id, "track_id": row.track_id, "race_date": row.race_date,
                "placed_at": row.decision_time, "settled_at": known, "surface": row.surface,
                "distance_yards": row.distance_yards, "field_size": row.field_size, "class_level": row.class_level,
                "p_model": row.p, "decision_odds": row.decision_odds, "final_odds": row.final_odds,
                "stake": stake, "returned": returned, "payout_source": source,
            }
        )  # fmt: skip
    return pd.DataFrame(bets)


def _settle(field: pd.DataFrame, index, stake: float, rules: PoolRules) -> tuple[float | None, str]:
    row = field.loc[index]
    if row["late_scratch"]:
        return 1.0, "refund"
    f = field[~field["late_scratch"]]
    finish = [None if pd.isna(x) else int(x) for x in f["finish_position"]]
    winners = winning_selections(finish, 1)
    pos = f.index.get_loc(index)
    if pos not in winners:
        return 0.0, "derived"
    if pd.notna(row["official_win_return"]):
        return float(row["official_win_return"]), "official"
    pool = f["win_pool"].to_numpy(float)
    if not np.isfinite(pool).all():
        return None, "unpriced"
    return share_pool_returns(pool, pos, winners, rules, own_stake=stake), "derived"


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
    out = {
        "bets": int(len(b)),
        "races": int(b["race_id"].nunique()),
        "staked": float(b["stake"].sum()),
        "returned": float(b["returned"].sum()),
        "profit": float(pnl.sum()),
        "roi": float(pnl.sum() / b["stake"].sum()),
        "roi_low": lo,
        "roi_high": hi,
        "win_rate": float(won.mean()),
        "expected_win_rate": float(b["p_model"].mean()),
        "max_drawdown": float((peak - balance).max()),
        "max_drawdown_pct": float(((peak - balance) / peak).max()),
        "longest_losing_run": int(longest),
        "median_decision_odds": float(live["decision_odds"].median()),
        "median_final_odds": float(live["final_odds"].median()),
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
        alt = SimConfig(
            cfg.bankroll, PoolRules(rate, cfg.rules.breakage_unit, cfg.rules.minimum_return), cfg.min_prior_track_pool
        )
        da = attach_prices(pred, history, alt)
        for st in STRATEGIES:
            if st.achievable and st.kelly_fraction is None:
                bets = simulate(da, st, alt)
                results[st.name].setdefault("roi_by_takeout", {})[f"{rate:.2f}"] = (
                    float(bets["returned"].sum() / bets["stake"].sum() - 1) if len(bets) else None
                )
    for st in STRATEGIES:
        if "roi_by_takeout" in results[st.name]:
            results[st.name]["roi_by_takeout"][f"{cfg.rules.takeout:.2f}"] = results[st.name].get("roi")
    return {"strategies": results, "ledgers": ledgers, "eligible_races": int(d.loc[d["eligible"], "race_id"].nunique())}
