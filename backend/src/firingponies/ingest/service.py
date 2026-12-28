"""Write canonical records to the database. Safe to run repeatedly on the same data."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime
from itertools import batched

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..clock import real_now
from ..orm import (
    Coverage,
    DataQualityIssue,
    Entry,
    EntryChange,
    EntryStatus,
    Horse,
    Meeting,
    OddsSnapshot,
    Payout,
    Person,
    PoolSnapshot,
    PoolTotal,
    Race,
    Rating,
    RawDocument,
    ReferenceResult,
    Result,
    Sectional,
    Track,
)
from ..providers.base import Provider, RaceProvider, RaceRecord, RunnerRecord
from . import raw

TRACKED_FIELDS = (
    "jockey_id",
    "trainer_id",
    "equipment",
    "medication",
    "weight_lbs",
    "post_position",
    "official_rating",
)


def _upsert(s: Session, model, rows: list[dict], keys: list[str], returning=None, update: bool = True) -> list:
    """Insert or update. Rows go as parameters, so the statement is compiled once and cached."""
    if not rows:
        return []
    table = model.__table__
    stmt = insert(table)
    changes = {c: stmt.excluded[c] for c in rows[0] if c not in keys}
    if update and changes:
        stmt = stmt.on_conflict_do_update(index_elements=keys, set_=changes)
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=keys)
    if returning:
        stmt = stmt.returning(*(table.c[r.key] for r in returning))
        return list(s.connection().execute(stmt, rows).all())
    s.connection().execute(stmt, rows)
    return []


def _unique(rows: Iterable[dict], *keys: str) -> list[dict]:
    return list({tuple(r[k] for k in keys): r for r in rows}.values())


def record_documents(s: Session, provider: Provider) -> None:
    kept = [(loc, *raw.save(provider.key, payload), len(payload)) for loc, payload in provider.documents]
    kept += [(loc, *raw.adopt(path)) for loc, path in provider.files]
    for location, digest, stored_as, size in kept:
        row = {
            "provider": provider.key,
            "location": location,
            "sha256": digest,
            "stored_as": stored_as,
            "bytes": size,
            "fetched_at": real_now(),
        }
        _upsert(s, RawDocument, [row], ["provider", "sha256"], update=False)


def record_notes(s: Session, provider: Provider) -> None:
    """Store parse problems once; the same open note is not repeated on every run."""
    for n in provider.notes:
        exists = s.scalar(
            select(DataQualityIssue.id).where(
                DataQualityIssue.provider == provider.key,
                DataQualityIssue.check_name == n.check_name,
                DataQualityIssue.detail == n.detail,
                DataQualityIssue.resolved_at.is_(None),
            )
        )
        if exists is None:
            s.add(
                DataQualityIssue(
                    detected_at=real_now(),
                    provider=provider.key,
                    check_name=n.check_name,
                    severity=n.severity,
                    detail=n.detail,
                    affected=n.affected,
                )
            )


def field_is_complete(r: RaceRecord) -> bool:
    """Test a source's claim that every starter is listed, wherever the record itself allows it."""
    starters = [h for h in r.runners if h.scratched_at is None]
    placed = [h.finish_position for h in starters if h.finish_position]
    if r.official_starters is not None and len(starters) != r.official_starters:
        return False
    return len(starters) > 1 and max(placed, default=0) <= len(starters)


def ingest_races(s: Session, provider: RaceProvider, since=None, until=None, batch: int = 500) -> int:
    total = 0
    records: Iterator[RaceRecord] = iter(provider.fetch_races(since, until))
    downgraded: list[str] = []
    for chunk in batched(records, batch):
        for r in chunk:
            if r.coverage is Coverage.COMPLETE and not field_is_complete(r):
                r.coverage = Coverage.UNVERIFIED
                downgraded.append(r.race_id)
        key = provider.writes_as or provider.key
        _write_batch(s, key, list(chunk), provider.identity or key)
        s.flush()
        total += len(chunk)
    if downgraded:
        provider.note(
            "field_not_verified",
            "warning",
            "The runners listed do not match the official number of starters or the finishing order. "
            f"Kept out of models and backtests. Example race: {downgraded[0]}.",
            len(downgraded),
        )
    reference = [{"provider": provider.key, **vars(r)} for r in provider.fetch_reference()]
    _upsert(s, ReferenceResult, reference, ["provider", "external_id", "horse_name"])
    record_documents(s, provider)
    record_notes(s, provider)
    return total


def _known(x: RaceRecord | RunnerRecord, held: datetime) -> dict:
    """A card in hand is known now, even if the usual publication time assumed for it is still to come."""
    if x.known_at_imputed and x.known_at > held:
        return {"known_at": held, "known_at_imputed": False}
    return {"known_at": x.known_at, "known_at_imputed": x.known_at_imputed}


