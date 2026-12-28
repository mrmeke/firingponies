"""Append-only, hash-chained audit log.

Each row's hash covers its content and the previous row's hash, so editing or removing a row breaks
every hash after it. A database trigger also refuses changes. Neither stops someone with superuser
access from rebuilding the whole chain; export the latest hash elsewhere if that matters to you.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..clock import real_now
from ..orm import AuditLog

GENESIS = "0" * 64
_LOCK = 0x46_50_41_55  # advisory lock id


def _digest(seq: int, at: datetime, actor: str, action: str, payload: dict, prev: str) -> str:
    body = json.dumps(
        [seq, at.astimezone(UTC).isoformat(), actor, action, payload, prev],
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode()).hexdigest()


def write(s: Session, actor: str, action: str, payload: dict) -> AuditLog:
    """Append one record in the caller's transaction, so the action and its record commit together."""
    s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
    last = s.scalars(select(AuditLog).order_by(AuditLog.seq.desc()).limit(1)).first()
    seq, prev = (last.seq + 1, last.hash) if last else (1, GENESIS)
    # Round-trip through JSON so the stored and hashed payloads are identical.
    payload = json.loads(json.dumps(payload, default=str, sort_keys=True))
    at = real_now()
    row = AuditLog(
        seq=seq,
        at=at,
        actor=actor,
        action=action,
        payload=payload,
        prev_hash=prev,
        hash=_digest(seq, at, actor, action, payload, prev),
    )
    s.add(row)
    s.flush()
    return row


def verify(s: Session) -> tuple[bool, int | None]:
    """Return (intact, first broken sequence number)."""
    prev, expected = GENESIS, 1
    for r in s.scalars(select(AuditLog).order_by(AuditLog.seq)):
        if r.seq != expected or r.prev_hash != prev:
            return False, expected
        if r.hash != _digest(r.seq, r.at, r.actor, r.action, r.payload, r.prev_hash):
            return False, r.seq
        prev, expected = r.hash, expected + 1
    return True, None
