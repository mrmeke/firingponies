from contextlib import contextmanager
from datetime import timedelta

import pytest
import redis
from sqlalchemy import select

from firingponies.orm import JobRun
from firingponies.providers.base import Licence, LicenceStatus, RaceProvider
from firingponies.workers import jobs


class FakeLock:
    def __init__(self, held=False, down=False):
        self.held, self.down, self.released = held, down, False

    def acquire(self):
        if self.down:
            raise redis.ConnectionError("down")
        return not self.held

    def release(self):
        self.released = True


@pytest.fixture
def run(s, monkeypatch):
    @contextmanager
    def scope():
        yield s
        s.flush()

    monkeypatch.setattr(jobs, "session_scope", scope)

    def _run(name, lock=None):
        lock = lock or FakeLock()
        monkeypatch.setattr(jobs, "client", lambda: type("C", (), {"lock": lambda *a, **k: lock})())
        return jobs.run_job(name)

    return _run


def test_jobs_say_plainly_when_no_provider_is_active(run, s):
    assert run("ingest_cards") == "ok: no race source that publishes updates is active"
    assert run("ingest_news") == "ok: no news provider is active"
    assert s.scalars(select(JobRun.status)).all() == ["ok", "ok"]


def test_a_failure_is_recorded_and_the_lock_released(run, s, monkeypatch):
    def boom():
        raise RuntimeError("feed changed shape")

    monkeypatch.setitem(jobs.JOBS, "settle", (boom, 60))
    lock = FakeLock()
    assert run("settle", lock) == "failed: RuntimeError: feed changed shape"
    row = s.scalars(select(JobRun)).one()
    assert row.status == "failed" and row.finished_at and lock.released


def test_no_overlap_and_no_running_without_a_lock(run, s):
    assert run("settle", FakeLock(held=True)) == "skipped: already running"
    assert run("settle", FakeLock(down=True)) == "skipped: redis unavailable"
    assert not s.scalars(select(JobRun)).all()


def test_todays_forecast_is_not_attached_to_a_replayed_card(run, configure):
    configure(replay_at="2019-03-20T18:00:00+00:00")
    assert "skipped" in run("ingest_weather")


class Feed(RaceProvider):
    key, name, capabilities, refresh_minutes = "feed", "Feed", frozenset(), 30
    licence = Licence(LicenceStatus.ALLOWED, "")
    asked = 0

    def fetch_races(self, since=None, until=None):
        Feed.asked += 1
        return []


def test_a_source_is_asked_only_as_often_as_it_allows_and_archives_never(run, monkeypatch):
    class Archive(Feed):
        key, refresh_minutes = "archive", None

    monkeypatch.setattr(jobs, "ADAPTERS", {"feed": Feed, "archive": Archive})
    monkeypatch.setattr(jobs, "describe_all", lambda: [{"key": k, "active": True} for k in ("feed", "archive")])
    monkeypatch.setattr(jobs, "get_provider", lambda key: jobs.ADAPTERS[key]())
    assert run("ingest_cards") == "ok: feed: 0 races"
    assert run("ingest_cards") == "ok: nothing due"
    later = jobs.real_now() + timedelta(minutes=31)
    monkeypatch.setattr(jobs, "real_now", lambda: later)
    assert run("ingest_cards") == "ok: feed: 0 races"
    assert Feed.asked == 2


def test_daily_work_says_when_there_is_nothing_to_do(run):
    assert run("korea_history") == "ok: skipped: the official Korean source is not switched on"
    assert run("ratings") == "ok: no source that publishes updates is active"
    assert run("forecast") == "ok: no race to forecast"
