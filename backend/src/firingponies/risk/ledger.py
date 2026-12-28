"""Paper accounts, limits, cooling-off and settlement.

Rules that protect the user from themselves:
- Tightening a limit takes effect at once. Loosening one waits 24 hours.
- Hitting a loss limit starts a cooling-off period automatically.
- A cooling-off period can be extended but not shortened or cancelled.
- Limits run on real time even in replay mode, so replaying old cards cannot get round them.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..clock import is_replay, now, real_now
from ..market.settlement import settle_entry
from ..orm import (
    BetStatus,
    CoolingOffPeriod,
    Entry,
    EntryStatus,
    OddsKind,
    OddsSnapshot,
    PaperAccount,
    PaperBet,
    PoolType,
    RaceStatus,
    RiskLimit,
)
from . import audit

LOOSENING_DELAY = timedelta(hours=24)
AUTO_COOL_OFF = timedelta(hours=24)

WINDOWS = {"daily": timedelta(days=1), "weekly": timedelta(days=7), "monthly": timedelta(days=30)}
DEFAULT_LIMITS = {
    "max_single_stake": 20,
    "daily_stake": 100,
    "weekly_stake": 400,
    "monthly_stake": 1200,
    "daily_loss": 60,
    "weekly_loss": 200,
    "monthly_loss": 500,
}
SUPPORTED_POOLS = {PoolType.WIN, PoolType.PLACE, PoolType.SHOW}


class RiskRejection(Exception):
    """The bet or change was refused. The message is safe to show the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def create_account(s: Session, name: str, bankroll: float, actor: str) -> PaperAccount:
    if bankroll <= 0:
        raise RiskRejection("invalid_bankroll", "Starting bankroll must be more than zero.")
    acc = PaperAccount(name=name, starting_bankroll=bankroll, balance=bankroll)
    s.add(acc)
    s.flush()
    t = real_now()
    for kind, amount in DEFAULT_LIMITS.items():
        s.add(RiskLimit(account_id=acc.id, kind=kind, amount=amount, requested_at=t, effective_at=t))
    audit.write(s, actor, "account.create", {"account_id": acc.id, "bankroll": bankroll, "limits": DEFAULT_LIMITS})
    s.flush()
    return acc


def current_limits(s: Session, account_id: int, at: datetime | None = None) -> dict[str, float]:
    at = at or real_now()
    out: dict[str, float] = {}
    q = (
        select(RiskLimit)
        .where(RiskLimit.account_id == account_id, RiskLimit.effective_at <= at)
        .order_by(RiskLimit.effective_at, RiskLimit.id)
    )
    for r in s.scalars(q):
        out[r.kind] = float(r.amount)
    return out


def pending_limits(s: Session, account_id: int) -> list[RiskLimit]:
    q = select(RiskLimit).where(RiskLimit.account_id == account_id, RiskLimit.effective_at > real_now())
    return list(s.scalars(q.order_by(RiskLimit.effective_at)))


def request_limit(s: Session, account_id: int, kind: str, amount: float, actor: str) -> RiskLimit:
    if kind not in DEFAULT_LIMITS:
        raise RiskRejection("unknown_limit", f"Unknown limit: {kind}.")
    if amount < 0:
        raise RiskRejection("invalid_limit", "A limit cannot be negative.")
    _lock_account(s, account_id)
    t = real_now()
    present = current_limits(s, account_id, t).get(kind, 0.0)
    loosening = amount > present
    if not loosening:
        # Tightening also withdraws any looser change still waiting to take effect.
        for p in pending_limits(s, account_id):
            if p.kind == kind:
                s.delete(p)
    row = RiskLimit(
        account_id=account_id,
        kind=kind,
        amount=amount,
        requested_at=t,
        effective_at=t + LOOSENING_DELAY if loosening else t,
    )
    s.add(row)
    audit.write(
        s,
        actor,
        "limit.request",
        {"account_id": account_id, "kind": kind, "from": present, "to": amount, "effective_at": row.effective_at},
    )
    s.flush()
    return row


def active_cooling_off(s: Session, account_id: int) -> CoolingOffPeriod | None:
    t = real_now()
    q = (
        select(CoolingOffPeriod)
        .where(CoolingOffPeriod.account_id == account_id, CoolingOffPeriod.starts_at <= t, CoolingOffPeriod.ends_at > t)
        .order_by(CoolingOffPeriod.ends_at.desc())
        .limit(1)
    )
    return s.scalars(q).first()


def start_cooling_off(
    s: Session, account_id: int, duration: timedelta, reason: str, actor: str, automatic: bool = False
) -> CoolingOffPeriod:
    if duration <= timedelta(0):
        raise RiskRejection("invalid_duration", "Cooling-off must last longer than zero.")
    t = real_now()
    period = CoolingOffPeriod(
        account_id=account_id, starts_at=t, ends_at=t + duration, reason=reason, automatic=automatic
    )
    s.add(period)
    audit.write(
        s,
        actor,
        "cooling_off.start",
        {"account_id": account_id, "ends_at": period.ends_at, "reason": reason, "automatic": automatic},
    )
    s.flush()
    return period


def usage(s: Session, account_id: int) -> dict[str, float]:
    """Stakes and net losses in each rolling window, by when they were really recorded."""
    out = {}
    t = real_now()
    for name, span in WINDOWS.items():
        staked = s.scalar(
            select(func.coalesce(func.sum(PaperBet.stake), 0)).where(
                PaperBet.account_id == account_id,
                PaperBet.recorded_at > t - span,
                PaperBet.status.not_in([BetStatus.REFUNDED, BetStatus.CANCELLED]),
            )
        )
        net = s.scalar(
            select(func.coalesce(func.sum(PaperBet.stake - PaperBet.returned), 0)).where(
                PaperBet.account_id == account_id,
                PaperBet.settled_at > t - span,
                PaperBet.status.in_([BetStatus.WON, BetStatus.LOST]),
            )
        )
        out[f"{name}_stake"] = float(staked)
        out[f"{name}_loss"] = max(0.0, float(net))
    return out


