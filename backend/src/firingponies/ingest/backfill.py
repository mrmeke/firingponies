"""Run a long download in slices, remembering which are finished."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..clock import real_now
from ..db import session_scope
from ..orm import Checkpoint
from ..providers.http import QuotaExhausted, SourceError, redact

log = logging.getLogger(__name__)


@dataclass
class Progress:
    done: int = 0
    skipped: int = 0
    failed: list[str] = field(default_factory=list)
    records: int = 0
    stopped: str | None = None

    def __str__(self) -> str:
        text = f"{self.done} slices finished ({self.records} records), {self.skipped} already done"
        if self.failed:
            text += f", {len(self.failed)} failed: {', '.join(self.failed[:5])}"
        return text + (f". Stopped early: {self.stopped}. Run again to resume." if self.stopped else "")


def _mark(s, provider: str, partition: str, status: str, records: int, detail: str | None) -> None:
    row = {
        "provider": provider, "partition": partition, "status": status, "records": records,
        "attempts": 1, "detail": detail, "updated_at": real_now(),
    }  # fmt: skip
    stmt = insert(Checkpoint).values(row)
    s.execute(
        stmt.on_conflict_do_update(
            index_elements=["provider", "partition"],
            set_={**{k: stmt.excluded[k] for k in ("status", "records", "detail", "updated_at")},
                  "attempts": Checkpoint.attempts + 1},
        )
    )  # fmt: skip


def run(
    provider: str,
    partitions: Iterable[str],
    work: Callable[[object, str], int],
    redo: Callable[[str], bool] = lambda p: False,
    give_up_after: int = 5,
    scope=session_scope,
) -> Progress:
    """Call ``work(session, partition)`` for each unfinished slice, one transaction each.

    A slice and its checkpoint commit together, so a crash can never mark unsaved data as done.
    ``redo`` names slices to fetch again even if finished, such as the current month.
    """
    with scope() as s:
        finished = set(
            s.scalars(
                select(Checkpoint.partition).where(
                    Checkpoint.provider == provider, Checkpoint.status.in_(["done", "empty"])
                )
            )
        )
    out, in_a_row = Progress(), 0
    for p in partitions:
        if p in finished and not redo(p):
            out.skipped += 1
            continue
        try:
            with scope() as s:
                n = work(s, p)
                _mark(s, provider, p, "done" if n else "empty", n, None)
        except QuotaExhausted as exc:
            out.stopped = str(exc)
            break
        except (SourceError, ValueError, KeyError) as exc:
            detail = redact(f"{type(exc).__name__}: {exc}")[:1000]
            log.error("%s %s failed: %s", provider, p, detail)
            with scope() as s:
                _mark(s, provider, p, "failed", 0, detail)
            out.failed.append(p)
            in_a_row += 1
            if in_a_row >= give_up_after:
                out.stopped = f"{in_a_row} slices failed in a row, last error: {detail}"
                break
            continue
        in_a_row = 0
        out.done += 1
        out.records += n
    return out
