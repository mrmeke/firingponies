from datetime import UTC, datetime, timedelta

import pytest
from conftest import POST, make_race
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from firingponies.orm import AuditLog, BetStatus, CoolingOffPeriod, PaperAccount, PaperBet, PoolType
from firingponies.risk import audit, ledger
from firingponies.risk.ledger import RiskRejection

FINISH = [1, 2, 3, 4, 5, 6, 7, 8]
BEFORE, AFTER = POST - timedelta(hours=1), POST + timedelta(hours=1)


@pytest.fixture
def clock(monkeypatch):
    """Move the real-time clock that limits run on."""

    class Clock:
        at = datetime(2030, 5, 1, 12, tzinfo=UTC)

        def forward(self, **kw):
            self.at += timedelta(**kw)

    c = Clock()
    monkeypatch.setattr(ledger, "real_now", lambda: c.at)
    return c


@pytest.fixture
def account(s, clock):
    return ledger.create_account(s, "Test", 1000, "tester")


def bet(s, account, entry, stake=10, pool=PoolType.WIN):
    b = ledger.place_bet(s, account.id, entry, pool, stake, "tester")
    return b


def code(fn, *args):
    with pytest.raises(RiskRejection) as e:
        fn(*args)
    return e.value.code


# --- placing -------------------------------------------------------------------------------------


def test_a_bet_moves_the_balance_and_records_the_price_seen(s, load, account, configure):
    ids = load(make_race())
    configure(replay_at=BEFORE.isoformat())
    b = bet(s, account, ids["Alpha"])
    assert (b.mode, b.odds_at_placement, b.odds_kind_at_placement) == ("paper", 3.0, "morning_line")
    assert float(account.balance) == 990


def test_bets_are_refused_after_post_or_on_a_scratched_runner(s, load, account, configure):
    ids = load(make_race(Bravo={"scratched_at": BEFORE}))
    configure(replay_at=BEFORE.isoformat())
    assert code(bet, s, account, ids["Bravo"]) == "scratched"
    configure(replay_at=POST.isoformat())
    assert code(bet, s, account, ids["Alpha"]) == "closed"
    assert float(account.balance) == 1000


def test_stake_limits(s, load, account, configure):
    ids = load(make_race())
    configure(replay_at=BEFORE.isoformat())
    assert code(bet, s, account, ids["Alpha"], 20.01) == "max_single_stake"
    for _ in range(5):
        bet(s, account, ids["Alpha"], 20)
    assert code(bet, s, account, ids["Alpha"], 1) == "daily_stake"


def test_stake_cannot_exceed_the_balance(s, load, clock, configure):
    ids = load(make_race())
    configure(replay_at=BEFORE.isoformat())
    small = ledger.create_account(s, "Small", 5, "tester")
    assert code(bet, s, small, ids["Alpha"], 6) == "insufficient_balance"


def test_the_database_itself_refuses_anything_but_paper_bets(s, load, account):
    ids = load(make_race())
    row = {"account_id": account.id, "entry_id": ids["Alpha"], "pool_type": PoolType.WIN, "stake": 1, "placed_at": POST}
    s.add(PaperBet(mode="real", **row))
    with pytest.raises(IntegrityError, match="ck_paper_only"):
        s.flush()


# --- limits and cooling-off ----------------------------------------------------------------------


def test_loosening_waits_a_day_and_tightening_is_immediate(s, account, clock):
    ledger.request_limit(s, account.id, "daily_stake", 500, "tester")
    assert ledger.current_limits(s, account.id)["daily_stake"] == 100
    clock.forward(hours=23, minutes=59)
    assert ledger.current_limits(s, account.id)["daily_stake"] == 100
    clock.forward(minutes=2)
    assert ledger.current_limits(s, account.id)["daily_stake"] == 500
    ledger.request_limit(s, account.id, "daily_stake", 50, "tester")
    assert ledger.current_limits(s, account.id)["daily_stake"] == 50


def test_tightening_cancels_a_waiting_increase(s, account, clock):
    ledger.request_limit(s, account.id, "daily_stake", 500, "tester")
    ledger.request_limit(s, account.id, "daily_stake", 80, "tester")
    clock.forward(days=2)
    assert ledger.current_limits(s, account.id)["daily_stake"] == 80


def test_cooling_off_blocks_bets_and_a_shorter_one_cannot_replace_it(s, load, account, clock, configure):
    ids = load(make_race())
    configure(replay_at=BEFORE.isoformat())
    ledger.start_cooling_off(s, account.id, timedelta(days=7), "asked", "tester")
    ledger.start_cooling_off(s, account.id, timedelta(hours=1), "asked", "tester")
    clock.forward(days=6)
    assert code(bet, s, account, ids["Alpha"]) == "cooling_off"
    clock.forward(days=1, minutes=1)
    bet(s, account, ids["Alpha"])


