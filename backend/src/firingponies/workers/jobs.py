"""Scheduled work. Each job is safe to repeat and records its outcome."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

import redis
from sqlalchemy import select

from ..api.cache import client
from ..clock import is_replay, now, real_now
from ..config import get_settings
from ..db import session_scope
from ..ingest.quality import run_checks
from ..ingest.seed import REFERENCE
from ..ingest.service import _upsert, ingest_races, record_notes
from ..news.service import ingest_news
from ..orm import JobRun, Track, WeatherForecast
from ..providers.base import NewsProvider, RaceProvider, WeatherProvider
from ..providers.registry import ADAPTERS, describe_all, get_provider
from ..risk.ledger import settle_open_bets

log = logging.getLogger(__name__)


def _active(kind: type) -> list[str]:
    on = {p["key"] for p in describe_all() if p["active"]}
    return [k for k, cls in ADAPTERS.items() if k in on and issubclass(cls, kind)]


def ingest_cards() -> str:
    """Refresh cards, odds, scratches and results around now."""
    done = []
    for key in _active(RaceProvider):
        with session_scope() as s:
            n = ingest_races(s, get_provider(key), now() - timedelta(days=2), now() + timedelta(days=7))
        done.append(f"{key}: {n} races")
    return "; ".join(done) or "no race provider is active"


def ingest_news_feeds() -> str:
    done = []
    for key in _active(NewsProvider):
        with session_scope() as s:
            done.append(f"{key}: {ingest_news(s, get_provider(key))} new items")
    return "; ".join(done) or "no news provider is active"


def ingest_weather() -> str:
    if is_replay():
        return "skipped: today's forecast does not belong to a replayed card"
    done = 0
    for key in _active(WeatherProvider):
        provider = get_provider(key)
        with session_scope() as s:
            tracks = s.scalars(select(Track).where(Track.provider == REFERENCE, Track.latitude.is_not(None))).all()
            for t in tracks:
                try:
                    rows = [{"track_id": t.id, **vars(f)} for f in provider.fetch_forecast(t.latitude, t.longitude)]
                except Exception as exc:  # one track failing must not stop the others
                    provider.note("forecast_unavailable", "warning", f"{t.name}: {type(exc).__name__}")
                    continue
                _upsert(s, WeatherForecast, rows, ["track_id", "valid_from", "issued_at"])
                done += 1
            record_notes(s, provider)
    return f"{done} tracks updated"


def settle() -> str:
    with session_scope() as s:
        return f"{settle_open_bets(s)} bets settled"


def quality() -> str:
    with session_scope() as s:
        return str(run_checks(s))


# name: (function, seconds between runs)
JOBS: dict[str, tuple[Callable[[], str], int]] = {
    "ingest_cards": (ingest_cards, 300),
    "ingest_news": (ingest_news_feeds, 600),
    "ingest_weather": (ingest_weather, 3600),
    "settle": (settle, 60),
    "quality": (quality, 900),
}


def run_job(name: str) -> str:
    """Run one job under a lock, so a second worker cannot run it at the same time."""
    fn, every = JOBS[name]
    lock = client().lock(f"fp:lock:{name}", timeout=max(every, 900), blocking=False)
    try:
        if not lock.acquire():
            return "skipped: already running"
    except redis.RedisError as exc:
        # Without the lock two workers could overlap, so wait for Redis rather than risk it.
        log.error("%s not run, lock unavailable: %s", name, exc)
        return "skipped: redis unavailable"
    try:
        with session_scope() as s:
            row = JobRun(job=name, started_at=real_now(), status="running")
            s.add(row)
            s.flush()
            run_id = row.id
        try:
            status, detail = "ok", fn()
        except Exception as exc:
            log.exception("%s failed", name)
            status, detail = "failed", f"{type(exc).__name__}: {exc}"[:2000]
        with session_scope() as s:
            row = s.get(JobRun, run_id)
            row.status, row.detail, row.finished_at = status, detail, real_now()
        return f"{status}: {detail}"
    finally:
        try:
            lock.release()
        except redis.RedisError:
            log.warning("%s lock expired before release", name)


def start() -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.info("enabled providers: %s", get_settings().enabled or "none")
    scheduler = BlockingScheduler(timezone="UTC")
    for name, (_, every) in JOBS.items():
        scheduler.add_job(
            run_job, "interval", args=[name], seconds=every, next_run_time=real_now(), max_instances=1, coalesce=True
        )
    scheduler.start()
