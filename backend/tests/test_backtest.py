import numpy as np
import pandas as pd
import pytest
from synthetic import make

from firingponies.backtest import walkforward as wf
from firingponies.backtest.simulator import (
    STRATEGIES,
    SimConfig,
    Strategy,
    attach_prices,
    run_all,
    simulate,
    summarise_bets,
)
from firingponies.market.pools import PoolRules
from firingponies.ml.groups import Groups

FAST = wf.Protocol()
EVERY = next(s for s in STRATEGIES if s.name == "bench_every_runner")


@pytest.fixture(scope="module")
def signal():
    return wf.run(make(days=14, races_per_day=48, horses=300, seed=2), FAST)


def test_ensemble_beats_a_noisy_line_when_there_is_something_to_learn(signal):
    m = signal.metrics["models"]
    assert m["prerace:ensemble"]["vs_baseline"]["high"] < 0
    assert 0.8 < m["prerace:ensemble"]["calibration_slope"] < 1.25


def test_probabilities_and_intervals_are_coherent(signal):
    d = signal.predictions
    g = Groups(d["race_id"].to_numpy())
    for c in signal.columns:
        assert g.sum(d[c].to_numpy()) == pytest.approx(np.ones(g.count))
    assert (d["p_low"] <= d["p_high"]).all()
    assert (d["prerace:ensemble"] <= d["p_place"]).all() and (d["p_place"] <= d["p_show"]).all()


def test_no_model_finds_an_edge_in_a_pure_lottery():
    """The leak detector. With random winners, beating equal chance would mean seeing the answer."""
    r = wf.run(make(days=14, races_per_day=48, seed=4, signal=False), FAST)
    equal = r.metrics["models"]["equal"]["log_loss"]
    for name in ("fundamental:ensemble", "prerace:ensemble", "prerace:gbm", "prerace:forest", "prerace:bayes"):
        assert r.metrics["models"][name]["log_loss"] > equal - 0.01


def test_every_model_is_compared_with_plain_logistic_regression(signal):
    assert set(signal.metrics["vs_logistic"]) == set(wf.MODEL_NAMES) - {"logistic"}
    assert signal.metrics["baseline"] == "morning_line_rescaled"
    assert 0 < signal.metrics["rank_correlation"] < 1


@pytest.fixture(scope="module")
def unpriced():
    d = make(days=30, races_per_day=36, horses=300, seed=6)
    d["ml_odds"] = np.nan
    d["final_price"], d["win_pool"] = 0.8 / (d["win_pool"] / 50_000), np.nan
    return d


def test_races_without_an_early_price_are_judged_against_past_form(unpriced):
    r = wf.run(unpriced, wf.Protocol(min_train_days=10, refit_every=5, min_stack_blocks=1))
    assert r.metrics["baseline"] == "record_rescaled" and "morning_line" not in r.columns
    assert (r.predictions["prerace:ensemble"] == r.predictions["fundamental:ensemble"]).all()
    out = run_all(r.predictions, unpriced)["strategies"]
    assert out["edge_flat"]["bets"] == 0 and out["top_pick"]["bets"] > 0  # no early price, so no value bets
    assert "roi_by_takeout" not in out["edge_flat"]


def test_a_price_from_before_the_race_becomes_the_benchmark_and_can_be_bet():
    d = make(days=30, races_per_day=36, horses=300, seed=7)
    d["live_odds"], d["ml_odds"] = d["ml_odds"], np.nan
    d["final_price"], d["win_pool"] = (0.8 / (d["win_pool"] / 50_000)).clip(lower=1), np.nan
    unpriced = d["race_id"].isin(d["race_id"].unique()[::5])
    d.loc[unpriced, "live_odds"] = np.nan
    r = wf.run(d, wf.Protocol(min_train_days=10, refit_every=5, min_stack_blocks=1))
    m = r.metrics
    assert m["baseline"] == "early_price_rescaled"
    # Races without the price are scored, but not used to claim a win over the price.
    assert m["comparisons"]["prerace:ensemble vs early_price_rescaled"]["races"] == m["races_priced"] < m["races"]
    edge = run_all(r.predictions, d)
    bets = edge["ledgers"]["edge_flat"]
    assert len(bets) and (bets["p_model"] * bets["decision_odds"] > 1.2).all()
    assert not bets["race_id"].isin(d.loc[unpriced, "race_id"]).any()