def test_reaching_a_loss_limit_starts_cooling_off(s, load, account, clock, configure):
    ids = load(make_race(finish=FINISH, pools={"win": [1000] * 8}))
    configure(replay_at=BEFORE.isoformat())
    for _ in range(3):
        bet(s, account, ids["Bravo"], 20)
    configure(replay_at=AFTER.isoformat())
    assert ledger.settle_open_bets(s) == 3
    period = s.scalars(select(CoolingOffPeriod)).one()
    assert period.automatic and "Daily" in period.reason
    configure(replay_at=BEFORE.isoformat())
    assert code(bet, s, account, ids["Alpha"]) == "cooling_off"
    # The cooling-off period ends after a day, by which time the daily window has also moved on.
    clock.forward(hours=25)
    bet(s, account, ids["Alpha"])


def test_replaying_an_old_card_does_not_reset_the_limits(s, load, account, configure):
    ids = load(make_race("R1"), make_race("R2", post=POST - timedelta(days=60)))
    first = load(make_race("R1"))
    configure(replay_at=BEFORE.isoformat())
    for _ in range(5):
        bet(s, account, first["Alpha"], 20)
    configure(replay_at=(POST - timedelta(days=60, hours=1)).isoformat())
    assert code(bet, s, account, ids["Alpha"], 5) == "daily_stake"


# --- settlement ----------------------------------------------------------------------------------


def settle(s, account, configure, entry, pool=PoolType.WIN, stake=10):
    configure(replay_at=BEFORE.isoformat())
    b = bet(s, account, entry, stake, pool)
    configure(replay_at=(POST + timedelta(minutes=5)).isoformat())
    assert ledger.settle_open_bets(s) == 0, "settled before the result was public"
    configure(replay_at=AFTER.isoformat())
    ledger.settle_open_bets(s)
    return b


def test_official_payout_is_used_when_there_is_one(s, load, account, configure):
    ids = load(make_race(finish=FINISH, pools={"win": [1000] * 8}, payouts=[("win", "1", 3.4)]))
    b = settle(s, account, configure, ids["Alpha"])
    assert (b.status, float(b.returned), b.payout_source) == (BetStatus.WON, 34.0, "official")
    assert float(account.balance) == 1024


def test_otherwise_the_payout_is_worked_out_from_pools_and_says_so(s, load, account, configure):
    ids = load(make_race(finish=FINISH, pools={"win": [1000] * 8}))
    b = settle(s, account, configure, ids["Alpha"])
    # (8000 + 10) x 0.83 / (1000 + 10) = 6.58, broken down to 6.50.
    assert (float(b.returned), b.payout_source) == (65.0, "derived")


def test_a_winner_that_cannot_be_priced_stays_open(s, load, account, configure):
    ids = load(make_race(finish=FINISH))
    b = settle(s, account, configure, ids["Alpha"])
    assert b.status is BetStatus.OPEN and b.returned is None


def test_a_late_scratch_is_refunded(s, load, account, configure):
    ids = load(make_race())
    configure(replay_at=BEFORE.isoformat())
    b = bet(s, account, ids["Alpha"])
    load(make_race(Alpha={"scratched_at": POST - timedelta(minutes=5)}))
    s.expire_all()
    assert ledger.settle_open_bets(s) == 0  # the scratch is not public yet
    configure(replay_at=POST.isoformat())
    assert ledger.settle_open_bets(s) == 1
    assert (b.status, float(b.returned), b.payout_source) == (BetStatus.REFUNDED, 10.0, "refund")
    assert float(s.get(PaperAccount, account.id).balance) == 1000
    assert ledger.usage(s, account.id)["daily_stake"] == 0


def test_losing_bets(s, load, account, configure):
    ids = load(make_race(finish=FINISH, pools={"win": [1000] * 8}))
    b = settle(s, account, configure, ids["Hotel"])
    assert (b.status, float(b.returned)) == (BetStatus.LOST, 0.0)


# --- audit ---------------------------------------------------------------------------------------


def test_every_action_is_audited_and_the_chain_holds(s, load, account, configure):
    ids = load(make_race(finish=FINISH, payouts=[("win", "1", 3.4)]))
    settle(s, account, configure, ids["Alpha"])
    ledger.request_limit(s, account.id, "daily_loss", 10, "tester")
    ledger.start_cooling_off(s, account.id, timedelta(hours=1), "asked", "tester")
    actions = s.scalars(select(AuditLog.action).order_by(AuditLog.seq)).all()
    assert actions == ["account.create", "bet.place", "bet.settle", "limit.request", "cooling_off.start"]
    assert audit.verify(s) == (True, None)


@pytest.mark.parametrize("sql", ["UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"])
def test_the_database_refuses_to_change_the_audit_log(s, account, sql):
    with pytest.raises(DBAPIError, match="append-only"):
        s.execute(text(sql))


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_log SET payload = '{}' WHERE seq = 2",
        "DELETE FROM audit_log WHERE seq = 2",
    ],
)
def test_tampering_around_the_trigger_is_detected(s, account, sql):
    for n in range(3):
        audit.write(s, "tester", "note", {"n": n})
    s.execute(text("ALTER TABLE audit_log DISABLE TRIGGER USER"))
    s.execute(text(sql))
    s.expire_all()
    assert audit.verify(s) == (False, 2)
