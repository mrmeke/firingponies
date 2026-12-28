"""Official Korea Racing Authority open data, from https://www.data.go.kr (provider B551015).

Needs a free key in the ``KRA_API_KEY`` environment variable. docs/10-korea.md has the registration steps.

There is no authorised live odds feed here. Every price these services return is a confirmed dividend,
published after the race. They are stored as final odds and never as something that could have been bet at.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import unquote

import httpx
from defusedxml import ElementTree

from ..config import get_settings
from .base import Capability, Licence, LicenceStatus, RaceProvider, RaceRecord
from .http import PoliteClient, QuotaExhausted, SourceError
from .kra_format import KST, build_races, clean_name, code

BASE = "https://apis.data.go.kr/B551015/"
PORTAL = "https://www.data.go.kr/data/{}/openapi.do"
PAGE_SIZE = 500


@dataclass(frozen=True)
class Operation:
    dataset: int  # number on data.go.kr
    path: str
    title: str
    required: tuple[str, ...]  # fields every row must have; a missing one means the format changed
    json: bool = True


OPERATIONS = {
    "results": Operation(
        15063979, "API214_1/RaceDetailResult_1", "Results, odds and sectionals",
        ("meet", "rcDate", "rcNo", "chulNo", "hrNo", "ord", "rcTime", "rcDist", "winOdds"),
    ),
    "results_alt": Operation(
        15058305, "API4_3/raceResult_3", "Race records (same layout as results)",
        ("meet", "rcDate", "rcNo", "chulNo", "hrNo", "ord", "rcTime", "rcDist", "winOdds"),
    ),
    "cards": Operation(
        15058677, "API26_2/entrySheet_2", "Race cards",
        ("meet", "rcDate", "rcNo", "chulNo", "hrNo", "stTime", "rcDist"),
    ),
    "raceday": Operation(
        15119524, "API299/Race_Result_total", "Race-day results, start times and sectionals",
        ("meet", "rcDate", "rcNo", "hrNo", "ord", "rcTime", "stTime", "schStTime"),
    ),
    "overview": Operation(
        15059144, "API3_1/raceInfo_1", "Race overview, going and turnover",
        ("meet", "rcDate", "rcNo", "rcDist", "totalAmt"),
    ),
    "dividends": Operation(
        15057896, "API179_1/salesAndDividendRate_1", "Pool sales and confirmed dividends",
        ("meet", "rcDate", "rcNo", "pool", "odds"),
    ),
    "horses": Operation(
        15058115, "API8_2/raceHorseInfo_2", "Horse profiles and parents", ("hrNo", "hrName", "faHrName", "moHrName"),
    ),
    "detail": Operation(
        15089492, "racedetailresult/getracedetailresult", "Detailed results",
        ("meet", "rcDate", "rcNo", "hrNo", "stOrd", "rcTime"), json=False,
    ),
    "ai": Operation(
        15143803, "API155/raceResult", "Results for AI training", ("rccrsNm", "raceDt", "raceNo", "hrno", "rk"),
    ),
    "seoul": Operation(
        15063950, "API186_1/SeoulRace_1", "Seoul results and payouts", ("rcDate", "rcNo", "hrno", "rcOrd"),
    ),
}  # fmt: skip

_HELP = {
    "20": "this key has not been approved for the service: open its page on data.go.kr and press 활용신청",
    "30": "the key is not registered. A new key can take an hour or more to work",
    "31": "the key has expired: renew it on data.go.kr",
    "32": "the key is not registered for this computer's IP address",
    "10": "a request parameter was refused",
    "12": "the service no longer exists at this address",
}
_BUSY = {"01", "04", "05", "23", "99"}


class MissingKey(RuntimeError):
    pass


class Busy(Exception):
    pass


class KraClient:
    def __init__(self, key: str | None = None, http: PoliteClient | None = None) -> None:
        secret = get_settings().kra_api_key
        key = key or (secret.get_secret_value() if secret else "")
        if not key.strip():
            raise MissingKey(
                "KRA_API_KEY is not set, so nothing was downloaded. The key is free: see docs/10-korea.md."
            )
        # The portal shows an encoded and a decoded key. Either works, but it must be encoded only once.
        self.key = unquote(key.strip()) if "%" in key else key.strip()
        # Development keys allow 3,000 calls a day for each service.
        self.http = http or PoliteClient(min_interval=0.4, max_requests=2500)
        self.documents: list[tuple[str, bytes]] = []

    def fetch(self, name: str, **params) -> list[dict]:
        """Every row of a query, across all its pages, or an error. Never a partial answer."""
        op = OPERATIONS[name]
        rows: list[dict] = []
        page, total = 1, None
        while total is None or len(rows) < total:
            query = {**params, "pageNo": page, "numOfRows": PAGE_SIZE}
            if op.json:
                query["_type"] = "json"
            got, total = self._page(op, query)
            if not got:
                break
            missing = [f for f in op.required if f not in got[0]]
            if missing:
                raise SourceError(f"{op.path}: the format has changed, missing {', '.join(missing)}")
            rows.extend(got)
            page += 1
        if total and len(rows) != total:
            raise SourceError(f"{op.path}: {len(rows)} of {total} rows arrived for {params}")
        return rows

    def _page(self, op: Operation, query: dict) -> tuple[list[dict], int]:
        for attempt in range(1, 5):
            r = self.http.get(BASE + op.path, {"serviceKey": self.key, **query}, accept_errors=True)
            try:
                rows, total = parse(r)
            except Busy:
                self.http.sleep(3 * attempt)
                continue
            where = "&".join(f"{k}={v}" for k, v in query.items())
            self.documents.append((f"{BASE}{op.path}?{where}", r.content))
            return rows, total
        raise SourceError(f"{op.path}: still busy after 4 attempts")


def parse(r: httpx.Response) -> tuple[list[dict], int]:
    """Read a reply in either format. Errors can arrive in a different envelope, even with HTTP 200."""
    text = r.text.strip()
    if text.startswith("{"):
        top = json.loads(text)
        top = top.get("response", top)
        head, body = top.get("header", {}), top.get("body") or {}
        _check(str(head.get("resultCode", "")), str(head.get("resultMsg", "")), r)
        items = body.get("items") or {}
        item = items.get("item", []) if isinstance(items, dict) else items
        return (item if isinstance(item, list) else [item]), int(body.get("totalCount") or 0)
    if text.startswith("<"):
        root = ElementTree.fromstring(text)
        find = lambda *names: next((e.text or "" for n in names for e in root.iter(n)), "")  # noqa: E731
        _check(find("returnReasonCode", "resultCode"), find("errMsg", "resultMsg"), r)
        return [{f.tag: (f.text or "").strip() for f in i} for i in root.iter("item")], int(find("totalCount") or 0)
    raise SourceError(f"unreadable reply (HTTP {r.status_code}): {text[:80]!r}")


def _check(result: str, message: str, r: httpx.Response) -> None:
    result = result.zfill(2) if result else ""
    if result in ("00", "03") and not r.is_error:  # 03 is "no data"
        return
    if result == "22":
        raise QuotaExhausted("the service's daily limit is used up; it resets at midnight in Korea")
    if result in _BUSY:
        raise Busy
    raise SourceError(f"KRA refused the request: {_HELP.get(result, message or f'HTTP {r.status_code}')} [{result}]")


def months(since: date, until: date) -> list[str]:
    out, y, m = [], since.year, since.month
    while (y, m) <= (until.year, until.month):
        out.append(f"{y}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class KraProvider(RaceProvider):
    key = "kra"
    name = "Korea Racing Authority open data"
    capabilities = frozenset({Capability.RACES, Capability.RESULTS, Capability.ODDS})
    # Each update asks every service for a month or two at up to four tracks: about 20 calls each, of 3,000 a day.
    refresh_minutes = 30
    licence = Licence(
        status=LicenceStatus.ALLOWED,
        summary=(
            "Official open data. Each service's page states 'no restriction on use' (이용허락범위 제한 없음). "
            "Free, with 3,000 calls a day per service on a development key."
        ),
        terms_url="https://www.data.go.kr/data/15063979/openapi.do",
        may_redistribute=True,
        may_use_commercially=True,
        reviewed_on=date(2026, 12, 28),
    )

    def __init__(self, client: KraClient | None = None, meets: Iterable[int] = (1, 2, 3, 4), extras: bool = True):
        super().__init__()
        self.client, self.meets, self.extras = client or KraClient(), tuple(meets), extras

    def fetch_races(self, since: datetime | None = None, until: datetime | None = None) -> Iterable[RaceRecord]:
        first = (since or datetime.now(UTC) - timedelta(days=30)).astimezone(KST)
        last = (until or datetime.now(UTC) + timedelta(days=7)).astimezone(KST) - timedelta(seconds=1)
        for meet in self.meets:
            for month in months(first.date(), last.date()):
                for r in self.month(meet, month):
                    if (since is None or r.post_time >= since) and (until is None or r.post_time < until):
                        yield r

    def month(self, meet: int, month: str) -> list[RaceRecord]:
        ask = {"meet": meet, "rc_month": month}
        get = self.client.fetch
        extra = {}
        if self.extras:
            extra = {
                "overview": get("overview", **ask),
                "starts": get("raceday", **ask),
                "dividends": get("dividends", **ask),
            }
        out = build_races(
            get("results", **ask), get("cards", **ask), source_url=PORTAL.format(OPERATIONS["results"].dataset), **extra
        )
        self.documents.extend(self.client.documents)
        self.client.documents.clear()
        return out


def horse_profiles(client: KraClient, meet: int) -> list[dict]:
    """Parents and birth dates. Career totals are left out: they are today's, not race day's."""
    out = []
    for r in client.fetch("horses", meet=meet, act_gubun="n"):
        born = re.sub(r"\D", "", str(r.get("birthday") or ""))
        out.append(
            {
                "provider": KraProvider.key,
                "external_id": code(r["hrNo"], 7),
                "name": clean_name(r["hrName"]),
                "sire": clean_name(r.get("faHrName")),
                "dam": clean_name(r.get("moHrName")),
                "birth_year": int(born[:4]) if len(born) == 8 else None,
            }
        )
    return [r for r in out if r["external_id"] and r["name"]]


def cross_check_rows(client: KraClient, meet: int, day: date) -> dict[str, list[tuple]]:
    """(race number, horse, position, time, win odds) for one day from the independent services."""
    from .kra_format import number, seconds, whole

    d = f"{day:%Y%m%d}"

    def tidy(rows, no, horse, rank, time_, odds):
        return [
            (int(r[no]), code(r[horse], 7), whole(r.get(rank)), seconds(r.get(time_)), number(r.get(odds), True))
            for r in rows
        ]

    out = {
        "detail": tidy(client.fetch("detail", meet=meet, rc_date=d), "rcNo", "hrNo", "stOrd", "rcTime", "win"),
        "ai": tidy(client.fetch("ai", rccrs_cd=meet, race_dt=d), "raceNo", "hrno", "rk", "raceRcd", "winPrice"),
    }
    if meet == 1:
        rows = client.fetch("seoul", rc_date_fr=d, rc_date_to=d)
        out["seoul"] = tidy(rows, "rcNo", "hrno", "rcOrd", "rcTime", "rcP1Odd")
    return out
