"""Small Redis cache. If Redis is down the API still works, only slower."""

from __future__ import annotations

import functools
import json
import logging

import redis

from ..config import get_settings

log = logging.getLogger(__name__)
PREFIX = "fp:cache:"


@functools.lru_cache
def client() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)


def cached(key: str, seconds: int, compute):
    """Return the cached JSON for ``key``, computing and storing it on a miss."""
    try:
        if (hit := client().get(PREFIX + key)) is not None:
            return json.loads(hit)
    except redis.RedisError as exc:
        log.warning("cache unavailable: %s", exc)
        return compute()
    value = compute()
    try:
        client().setex(PREFIX + key, seconds, json.dumps(value, default=str))
    except redis.RedisError as exc:
        log.warning("cache write failed: %s", exc)
    return value


def clear() -> None:
    try:
        for k in client().scan_iter(PREFIX + "*"):
            client().delete(k)
    except redis.RedisError as exc:
        log.warning("cache clear failed: %s", exc)


def alive() -> bool:
    try:
        return bool(client().ping())
    except redis.RedisError:
        return False
