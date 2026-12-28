"""HTTP for API sources: paced, retried with backoff, and unable to leak a key into a log or an error."""

from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Callable

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}
_SECRET = re.compile(r"((?:service_?key|api_?key|app_?key|token|password)=)[^&\s'\"]+", re.I)


def redact(text: str) -> str:
    return _SECRET.sub(r"\1***", text)


class QuotaExhausted(RuntimeError):
    """The source's allowance is used up. Stop, keep what is done, and resume later."""


class SourceError(RuntimeError):
    """The source refused or sent something unusable. Retrying will not help."""


class PoliteClient:
    def __init__(
        self,
        min_interval: float = 0.5,
        max_requests: int | None = None,
        attempts: int = 5,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.min_interval, self.max_requests, self.attempts = min_interval, max_requests, attempts
        self.client = client or httpx.Client(headers={"User-Agent": get_settings().http_user_agent}, timeout=45)
        self.sleep, self.monotonic = sleep, monotonic
        self.requests = 0
        self._last: float | None = None

    def get(self, url: str, params: dict | None = None, accept_errors: bool = False) -> httpx.Response:
        """``accept_errors`` returns a refusal that came with an explanation, so the caller can read it."""
        for attempt in range(1, self.attempts + 1):
            if self.max_requests is not None and self.requests >= self.max_requests:
                raise QuotaExhausted(f"stopped after {self.requests} requests, the limit set for this run")
            self._pace()
            self.requests += 1
            wait, problem = None, ""
            try:
                r = self.client.get(url, params=params)
            except httpx.TransportError as exc:
                problem = type(exc).__name__
            else:
                explained = accept_errors and r.is_client_error and bool(r.content)
                if r.status_code not in RETRY_STATUS or explained:
                    if r.is_error and not explained:
                        raise SourceError(redact(f"HTTP {r.status_code} from {r.url}"))
                    return r
                problem, wait = f"HTTP {r.status_code}", self._retry_after(r)
            if attempt == self.attempts:
                raise SourceError(redact(f"{problem} from {url} after {attempt} attempts"))
            delay = wait if wait is not None else 2**attempt * random.uniform(0.5, 1.0)
            log.warning("%s, retry %d of %d in %.1fs", problem, attempt, self.attempts - 1, delay)
            self.sleep(delay)
        raise AssertionError("unreachable")

    def _pace(self) -> None:
        t = self.monotonic()
        if self._last is not None and (gap := self.min_interval - (t - self._last)) > 0:
            self.sleep(gap)
            t = self.monotonic()
        self._last = t

    @staticmethod
    def _retry_after(r: httpx.Response) -> float | None:
        value = r.headers.get("Retry-After", "")
        return min(float(value), 300.0) if value.isdigit() else None
