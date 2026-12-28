"""Settle a straight bet from official payouts, or failing that from final pools."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..config import get_settings
from ..orm import (
    BetStatus,
    Entry,
    EntryStatus,
    Payout,
    PoolSnapshot,
    PoolType,
    Race,
    RaceStatus,
    TakeoutSchedule,
)
from .pools import PoolRules, paying_places, share_pool_returns, winning_selections


@dataclass(frozen=True)
class Outcome:
    status: BetStatus
    returned: float
    source: str  # official | derived | refund


def rules_for(s: Session, track_id: int, pool_type: PoolType, on) -> PoolRules:
    rows = s.scalars(
        select(TakeoutSchedule).where(
            TakeoutSchedule.pool_type == pool_type,
            (TakeoutSchedule.track_id == track_id) | TakeoutSchedule.track_id.is_(None),
        )
    ).all()
    valid = [
        r
        for r in rows
        if (r.effective_from is None or r.effective_from <= on) and (r.effective_to is None or r.effective_to >= on)
    ]
    if not valid:
        return PoolRules(takeout=get_settings().default_win_takeout)
    best = max(valid, key=lambda r: (r.track_id is not None, r.effective_from or on.min))
    return PoolRules(best.rate, best.breakage_unit, best.minimum_return)


def settle_entry(s: Session, entry_id: int, pool: PoolType, stake: float, at: datetime) -> Outcome | None:
    """Return None if the outcome was not yet knowable at ``at``."""
    entry = s.get(Entry, entry_id)
    race = s.get(
        Race, entry.race_id, options=[selectinload(Race.entries).joinedload(Entry.result), joinedload(Race.track)]
    )
    if race.status is RaceStatus.CANCELLED:
        return Outcome(BetStatus.REFUNDED, stake, "refund")
    if entry.status is EntryStatus.SCRATCHED:
        announced = entry.scratched_at is None or entry.scratched_at <= at
        return Outcome(BetStatus.REFUNDED, stake, "refund") if announced else None

    runners = [e for e in race.entries if e.status is EntryStatus.ENTERED]
    known = [e for e in runners if e.result and e.result.known_at <= at]
    if race.status is not RaceStatus.OFFICIAL or not known:
        return None
    finish = [e.result.finish_position if e.result else None for e in runners]
    idx = next(i for i, e in enumerate(runners) if e.id == entry_id)
    winners = winning_selections(finish, paying_places(pool.value, len(runners)))
    if not winners:
        return None
    if idx not in winners:
        return Outcome(BetStatus.LOST, 0.0, "official")

    if entry.program_number:
        paid = s.scalar(
            select(Payout.return_per_unit).where(
                Payout.race_id == race.id,
                Payout.pool_type == pool,
                Payout.combination == entry.program_number,
                Payout.known_at <= at,
            )
        )
        if paid is not None:
            return Outcome(BetStatus.WON, stake * paid, "official")

    amounts = {
        p.entry_id: p.amount
        for p in s.scalars(
            select(PoolSnapshot).where(
                PoolSnapshot.entry_id.in_([e.id for e in runners]),
                PoolSnapshot.pool_type == pool,
                PoolSnapshot.is_final,
            )
        )
    }
    if len(amounts) != len(runners):
        return None  # won, but nothing trustworthy to price it with yet
    rules = rules_for(s, race.track_id, pool, race.race_date)
    unit = share_pool_returns([amounts[e.id] for e in runners], idx, winners, rules, own_stake=stake)
    return Outcome(BetStatus.WON, stake * unit, "derived")
