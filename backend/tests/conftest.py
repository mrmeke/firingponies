"""Database tests run inside a transaction that is always rolled back.

They need a migrated PostgreSQL database, named by ``FP_TEST_DATABASE_URL``. Without one they are skipped,
except in CI, where a missing database is an error.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from firingponies.config import get_settings
from firingponies.ingest.service import ingest_races
from firingponies.orm import Coverage, Discipline, OddsKind, PoolType, RaceStatus
from firingponies.providers.base import (
    OddsRecord,
    PayoutRecord,
    PoolRecord,
    RaceProvider,
    RaceRecord,
    RunnerRecord,
)

URL = os.environ.get("FP_TEST_DATABASE_URL", "postgresql+psycopg://fp:fp@localhost:5432/fp_test")
POST = datetime(2030, 5, 1, 20, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def clean_settings(monkeypatch, tmp_path):
    """No test may read the developer's .env or shell settings, or write to the real data folder."""
    for k in list(os.environ):
        if k.startswith("FP_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("FP_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setitem(type(get_settings()).model_config, "env_file", None)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def configure(monkeypatch):
    """Set FP_ variables for one test: configure(replay_at="2030-05-01T19:00Z")."""

    def _set(**values):
        for k, v in values.items():
            monkeypatch.setenv(f"FP_{k.upper()}", str(v))
        get_settings.cache_clear()

    return _set


@pytest.fixture(scope="session")
def engine():
    e = create_engine(URL)
    try:
        with e.connect() as c:
            c.execute(text("SELECT 1 FROM ratings LIMIT 1"))
    except OperationalError:
        if os.environ.get("CI"):
            raise
        pytest.skip("no test database")
    yield e
    e.dispose()


@pytest.fixture
def s(engine):
    with engine.connect() as c:
        outer = c.begin()
        session = Session(c, join_transaction_mode="create_savepoint", expire_on_commit=False)
        yield session
        session.close()
        outer.rollback()


class Card(RaceProvider):
    """Hands over whatever records a test gives it."""

    key = "test"
    name = "Test card"

    def __init__(self, *races: RaceRecord) -> None:
        super().__init__()
        self.races = races

    def fetch_races(self, since=None, until=None):
        yield from self.races


NAMES = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel"]


def make_race(
    race_id="R1",
    post=POST,
    finish=None,
    lines=(3.0, 4.0, 5.0, 6.0, 8.0, 12.0, 15.0, 20.0),
    pools=None,
    payouts=None,
    n=8,
    **runner_changes,
) -> RaceRecord:
    """An eight-runner race. ``finish`` lists finishing positions; ``runner_changes`` maps a name to field changes."""
    early = post - timedelta(days=1)
    runners = []
    for i, name in enumerate(NAMES[:n]):
        r = RunnerRecord(
            horse_id=name.lower(),
            horse_name=name,
            known_at=early,
            program_number=str(i + 1),
            post_position=i + 1,
            jockey_id=f"j{i}",
            jockey_name=f"Jockey {i}",
            odds=[OddsRecord(OddsKind.MORNING_LINE, lines[i], early)],
            has_result=finish is not None,
            finish_position=finish[i] if finish else None,
        )
        if pools:
            r.pools = [PoolRecord(PoolType(k), v[i], True, post) for k, v in pools.items()]
        for k, v in runner_changes.get(name, {}).items():
            setattr(r, k, v)
        runners.append(r)
    return RaceRecord(
        race_id=race_id,
        track_id="T1",
        track_name="Test Park",
        race_date=post.date(),
        post_time=post,
        breed="thoroughbred",
        discipline=Discipline.THOROUGHBRED,
        coverage=Coverage.COMPLETE,
        known_at=early,
        runners=runners,
        race_number=1,
        surface="dirt",
        distance_yards=1320,
        status=RaceStatus.OFFICIAL if finish else RaceStatus.SCHEDULED,
        result_known_at=post + timedelta(minutes=15) if finish else None,
        payouts=[PayoutRecord(PoolType(p), num, ret, post + timedelta(minutes=15)) for p, num, ret in payouts or []],
    )


@pytest.fixture
def load(s):
    """Ingest races and return entry ids by horse name for the last one."""

    def _load(*races: RaceRecord) -> dict[str, int]:
        ingest_races(s, Card(*races))
        rows = s.execute(
            text(
                "SELECT h.name, e.id FROM entries e JOIN horses h ON h.id = e.horse_id JOIN races r ON r.id = e.race_id"
                " WHERE r.provider = 'test' AND r.external_id = :r"
            ),
            {"r": races[-1].race_id},
        )
        return dict(rows.all())

    return _load
