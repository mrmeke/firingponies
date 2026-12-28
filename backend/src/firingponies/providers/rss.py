"""RSS/Atom news. Stores headline, short summary, link and time only, never article bodies."""

from __future__ import annotations

import calendar
import html
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from urllib.parse import urlparse

import feedparser
import httpx

from ..config import get_settings
from .base import Capability, Licence, LicenceStatus, NewsProvider, NewsRecord

SUMMARY_LIMIT = 400


def _clean(text: str | None) -> str | None:
    if not text:
        return None
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= SUMMARY_LIMIT else text[: SUMMARY_LIMIT - 1].rstrip() + "…"


def parse_feed(payload: bytes, feed_url: str, official: bool) -> Iterable[NewsRecord]:
    feed = feedparser.parse(payload)
    source = _clean(feed.feed.get("title")) or urlparse(feed_url).netloc
    for e in feed.entries:
        link = e.get("link", "")
        if urlparse(link).scheme not in {"http", "https"} or not e.get("title"):
            continue
        stamp = e.get("published_parsed") or e.get("updated_parsed")
        yield NewsRecord(
            url=link,
            source=source[:120],
            source_is_official=official,
            title=_clean(e["title"]),
            summary=_clean(e.get("summary")),
            published_at=datetime.fromtimestamp(calendar.timegm(stamp), UTC) if stamp else None,
        )


class RssProvider(NewsProvider):
    key = "rss"
    name = "RSS news feeds you configure"
    capabilities = frozenset({Capability.NEWS})
    licence = Licence(
        status=LicenceStatus.CAUTION,
        summary="Each publisher sets its own terms. Acknowledge after reading them for the feeds you add.",
    )

    def __init__(self, client: httpx.Client | None = None) -> None:
        super().__init__()
        self.client = client or httpx.Client(
            headers={"User-Agent": get_settings().http_user_agent}, timeout=20, follow_redirects=True
        )

    def fetch_news(self) -> Iterable[NewsRecord]:
        for spec in get_settings().feeds:
            official = spec.startswith("official|")
            url = spec.removeprefix("official|")
            try:
                payload = self.client.get(url).raise_for_status().content
            except httpx.HTTPError as exc:
                self.note("feed_unreachable", "warning", f"{url}: {type(exc).__name__}")
                continue
            self.documents.append((url, payload))
            yield from parse_feed(payload, url, official)
