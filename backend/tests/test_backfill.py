from contextlib import contextmanager

import httpx
import pytest
from sqlalchemy import select

from firingponies.ingest import backfill
from firingponies.orm import Checkpoint
from firingponies.providers.http import PoliteClient, QuotaExhausted, SourceError, redact


def client(*replies, **kw):
    """A client that gives scripted replies on a fake clock, and records every wait."""
    script, waits, clock = iter(replies), [], [0.0]

    def handler(request):
        r = next(script)
        if isinstance(r, Exception):
            raise r
        return r

    def sleep(seconds):
        waits.append(seconds)
        clock[0] += seconds

    c = PoliteClient(
        client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=sleep, monotonic=lambda: clock[0], **kw
    )
    return c, waits


OK, BUSY = httpx.Response(200, text="ok"), httpx.Response(503)


def test_retries_back_off_and_then_succeed():
    c, waits = client(BUSY, httpx.ConnectError("x"), BUSY, OK, min_interval=0)
    assert c.get("https://example.org").text == "ok"
    assert c.requests == 4 and len(waits) == 3
    assert waits[0] <= 2 and waits[2] >= 4  # each wait can be longer than the last


def test_the_source_may_say_how_long_to_wait():
    c, waits = client(httpx.Response(429, headers={"Retry-After": "7"}), OK, min_interval=0)
    c.get("https://example.org")
    assert waits == [7]


def test_gives_up_and_does_not_retry_a_refusal():
    c, _ = client(*[BUSY] * 3, attempts=3, min_interval=0)
    with pytest.raises(SourceError, match="after 3 attempts"):
        c.get("https://example.org")
    c, _ = client(httpx.Response(403), min_interval=0)
    with pytest.raises(SourceError, match="403"):
        c.get("https://example.org")
    assert c.requests == 1


def test_requests_are_spaced_out_and_capped():
    c, waits = client(OK, OK, OK, min_interval=2, max_requests=2)
    c.get("https://example.org")
    c.get("https://example.org")
    assert waits == [2]
    with pytest.raises(QuotaExhausted):
        c.get("https://example.org")


def test_keys_never_appear_in_errors():
    c, _ = client(httpx.Response(401), min_interval=0)
    with pytest.raises(SourceError) as e:
        c.get("https://example.org/a", {"serviceKey": "SECRET", "meet": 1})
    assert "SECRET" not in str(e.value) and "meet=1" in str(e.value)
    assert redact("x?ServiceKey=abc%3D&y=1") == "x?ServiceKey=***&y=1"


@pytest.fixture
def scope(s):
    @contextmanager
    def _scope():
        with s.begin_nested():
            yield s

    return _scope


def test_a_backfill_resumes_and_repeats_only_what_failed(s, scope):
    calls, broken = [], {"b"}

    def work(_, p):
        calls.append(p)
        if p in broken:
            raise SourceError("bad day")
        return 0 if p == "c" else 3

    first = backfill.run("x", "abcd", work, scope=scope)
    assert (first.done, first.records, first.failed) == (3, 6, ["b"])
    broken.clear()
    calls.clear()
    second = backfill.run("x", "abcd", work, redo=lambda p: p == "d", scope=scope)
    assert calls == ["b", "d"] and second.skipped == 2
    rows = {c.partition: (c.status, c.attempts) for c in s.scalars(select(Checkpoint))}
    assert rows == {"a": ("done", 1), "b": ("done", 2), "c": ("empty", 1), "d": ("done", 2)}


def test_a_backfill_stops_cleanly_at_the_quota_or_when_everything_fails(s, scope):
    def quota(_, p):
        if p == "b":
            raise QuotaExhausted("limit")
        return 1

    p = backfill.run("x", "abc", quota, scope=scope)
    assert p.done == 1 and "Run again to resume" in str(p)

    def down(_, p):
        raise SourceError("down")

    assert len(backfill.run("y", "abcdefgh", down, give_up_after=3, scope=scope).failed) == 3
