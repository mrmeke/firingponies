"""Store news, link claims to horses, and flag claims that contradict each other."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import real_now
from ..ingest.service import record_documents, record_notes
from ..orm import Horse, NewsClaim, NewsItem
from ..providers.base import NewsProvider
from .extract import extract, normalise

CONFLICT_WINDOW = timedelta(days=5)


def ingest_news(s: Session, provider: NewsProvider) -> int:
    new = 0
    seen: set[str] = set()
    for rec in provider.fetch_news():
        if rec.url in seen or s.scalar(select(NewsItem.id).where(NewsItem.url == rec.url)):
            continue
        seen.add(rec.url)
        item = NewsItem(
            url=rec.url,
            source=rec.source,
            source_is_official=rec.source_is_official,
            title=rec.title,
            summary=rec.summary,
            published_at=rec.published_at,
            fetched_at=real_now(),
        )
        for c in extract(rec.title, rec.summary, rec.source_is_official):
            item.claims.append(
                NewsClaim(
                    category=c.category,
                    subject=c.subject,
                    horse_id=_match_horse(s, c.subject),
                    polarity=c.polarity,
                    verification=c.verification,
                    evidence=c.evidence,
                    conflicts_with=[],
                )
            )
        s.add(item)
        new += 1
    s.flush()
    flag_conflicts(s)
    record_documents(s, provider)
    record_notes(s, provider)
    return new


def _match_horse(s: Session, subject: str | None) -> int | None:
    """Link only on an exact, unique name. Horses share names, so ambiguity stays unlinked."""
    if not subject:
        return None
    ids = list(s.scalars(select(Horse.id).where(func.lower(Horse.name) == subject.lower()).limit(2)))
    return ids[0] if len(ids) == 1 else None


def flag_conflicts(s: Session) -> int:
    """Mark claims about the same subject and topic that assert opposite things around the same time."""
    groups: dict[tuple, list[tuple[NewsClaim, NewsItem]]] = defaultdict(list)
    q = select(NewsClaim, NewsItem).join(NewsItem).where(NewsClaim.subject.is_not(None))
    for claim, item in s.execute(q):
        groups[(claim.category, normalise(claim.subject))].append((claim, item))
    conflicts = 0
    for members in groups.values():
        for claim, item in members:
            when = item.published_at or item.fetched_at
            against = sorted(
                c.id
                for c, i in members
                if c.polarity != claim.polarity and abs((i.published_at or i.fetched_at) - when) <= CONFLICT_WINDOW
            )
            if against != claim.conflicts_with:
                claim.conflicts_with = against
            conflicts += bool(against)
    s.flush()
    return conflicts