def _write_batch(s: Session, key: str, races: list[RaceRecord], identity: str) -> None:
    tracks = _unique(
        (
            {
                "provider": identity,
                "external_id": r.track_id,
                "name": r.track_name,
                "country": r.track_country,
                "anonymised": r.track_anonymised,
            }
            for r in races
        ),
        "external_id",
    )
    track_ids = dict(
        (ext, i) for i, ext in _upsert(s, Track, tracks, ["provider", "external_id"], (Track.id, Track.external_id))
    )
    horses = _unique(
        (
            {
                "provider": identity,
                "external_id": h.horse_id,
                "name": h.horse_name,
                "sire": h.sire,
                "dam": h.dam,
                "damsire": h.damsire,
            }
            for r in races
            for h in r.runners
        ),
        "external_id",
    )
    horse_ids = {
        ext: i for i, ext in _upsert(s, Horse, horses, ["provider", "external_id"], (Horse.id, Horse.external_id))
    }
    people = _unique(
        (
            {"provider": identity, "role": role, "external_id": pid, "name": name or pid}
            for r in races
            for h in r.runners
            for role, pid, name in (
                ("jockey", h.jockey_id, h.jockey_name),
                ("trainer", h.trainer_id, h.trainer_name),
                ("owner", h.owner_id, h.owner_name),
            )
            if pid
        ),
        "role",
        "external_id",
    )
    person_ids = {
        (role, ext): i
        for i, role, ext in (
            _upsert(
                s,
                Person,
                people,
                ["provider", "role", "external_id"],
                (Person.id, Person.role, Person.external_id),
            )
            if people
            else []
        )
    }

    meetings = _unique(
        ({"track_id": track_ids[r.track_id], "meeting_date": r.race_date, "weather": r.weather} for r in races),
        "track_id",
        "meeting_date",
    )
    meeting_ids = {
        (t, d): i
        for i, t, d in _upsert(
            s, Meeting, meetings, ["track_id", "meeting_date"], (Meeting.id, Meeting.track_id, Meeting.meeting_date)
        )
    }

    held = real_now()
    race_rows = [
        {
            "provider": key,
            "external_id": r.race_id,
            "track_id": track_ids[r.track_id],
            "meeting_id": meeting_ids[(track_ids[r.track_id], r.race_date)],
            "race_date": r.race_date,
            "race_number": r.race_number,
            "post_time": r.post_time,
            "timezone_uncertain": r.timezone_uncertain,
            "actual_start": r.actual_start,
            "breed": r.breed,
            "discipline": r.discipline,
            "coverage": r.coverage,
            "official_starters": r.official_starters,
            "surface": r.surface,
            "distance_yards": r.distance_yards,
            "going": r.going,
            "race_class": r.race_class,
            "class_level": r.class_level,
            "purse": r.purse,
            "first_prize": r.first_prize,
            "currency": r.currency,
            "claiming_price": r.claiming_price,
            "restrictions": r.restrictions,
            "pool_reach": r.pool_reach,
            "source_url": r.source_url,
            "status": r.status,
            **_known(r, held),
        }
        for r in races
    ]
    race_ids = {
        ext: i for i, ext in _upsert(s, Race, race_rows, ["provider", "external_id"], (Race.id, Race.external_id))
    }

    entry_rows = [
        {
            "race_id": race_ids[r.race_id],
            "horse_id": horse_ids[h.horse_id],
            "jockey_id": person_ids.get(("jockey", h.jockey_id)),
            "trainer_id": person_ids.get(("trainer", h.trainer_id)),
            "owner_id": person_ids.get(("owner", h.owner_id)),
            "program_number": h.program_number,
            "post_position": h.post_position,
            "age": h.age,
            "sex": h.sex,
            "weight_lbs": h.weight_lbs,
            "official_rating": h.official_rating,
            "body_weight_kg": h.body_weight_kg,
            "body_weight_change_kg": h.body_weight_change_kg,
            "own_distance_yards": h.own_distance_yards,
            "medication": h.medication,
            "equipment": h.equipment,
            "status": EntryStatus.SCRATCHED if h.scratched_at else EntryStatus.ENTERED,
            "scratched_at": h.scratched_at,
            **_known(h, held),
        }
        for r in races
        for h in r.runners
    ]
    _merge_with_stored(s, key, entry_rows)
    entry_ids = {
        (rid, hid): i
        for i, rid, hid in _upsert(
            s, Entry, entry_rows, ["race_id", "horse_id"], (Entry.id, Entry.race_id, Entry.horse_id)
        )
    }

    results, odds, pools, sectionals, payouts, ratings, totals = [], [], [], [], [], [], []
    for r in races:
        for h in r.runners:
            eid = entry_ids[(race_ids[r.race_id], horse_ids[h.horse_id])]
            if h.has_result and r.result_known_at:
                results.append(
                    {
                        "entry_id": eid,
                        "finish_position": h.finish_position,
                        "finish_time_s": h.finish_time_s,
                        "beaten_lengths": h.beaten_lengths,
                        "dead_heat": h.dead_heat,
                        "outcome": h.outcome,
                        "known_at": r.result_known_at,
                        "known_at_imputed": r.result_known_at_imputed,
                    }
                )
            odds.extend(
                {
                    "entry_id": eid,
                    "provider": key,
                    "kind": o.kind,
                    "decimal_odds": o.decimal_odds,
                    "captured_at": o.captured_at,
                    "captured_at_imputed": o.captured_at_imputed,
                }
                for o in h.odds
            )
            pools.extend(
                {
                    "entry_id": eid,
                    "provider": key,
                    "pool_type": p.pool_type,
                    "amount": p.amount,
                    "is_final": p.is_final,
                    "captured_at": p.captured_at,
                }
                for p in h.pools
            )
            sectionals.extend(
                {
                    "entry_id": eid,
                    "call_index": c.call_index,
                    "distance_yards": c.distance_yards,
                    "elapsed_s": c.elapsed_s,
                    "position": c.position,
                }
                for c in h.sectionals
            )
        payouts.extend(
            {
                "race_id": race_ids[r.race_id],
                "pool_type": p.pool_type,
                "combination": p.combination,
                "return_per_unit": p.return_per_unit,
                "known_at": p.known_at,
            }
            for p in r.payouts
        )
        rid = race_ids[r.race_id]
        totals.extend({"race_id": rid, "provider": key, **vars(t)} for t in r.pool_totals)
        ratings.extend(
            {
                "race_id": rid,
                "entry_id": entry_ids[(rid, horse_ids[x.horse_id])] if x.horse_id else None,
                "source": x.source,
                "metric": x.metric,
                "value": x.value,
                "published_before_race": x.published_before_race,
                "known_at": x.known_at,
                "known_at_imputed": x.known_at_imputed,
                "source_url": x.source_url,
                "notes": x.notes,
            }
            for x in r.ratings
        )
    if results:
        _upsert(s, Result, results, ["entry_id"])
    if odds:
        _upsert(s, OddsSnapshot, odds, ["entry_id", "kind", "captured_at", "provider"])
    if pools:
        _upsert(s, PoolSnapshot, pools, ["entry_id", "pool_type", "captured_at", "provider"])
    if sectionals:
        _upsert(s, Sectional, sectionals, ["entry_id", "call_index"])
    if payouts:
        # A corrected result can name a new winner, so the declared set replaces the old one.
        s.execute(delete(Payout).where(Payout.race_id.in_({p["race_id"] for p in payouts})))
        _upsert(s, Payout, payouts, ["race_id", "pool_type", "combination"])
    _upsert(s, PoolTotal, totals, ["race_id", "pool_name", "captured_at", "provider"])
    if ratings:
        _upsert(s, Rating, ratings, ["race_id", "entry_id", "source", "metric"])