def test_blocks_cover_every_later_day_once_and_the_final_test_starts_its_own():
    days = np.array([pd.Timestamp("2026-01-01").date() + pd.Timedelta(days=i) for i in range(50)])
    dev = wf.blocks(days, wf.Protocol(min_train_days=10, refit_every=15))
    assert dev == [(10, 25), (25, 40), (40, 50)]
    fin = wf.blocks(days, wf.Protocol(min_train_days=10, refit_every=15, final_from=days[33], stage="final"))
    assert fin == [(10, 25), (25, 33), (33, 48), (48, 50)]


def test_the_final_period_is_invisible_until_the_final_test(unpriced):
    days = np.unique(unpriced["race_date"])
    cut = days[24]
    p = {"min_train_days": 10, "refit_every": 5, "min_stack_blocks": 1, "final_from": cut}
    dev = wf.run(unpriced, wf.Protocol(**p))
    assert dev.predictions["race_date"].max() < cut
    changed = unpriced.copy()
    later = changed["race_date"] >= cut
    changed.loc[later, "finish_position"] = changed.loc[later, "finish_position"].to_numpy()[::-1]
    again = wf.run(changed, wf.Protocol(**p))
    assert again.metrics == dev.metrics
    fin = wf.run(unpriced, wf.Protocol(**p, stage="final"))
    assert fin.predictions["race_date"].min() == cut


def frame(**changes):
    d = make(days=8, races_per_day=12, horses=200, seed=9)
    d["prerace:ensemble"] = 1 / d["field_size"]
    for k, v in changes.items():
        d[k] = v
    return d


def test_backing_everything_returns_about_one_minus_takeout_for_a_calibrated_crowd():
    d = make(days=60, races_per_day=48, horses=400, seed=11, noise_market=0.0)
    d["prerace:ensemble"] = 1 / d["field_size"]
    cfg = SimConfig(bankroll=1e9, rules=PoolRules(0.17, 0, 0), min_prior_track_pool=0)
    bets = simulate(attach_prices(d, d, cfg), EVERY, cfg)
    s = summarise_bets(bets, cfg.bankroll)
    assert s["roi_low"] - 0.02 < -0.17 < s["roi_high"] + 0.02


def test_decision_uses_the_early_price_and_settlement_the_final_pool():
    d = frame()
    cfg = SimConfig(min_prior_track_pool=0)
    priced = attach_prices(d, d, cfg)
    assert priced["decision_odds"].equals(priced["ml_odds"].rename("decision_odds"))
    bets = simulate(priced, EVERY, cfg)
    w = bets[bets["returned"] > 0].iloc[0]
    assert w["returned"] / w["stake"] == pytest.approx(w["final_odds"], abs=0.35)  # own bet and breakage only
    assert w["returned"] / w["stake"] != pytest.approx(w["decision_odds"], abs=1e-6)


def test_live_price_replaces_the_morning_line_when_present():
    d = frame()
    d["live_odds"] = 9.0
    assert (attach_prices(d, d, SimConfig())["decision_odds"] == 9.0).all()


def test_track_filter_uses_earlier_days_only():
    d = frame()
    first = d["race_date"].min()
    priced = attach_prices(d, d, SimConfig(min_prior_track_pool=1))
    assert not priced.loc[priced["race_date"] == first, "eligible"].any()
    assert priced.loc[priced["race_date"] == d["race_date"].max(), "eligible"].all()


def test_late_scratch_is_refunded():
    d = frame()
    row = d.index[d["race_date"] == sorted(d["race_date"].unique())[1]][0]  # day one has no pool history
    d.loc[row, "late_scratch"] = True
    cfg = SimConfig(min_prior_track_pool=0)
    bets = simulate(attach_prices(d, d, cfg), EVERY, cfg)
    refund = bets[bets["entry_id"] == d.loc[row, "entry_id"]].iloc[0]
    assert refund["payout_source"] == "refund" and refund["returned"] == refund["stake"]


def test_official_payout_beats_a_derived_one():
    d = frame()
    d.loc[d["won"] == 1, "official_win_return"] = 7.7
    d["win_pool"] *= 1000  # far too big for our stake to move
    cfg = SimConfig(min_prior_track_pool=0)
    bets = simulate(attach_prices(d, d, cfg), EVERY, cfg)
    winners = bets[bets["returned"] > 0]
    assert (winners["payout_source"] == "official").all()
    assert (winners["returned"] / winners["stake"]).to_numpy() == pytest.approx(7.7)


