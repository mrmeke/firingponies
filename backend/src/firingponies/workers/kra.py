"""Korean downloads: monthly slices, horse profiles, and a check against KRA's other result services."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import real_now
from ..ingest.backfill import Progress, run
from ..ingest.service import _upsert, ingest_races
from ..orm import DataQualityIssue, Entry, Horse, OddsKind, OddsSnapshot, Race, Result, Track
from ..providers.kra import KraClient, KraProvider, cross_check_rows, horse_profiles, months
from ..providers.kra_format import KST


def load_month(s: Session, client: KraClient, part: str, extras: bool = True) -> int:
    """``part`` is 'YYYYMM:meet'."""
    month, meet = part.split(":")
    y, m = int(month[:4]), int(month[4:])
    start = datetime(y, m, 1, tzinfo=KST)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=KST)
    return ingest_races(s, KraProvider(client, meets=[int(meet)], extras=extras), start, end)


def backfill(
    client: KraClient,
    first: date,
    last: date | None = None,
    meets: Iterable[int] = (1, 2, 3, 4),
    extras: bool = True,
) -> Progress:
    """Month by month, newest first, so a run cut short by the daily limit still leaves the most useful months."""
    today = real_now().astimezone(KST).date()
    slices = [f"{m}:{x}" for m in reversed(months(first, last or today)) for x in meets]
    recent = months((today.replace(day=1) - timedelta(days=1)).replace(day=1), today)
    return run(KraProvider.key, slices, lambda s, p: load_month(s, client, p, extras), redo=lambda p: p[:6] in recent)


def load_profiles(s: Session, client: KraClient) -> int:
    rows = {r["external_id"]: r for meet in (1, 2, 3) for r in horse_profiles(client, meet)}
    _upsert(s, Horse, list(rows.values()), ["provider", "external_id"])
    return len(rows)


def cross_check(s: Session, client: KraClient, meet: int, day: date) -> list[str]:
    """Report every disagreement in position, time or win odds. Stored data is never changed here."""
    odds = select(OddsSnapshot.decimal_odds).where(
        OddsSnapshot.entry_id == Entry.id, OddsSnapshot.kind == OddsKind.FINAL
    )
    q = (
        select(
            Race.race_number, Horse.external_id, Result.finish_position, Result.finish_time_s,
            odds.order_by(OddsSnapshot.captured_at.desc()).limit(1).scalar_subquery(),
        )
        .join(Entry, Entry.race_id == Race.id).join(Horse, Horse.id == Entry.horse_id)
        .join(Result, Result.entry_id == Entry.id).join(Track, Track.id == Race.track_id)
        .where(Race.provider == KraProvider.key, Race.race_date == day, Track.external_id == str(meet))
    )  # fmt: skip
    ours = {(no, horse): (pos, t, o) for no, horse, pos, t, o in s.execute(q)}
    lines = []
    for service, rows in cross_check_rows(client, meet, day).items():
        seen = {(no, h): (pos if pos and pos <= 90 else None, t, o) for no, h, pos, t, o in rows}
        shared = ours.keys() & seen.keys()
        bad = []
        for k in shared:
            for name, a, b in zip(("position", "time", "win odds"), ours[k], seen[k], strict=True):
                if a is not None and b is not None and abs(a - b) > 0.051:
                    bad.append(f"race {k[0]} horse {k[1]}: {name} {a} here, {b} there")
        only = len(ours.keys() - seen.keys())
        lines.append(f"{service}: {len(shared)} runners compared, {len(bad)} differences, {only} missing there")
        lines.extend(bad[:20])
        if bad:
            s.add(
                DataQualityIssue(
                    check_name="sources_disagree", provider=KraProvider.key, severity="warning",
                    affected=len(bad), detail=f"KRA '{service}' service, {day}: {bad[0]}", detected_at=real_now(),
                )
            )  # fmt: skip
    return lines
