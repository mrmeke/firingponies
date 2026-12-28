from contextlib import contextmanager

import pytest
import redis
from sqlalchemy import select

from firingponies.orm import JobRun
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
    assert run("ingest_cards") == "ok: no race provider is active"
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