def test_our_own_stake_lowers_the_official_payout_of_a_small_pool():
    d = frame(win_pool=np.nan)
    d.loc[d["won"] == 1, "official_win_return"] = 5.0
    cfg = SimConfig(min_prior_track_pool=0, rules=PoolRules(0.20, 0.10, 1.0))
    paid = {}
    for euros in (500.0, 500_000.0):
        bets = simulate(attach_prices(d.assign(win_paid=euros), d.assign(win_paid=euros), cfg), EVERY, cfg)
        w = bets[bets["returned"] > 0]
        paid[euros] = (w["returned"] / w["stake"]).round(6).unique().tolist()
    # 500 paid at 5.0 is 100 on the winner. Our 10 adds 8 to the payout and 10 to those sharing it: 508 / 110 = 4.62.
    assert paid == {500.0: [4.6], 500_000.0: [5.0]}


def test_races_with_tiny_pools_are_not_bet_on_even_at_a_track_that_also_has_big_ones():
    d = frame(win_pool=np.nan)
    local = d["race_id"].isin(sorted(d["race_id"].unique())[::2])
    d["pool_reach"] = np.where(local, "local", "national")
    d["win_paid"] = np.where(local, 500.0, 100_000.0)
    last = d["race_date"] == d["race_date"].max()
    e = attach_prices(d, d, SimConfig())["eligible"]
    assert not e[last & local].any() and e[last & ~local].all()


def test_prices_from_small_pools_do_not_count_as_a_market():
    from firingponies.backtest.walkforward import benchmarks

    d = frame()
    d["pool_reach"] = np.where(d["race_id"] == d["race_id"].iloc[0], "local", "national")
    b = benchmarks(d, 1 / d["field_size"])
    thin = d["pool_reach"] == "local"
    for flag in ("has_final_market", "has_morning_line"):
        assert not b.loc[thin, flag].any() and b.loc[~thin, flag].all()


def test_money_adds_up_and_cannot_be_overspent():
    d = frame()
    cfg = SimConfig(bankroll=200, min_prior_track_pool=0, stop_when_broke=True)
    bets = simulate(attach_prices(d, d, cfg), EVERY, cfg)
    s = summarise_bets(bets, cfg.bankroll)
    assert s["equity"][-1]["balance"] == pytest.approx(200 + s["profit"])
    cash = pd.concat(
        [
            pd.DataFrame({"t": bets["placed_at"], "o": 1, "x": -bets["stake"]}),
            pd.DataFrame({"t": bets["settled_at"], "o": 0, "x": bets["returned"]}),
        ]
    ).sort_values(["t", "o"], kind="stable")
    assert 200 + cash["x"].cumsum().min() >= -1e-9


def test_flat_stakes_are_not_cut_short_but_ruin_is_reported():
    d = frame()
    cfg = SimConfig(bankroll=200, min_prior_track_pool=0)
    priced = attach_prices(d, d, cfg)
    bets = simulate(priced, EVERY, cfg)
    assert len(bets) == int((priced["eligible"] & ~priced["late_scratch"]).sum())
    assert summarise_bets(bets, cfg.bankroll)["bankroll_gone_on"] is not None


def test_kelly_never_exceeds_the_cap():
    d = frame()
    cfg = SimConfig(bankroll=1000, min_prior_track_pool=0)
    st = Strategy("k", "", lambda e: pd.Series(True, index=e.index), kelly_fraction=1.0, max_fraction=0.02)
    bets = simulate(attach_prices(d, d, cfg), st, cfg)
    if len(bets):
        assert bets["stake"].iloc[0] <= 20


def test_run_all_reports_every_strategy_and_flags_the_unachievable_one(signal):
    out = run_all(signal.predictions, signal.predictions, SimConfig(min_prior_track_pool=0))
    assert "prerace:ensemble vs morning_line_rescaled" in signal.metrics["comparisons"]
    assert set(out["strategies"]) == {s.name for s in STRATEGIES}
    assert not out["strategies"]["lookahead_edge"]["achievable"]
    roi = out["strategies"]["bench_every_runner"]["roi_by_takeout"]
    assert roi["0.00"] > roi["0.15"] > roi["0.22"]