def _merge_with_stored(s: Session, key: str, rows: list[dict]) -> None:
    """Record what changed on a card since we last saw it, before the upsert overwrites it.

    A feed that lags behind must not undo what we know: a scratch stands, and a blank never replaces a value.
    """
    race_ids = {r["race_id"] for r in rows}
    existing = {(e.race_id, e.horse_id): e for e in s.scalars(select(Entry).where(Entry.race_id.in_(race_ids)))}
    for r in rows:
        old = existing.get((r["race_id"], r["horse_id"]))
        if old is None:
            continue
        if r["scratched_at"] and old.status is not EntryStatus.SCRATCHED:
            s.add(
                EntryChange(
                    race_id=r["race_id"],
                    entry_id=old.id,
                    field="status",
                    old_value="entered",
                    new_value="scratched",
                    known_at=r["scratched_at"],
                    source=key,
                )
            )
        if old.status is EntryStatus.SCRATCHED and not r["scratched_at"]:
            r["status"], r["scratched_at"] = old.status, old.scratched_at
        for f in TRACKED_FIELDS:
            before, after = getattr(old, f), r[f]
            if after is None:
                r[f] = before
            elif before != after:
                s.add(
                    EntryChange(
                        race_id=r["race_id"],
                        entry_id=old.id,
                        field=f,
                        old_value=None if before is None else str(before),
                        new_value=str(after),
                        known_at=real_now(),
                        source=key,
                    )
                )
    s.flush()
    s.expire_all()  # the upsert below bypasses the identity map


def counts(s: Session) -> dict[str, int]:
    return {
        m.__tablename__: s.scalar(select(func.count()).select_from(m)) or 0
        for m in (Track, Race, Entry, Horse, Person, Result, OddsSnapshot, PoolSnapshot, Rating)
    }
