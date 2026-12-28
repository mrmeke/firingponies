"""The only place the application asks what time it is.

Replay mode pins the clock to a historical moment, so real past cards can drive the dashboard and
paper ledger. Audit timestamps always use real time, never the replay clock.
"""

from __future__ import annotations

from datetime import UTC, datetime

from .config import get_settings


def real_now() -> datetime:
    return datetime.now(UTC)


def is_replay() -> bool:
    return get_settings().replay_at is not None


def now() -> datetime:
    at = get_settings().replay_at
    if at is None:
        return real_now()
    return at if at.tzinfo else at.replace(tzinfo=UTC)
