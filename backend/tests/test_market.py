import numpy as np
import pytest

from firingponies.market import odds
from firingponies.market.pools import (
    PoolRules,
    paying_places,
    share_pool_returns,
    win_odds_from_pool,
    winning_selections,
)

EXACT = PoolRules(takeout=0.17, breakage_unit=0, minimum_return=0)


def test_win_payout_worked_example():
    # $100,000 pool, 17% takeout leaves $83,000. $25,000 on the winner: 3.32, broken down to 3.30.
    pool = [25_000, 40_000, 35_000]
    assert share_pool_returns(pool, 0, [0], EXACT) == pytest.approx(3.32)
    assert share_pool_returns(pool, 0, [0], PoolRules(0.17)) == pytest.approx(3.30)
    assert share_pool_returns(pool, 1, [0], PoolRules(0.17)) == 0


def test_breakage_does_not_eat_an_exact_multiple():
    assert PoolRules(0).round_down(2.3) == pytest.approx(2.3)
    assert PoolRules(0).round_down(2.39999) == pytest.approx(2.3)


def test_place_pool_splits_profit_between_both_horses():
    # $10,000 place pool, 17% takeout: 8,300 net, less 2,000 + 3,000 staked on the placed pair = 3,300 profit.
    pool = [2_000, 3_000, 5_000]
    assert share_pool_returns(pool, 0, [0, 1], EXACT) == pytest.approx(1 + 1_650 / 2_000)
    assert share_pool_returns(pool, 1, [0, 1], EXACT) == pytest.approx(1 + 1_650 / 3_000)


@pytest.mark.parametrize("winners", [[0], [1, 2], [0, 1, 3]])
def test_payouts_never_exceed_net_pool(winners):
    pool = [900.0, 2_500.0, 400.0, 6_200.0]
    rules = PoolRules(0.17, 0.10, 0)
    paid = sum(pool[w] * share_pool_returns(pool, w, winners, rules) for w in winners)
    assert paid <= sum(pool) * 0.83 + 1e-6


def test_minimum_return_when_everyone_backed_the_winner():
    assert share_pool_returns([99_000, 1_000], 0, [0], PoolRules(0.17)) == 1.05


def test_own_bet_lowers_own_price():
    pool = [200.0, 500.0, 300.0]
    before = win_odds_from_pool(pool, 0, EXACT)
    after = win_odds_from_pool(pool, 0, EXACT, own_stake=100)
    assert after == pytest.approx(1_100 * 0.83 / 300)
    assert after < before


def test_betting_in_proportion_to_the_pool_loses_exactly_the_takeout():
    pool = np.array([10.0, 20, 30, 40])
    for winner in range(4):
        assert pool[winner] * share_pool_returns(pool, winner, [winner], EXACT) == pytest.approx(83)


def test_places_and_dead_heats():
    assert [paying_places("show", n) for n in (3, 4, 5, 9)] == [1, 2, 3, 3]
    assert winning_selections([1, None, 2, 2, 4], 2) == [0, 2, 3]
    with pytest.raises(ValueError):
        paying_places("exacta", 8)


def test_devig_methods():
    pool = np.array([10.0, 20, 30, 40])
    tote = 0.83 / (pool / pool.sum())
    assert odds.proportional(tote) == pytest.approx(pool / pool.sum())
    line = np.array([2.0, 3.0, 6.0, 21.0])
    p = odds.power(line)
    assert p.sum() == pytest.approx(1)
    assert np.all(np.diff(p) < 0)
    assert p[-1] < odds.proportional(line)[-1]  # more margin removed from the longshot


def test_edge():
    assert odds.edge(0.25, 4.0) == pytest.approx(0)
    assert odds.edge(0.25, 5.0) == pytest.approx(0.25)


def test_measured_takeout_follows_the_country_and_the_date():
    from datetime import date

    from firingponies.market.settlement import measured_takeout

    assert measured_takeout("KOR", date(2024, 5, 1)) == 0.2
    assert measured_takeout("FRA", date(2025, 12, 31)) == 0.165
    assert measured_takeout("FRA", date(2026, 1, 1)) == 0.155
    assert measured_takeout("USA", date(2026, 1, 1)) is None
    assert measured_takeout(None, date(2026, 1, 1)) is None