def _lock_account(s: Session, account_id: int) -> PaperAccount:
    acc = s.scalars(select(PaperAccount).where(PaperAccount.id == account_id).with_for_update()).first()
    if acc is None:
        raise RiskRejection("no_account", "That paper account does not exist.")
    return acc


def latest_decision_price(s: Session, entry_id: int, at: datetime) -> OddsSnapshot | None:
    """Newest price a bettor could have seen. Final odds are never offered."""
    q = (
        select(OddsSnapshot)
        .where(
            OddsSnapshot.entry_id == entry_id,
            OddsSnapshot.kind != OddsKind.FINAL,
            OddsSnapshot.captured_at <= at,
        )
        .order_by(OddsSnapshot.captured_at.desc(), OddsSnapshot.id.desc())
        .limit(1)
    )
    return s.scalars(q).first()


def place_bet(
    s: Session,
    account_id: int,
    entry_id: int,
    pool_type: PoolType,
    stake: float,
    actor: str,
    p_model: float | None = None,
) -> PaperBet:
    acc = _lock_account(s, account_id)
    entry = s.get(Entry, entry_id, options=[joinedload(Entry.race)])
    if entry is None:
        raise RiskRejection("no_entry", "That runner does not exist.")
    t = now()
    stake = round(stake, 2)
    if pool_type not in SUPPORTED_POOLS:
        raise RiskRejection("unsupported_pool", "Paper bets support win, place and show only.")
    if stake <= 0:
        raise RiskRejection("invalid_stake", "Stake must be more than zero.")
    if entry.status is EntryStatus.SCRATCHED:
        raise RiskRejection("scratched", "This runner is scratched.")
    if entry.race.status is RaceStatus.CANCELLED:
        raise RiskRejection("cancelled", "This race is cancelled.")
    if entry.race.post_time <= t:
        raise RiskRejection("closed", "Betting has closed on this race.")

    if cool := active_cooling_off(s, account_id):
        raise RiskRejection("cooling_off", f"Cooling-off is active until {cool.ends_at:%Y-%m-%d %H:%M} UTC.")

    limits, used = current_limits(s, account_id), usage(s, account_id)
    if stake > limits["max_single_stake"]:
        raise RiskRejection("max_single_stake", f"Stake is over your ${limits['max_single_stake']:.2f} per-bet limit.")
    if stake > float(acc.balance):
        raise RiskRejection("insufficient_balance", "Stake is more than the account balance.")
    for window in WINDOWS:
        if used[f"{window}_loss"] >= limits[f"{window}_loss"]:
            raise RiskRejection(f"{window}_loss", f"Your {window} loss limit is reached.")
        if used[f"{window}_stake"] + stake > limits[f"{window}_stake"]:
            raise RiskRejection(f"{window}_stake", f"This would take you over your {window} stake limit.")

    price = latest_decision_price(s, entry_id, t)
    bet = PaperBet(
        account_id=account_id,
        entry_id=entry_id,
        mode="paper",
        pool_type=pool_type,
        stake=stake,
        placed_at=t,
        recorded_at=real_now(),
        odds_at_placement=price.decimal_odds if price and pool_type is PoolType.WIN else None,
        odds_kind_at_placement=price.kind.value if price and pool_type is PoolType.WIN else None,
        p_model=p_model,
        status=BetStatus.OPEN,
    )
    acc.balance = float(acc.balance) - stake
    s.add(bet)
    s.flush()
    audit.write(
        s,
        actor,
        "bet.place",
        {
            "bet_id": bet.id,
            "account_id": account_id,
            "entry_id": entry_id,
            "pool": pool_type.value,
            "stake": stake,
            "placed_at": t,
            "replay": is_replay(),
        },
    )
    return bet


def settle_open_bets(s: Session, actor: str = "worker") -> int:
    """Settle bets whose result was knowable by the application clock."""
    t = now()
    settled = 0
    bets = s.scalars(select(PaperBet).where(PaperBet.status == BetStatus.OPEN).order_by(PaperBet.id).with_for_update())
    accounts: set[int] = set()
    for bet in list(bets):
        outcome = settle_entry(s, bet.entry_id, bet.pool_type, float(bet.stake), t)
        if outcome is None:
            continue
        acc = _lock_account(s, bet.account_id)
        bet.returned = round(outcome.returned, 2)
        bet.status = outcome.status
        bet.payout_source = outcome.source
        bet.settled_at = real_now()
        acc.balance = float(acc.balance) + float(bet.returned)
        audit.write(
            s,
            actor,
            "bet.settle",
            {"bet_id": bet.id, "status": bet.status.value, "returned": bet.returned, "source": outcome.source},
        )
        accounts.add(bet.account_id)
        settled += 1
    s.flush()
    for account_id in accounts:
        _enforce_loss_limits(s, account_id)
    return settled


def _enforce_loss_limits(s: Session, account_id: int) -> None:
    limits, used = current_limits(s, account_id), usage(s, account_id)
    breached = [w for w in WINDOWS if used[f"{w}_loss"] >= limits[f"{w}_loss"]]
    if breached and active_cooling_off(s, account_id) is None:
        start_cooling_off(
            s, account_id, AUTO_COOL_OFF, f"{breached[-1].capitalize()} loss limit reached", "system", automatic=True
        )
