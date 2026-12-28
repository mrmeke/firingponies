"""Scheduled work. Each job is safe to repeat and records its outcome."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, timedelta

import redis
from sqlalchemy import select

from ..api.cache import client
from ..clock import is_replay, now, real_now
from ..config import get_settings
from ..db import session_scope
from ..ingest.backfill import mark
from ..ingest.quality import run_checks
from ..ingest.seed import REFERENCE
from ..ingest.service import _upsert, ingest_races, record_notes
from ..news.service import ingest_news
from ..orm import Checkpoint, JobRun, Track, WeatherForecast
from ..providers.base import NewsProvider, RaceProvider, WeatherProvider
from ..providers.http import PoliteClient
from ..providers.kra import KraClient, KraProvider
from ..providers.registry import ADAPTERS, describe_all, get_provider
from ..risk.ledger import settle_open_bets

log = logging.getLogger(__name__)


POLL = "poll"
KOREA_FROM = date(2024, 1, 1)
LONGEST = 3 * 3600  # seconds a lock can outlive a worker that died


def _updating() -> list[str]:
    """Active race sources that publish new races. Fixed archives are loaded once by hand."""
    return [k for k in _active(RaceProvider) if ADAPTERS[k].refresh_minutes is not None]


def _active(kind: type) -> list[str]:
    on = {p["key"] for p in describe_all() if p["active"]}
    return [k for k, cls in ADAPTERS.items() if k in on and issubclass(cls, kind)]


def ingest_cards() -> str:
    """Refresh cards, odds, scratches and results around now, each source at its own pace."""
    done = []
    for key in _updating():
        every = timedelta(minutes=ADAPTERS[key].refresh_minutes)
        with session_scope() as s:
            last = s.get(Checkpoint, (key, POLL))
            if last and real_now() - last.updated_at < every - timedelta(seconds=30):
                continue
            n = ingest_races(s, get_provider(key), now() - timedelta(days=2), now() + timedelta(days=7))
            mark(s, key, POLL, "done", n, None)
        done.append(f"{key}: {n} races")
    if not _updating():
        return "no race source that publishes updates is active"
    return "; ".join(done) or "nothing due"


def korea_history() -> str:
    """Fill in Korean months not yet held, and refresh the last two. Stops at the daily limit and resumes tomorrow."""
    if KraProvider.key not in _updating():
        return "skipped: the official Korean source is not switched on"
    from .kra import backfill, load_profiles

    client = KraClient(http=PoliteClient(min_interval=0.4, max_requests=1500))
    progress = backfill(client, KOREA_FROM)
    with session_scope() as s:
        last = s.get(Checkpoint, (KraProvider.key, "profiles"))
        if not progress.stopped and (last is None or real_now() - last.updated_at > timedelta(days=7)):
            mark(s, KraProvider.key, "profiles", "done", load_profiles(s, client), None)
    if progress.failed:
        raise RuntimeError(str(progress))
    return str(progress)


def rate_runs() -> str:
    from ..ratings.store import groups, rate

    with session_scope() as s:
        todo = [g for g in groups(s) if g[0] in _updating()]
    for g in todo:
        with session_scope() as s:
            rate(s, *g, at=real_now())
    return f"{len(todo)} kinds of racing rated" if todo else "no source that publishes updates is active"


def forecast_races() -> str:
    """Forecast every race with a known field in the next week, for each kind of racing that has been validated."""
    from ..ml.forecast import forecast, validated

    done = []
    with session_scope() as s:
        todo = [v for v in validated(s) if v[0] in _updating()]
    for v in todo:
        with session_scope() as s:
            run = forecast(s, *v)
            if run is not None:
                done.append(f"{run.name.split('/', 1)[1]}: {run.config['races']} races")
    return "; ".join(done) or "no race to forecast"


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


DAY = 86_400
# name: (function, seconds between runs)
JOBS: dict[str, tuple[Callable[[], str], int]] = {
    "ingest_cards": (ingest_cards, 300),
    "ingest_news": (ingest_news_feeds, 600),
    "ingest_weather": (ingest_weather, 3600),
    "settle": (settle, 60),
    "quality": (quality, 3600),
    "korea_history": (korea_history, DAY),
    "ratings": (rate_runs, DAY),
    "forecast": (forecast_races, 3 * 3600),
}


def run_job(name: str) -> str:
    """Run one job under a lock, so a second worker cannot run it at the same time."""
    fn, every = JOBS[name]
    lock = client().lock(f"fp:lock:{name}", timeout=min(max(every, 900), LONGEST), blocking=False)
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
            seconds = round((row.finished_at - row.started_at).total_seconds(), 1)
        log.info("job finished", extra={"job": name, "status": status, "detail": detail, "seconds": seconds})
        return f"{status}: {detail}"
    finally:
        try:
            lock.release()
        except redis.RedisError:
            log.warning("%s lock expired before release", name)


def start() -> None:
    from apscheduler.schedulers.blocking import BlockingScheduler

    from ..logs import setup

    setup()
    log.info("worker started", extra={"sources": get_settings().enabled})
    scheduler = BlockingScheduler(timezone="UTC")
    # Heavy work waits, so that a fresh start first fetches today's cards and only then rates and forecasts them.
    wait = {"korea_history": 2, "ratings": 20, "forecast": 30}
    for name, (_, every) in JOBS.items():
        first = real_now() + timedelta(minutes=wait.get(name, 0))
        scheduler.add_job(
            run_job, "interval", args=[name], seconds=every, next_run_time=first, max_instances=1, coalesce=True
        )
    scheduler.start()
