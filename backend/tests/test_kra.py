"""Korean data. ``fixtures/kra_rows.json`` holds real KRA records (open data, no restriction on use).

No request in this file reaches the network. The real services were only checked for existence: calling them
needs a key, which was not available when this was written.
"""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from firingponies.clock import real_now
from firingponies.config import get_settings
from firingponies.features.builder import FORBIDDEN
from firingponies.ingest.service import ingest_races
from firingponies.orm import Coverage, Discipline, Entry, Horse, PoolType, Race, RaceStatus, Result, Track
from firingponies.providers.base import RaceProvider
from firingponies.providers.http import PoliteClient, QuotaExhausted, SourceError
from firingponies.providers.kra import OPERATIONS, KraClient, KraProvider, MissingKey, months, parse
from firingponies.providers.kra_format import (
    KST,
    body_weight,
    build_races,
    clock,
    going,
    parse_dividend,
    race_class,
    seconds,
)
from firingponies.workers.kra import cross_check, load_month

ROWS = json.loads((Path(__file__).parent / "fixtures/kra_rows.json").read_text())


@pytest.fixture(scope="module")
def races():
    return build_races(ROWS["results"], ROWS["cards"])


def of(races, meet):
    return next(r for r in races if r.track_id == str(meet))


# --- reading the format --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "want"), [("1:16.6", 76.6), (85, 85.0), ("0", None), ("", None), ("-", None), (None, None)]
)
def test_times(given, want):
    assert seconds(given) == want


@pytest.mark.parametrize(
    ("given", "want"), [("488(-6)", (488, -6)), ("453(+14)", (453, 14)), ("500()", (500, None)), ("()", (None, None))]
)
def test_body_weight(given, want):
    assert body_weight(given) == want


def test_clock_going_and_class():
    assert clock("출발 :17:58").isoformat() == "17:58:00" and clock("") is None
    assert going("포화 (18%)") == "saturated (18%)" and going(None) is None
    assert race_class("국6등급") == ("Korean-bred, grade 6", 1.0, "국")
    assert race_class("혼OPEN")[1] == 7.0 and race_class("제5등급")[2] == "제"


def test_dividends_keep_order_only_where_the_bet_does():
    assert parse_dividend("삼쌍", "⑪③⑥-1077.1") == [(PoolType.TRIFECTA, "11-3-6", 1077.1)]
    assert parse_dividend("연식", "⑤-2.8 ⑥-1.2 ⑦-1.8")[1] == (PoolType.PLACE, "6", 1.2)
    assert parse_dividend("없는승식", "①-2.0") == [] and parse_dividend("단식", None) == []


def test_every_track_gives_a_complete_field(races):
    assert {r.track_name for r in races} == {"Seoul", "Jeju", "Busan-Gyeongnam", "Yeongcheon"}
    for r in races:
        ran = [h for h in r.runners if h.scratched_at is None]
        assert r.coverage is Coverage.COMPLETE and r.official_starters == len(ran)
        assert r.status is RaceStatus.OFFICIAL and r.track_country == "KOR"
        assert sorted(h.finish_position for h in ran if h.finish_position)[0] == 1
        # Win odds imply the 20% taken from Korean win pools, which they would not if misread.
        assert 1.2 < sum(1 / h.odds[0].decimal_odds for h in ran if h.odds) < 1.3


def test_ponies_are_kept_apart_from_thoroughbreds(races):
    assert of(races, 2).discipline is Discipline.PONY and "pony" in of(races, 2).breed
    assert of(races, 1).discipline is Discipline.THOROUGHBRED


def test_post_time_is_korean_local_time(races):
    r = of(races, 4)
    assert r.post_time.tzinfo is UTC and 1 <= r.post_time.hour <= 12 and not r.timezone_uncertain


def test_non_finishers_are_not_given_a_position(races):
    by = {h.outcome: h for r in races for h in r.runners if h.outcome}
    assert by["pulled_up"].has_result and by["pulled_up"].finish_position is None
    cancelled = by["entry_cancelled"]
    assert not cancelled.has_result and cancelled.scratched_at and not cancelled.odds


@pytest.mark.parametrize("meet", [1, 2, 3, 4])
def test_sectionals_are_running_times_at_every_track(races, meet):
    """Jeju publishes the time for the last stretch; the others publish the time so far."""
    r = of(races, meet)
    for h in r.runners:
        timed = [c for c in h.sectionals if c.elapsed_s and c.distance_yards]
        at = [c.elapsed_s for c in timed] + [h.finish_time_s] * bool(h.finish_time_s)
        assert at == sorted(at)
        for c in timed:
            assert 8 < c.distance_yards * 0.9144 / c.elapsed_s < 20  # metres per second
    assert any(len(h.sectionals) >= 3 for h in r.runners)


def test_career_totals_on_a_card_are_never_read(races):
    """They are counted up to the day of the request, so on an old card they include the future."""
    text = " ".join(p.read_text() for p in (Path("src/firingponies/providers")).glob("kra*.py"))
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(("#", "- ", "On an", "``")))
    for name in ("ord2CntT", "ord1CntY", "rcCntY", "chaksunT", "chaksun_6m"):
        assert name in ROWS["cards"][0] and name not in code
    assert "final_price" in FORBIDDEN


# --- the client ----------------------------------------------------------------------------------


def envelope(rows, total=None, result="00"):
    body = {"items": {"item": rows} if rows else "", "totalCount": len(rows) if total is None else total}
    return {"response": {"header": {"resultCode": result, "resultMsg": "x"}, "body": body}}


def gateway(reason):
    xml = f"<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>E</errMsg><returnReasonCode>{reason}</returnReasonCode>"
    return xml + "</cmmMsgHeader></OpenAPI_ServiceResponse>"


def kra(handler, key="abc+/=="):
    http = PoliteClient(
        min_interval=0, client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None
    )
    return KraClient(key, http)


def test_without_a_key_nothing_is_downloaded_or_claimed(monkeypatch):
    monkeypatch.delenv("KRA_API_KEY", raising=False)
    get_settings.cache_clear()
    with pytest.raises(MissingKey, match="nothing was downloaded"):
        KraClient()


def test_the_key_is_read_from_the_environment_and_never_shown(monkeypatch):
    monkeypatch.setenv("KRA_API_KEY", "TOPSECRET")
    get_settings.cache_clear()
    assert KraClient().key == "TOPSECRET"
    assert "TOPSECRET" not in repr(get_settings())
    get_settings.cache_clear()


@pytest.mark.parametrize("key", ["abc+/==", "abc%2B%2F%3D%3D"])
def test_encoded_and_decoded_keys_are_sent_the_same_way(key):
    seen = []
    c = kra(lambda r: seen.append(r) or httpx.Response(200, json=envelope([])), key)
    assert c.fetch("results", meet=1) == []
    assert seen[0].url.params["serviceKey"] == "abc+/=="
    assert "serviceKey" not in c.documents[0][0]  # the saved address has no key


def test_every_page_is_fetched_and_a_short_answer_is_an_error():
    rows = ROWS["results"]

    def pages(r):
        n = int(r.url.params["pageNo"])
        return httpx.Response(200, json=envelope(rows[(n - 1) * 10 : n * 10], len(rows)))

    assert len(kra(pages).fetch("results", meet=1)) == len(rows)
    with pytest.raises(SourceError, match="5 of 9 rows"):
        kra(lambda r: httpx.Response(200, json=envelope(rows[:5] if r.url.params["pageNo"] == "1" else [], 9))).fetch(
            "results"
        )


def test_a_single_row_and_an_xml_reply_are_understood():
    one = envelope([])
    one["response"]["body"] = {"items": {"item": {"a": 1}}, "totalCount": 1}
    assert parse(httpx.Response(200, json=one)) == ([{"a": 1}], 1)
    xml = "<response><header><resultCode>00</resultCode></header><body><items><item><hrNo>1</hrNo></item></items>"
    assert parse(httpx.Response(200, text=xml + "<totalCount>1</totalCount></body></response>")) == ([{"hrNo": "1"}], 1)


@pytest.mark.parametrize(
    ("reply", "error", "says"),
    [
        (httpx.Response(401, text=gateway(30)), SourceError, "not registered"),
        (httpx.Response(200, text=gateway(20)), SourceError, "활용신청"),
        (httpx.Response(200, text=gateway(22)), QuotaExhausted, "daily limit"),
        (httpx.Response(429, text=gateway(22)), QuotaExhausted, "daily limit"),
        (httpx.Response(200, text="<<html>"), Exception, ""),
        (httpx.Response(200, text="maintenance"), SourceError, "unreadable"),
    ],
)
def test_refusals_are_explained_and_never_look_like_empty_data(reply, error, says):
    with pytest.raises(error, match=says):
        kra(lambda r: reply).fetch("results", meet=1)


def test_a_busy_service_is_retried():
    replies = iter([gateway(5), gateway(23), json.dumps(envelope([]))])
    assert kra(lambda r: httpx.Response(200, text=next(replies))).fetch("results") == []


def test_a_changed_format_is_refused():
    rows = [{k: v for k, v in ROWS["results"][0].items() if k != "winOdds"}]
    with pytest.raises(SourceError, match="format has changed, missing winOdds"):
        kra(lambda r: httpx.Response(200, json=envelope(rows))).fetch("results")


def test_months():
    assert months(date(2024, 11, 5), date(2025, 2, 1)) == ["202411", "202412", "202501", "202502"]


# --- storage -------------------------------------------------------------------------------------


def serve(request):
    """Stand in for KRA with real records."""
    path = request.url.path.removeprefix("/B551015/")
    meet = {"1": "서울", "2": "제주", "3": "부경", "4": "영천"}[request.url.params["meet"]]
    month = request.url.params.get("rc_month", "")
    name = next(k for k, op in OPERATIONS.items() if op.path == path)
    rows = {"results": ROWS["results"], "cards": ROWS["cards"]}.get(name, [])
    names = (meet, "부산경남") if meet == "부경" else (meet,)
    return httpx.Response(
        200, json=envelope([r for r in rows if r["meet"] in names and str(r["rcDate"]).startswith(month)])
    )


def test_a_month_loads_once_and_an_official_download_replaces_the_copy(s, races):
    class Copy(RaceProvider):
        key, name, writes_as = "kra_copy", "copy", KraProvider.key
        licence = KraProvider.licence

        def fetch_races(self, since=None, until=None):
            return [r for r in build_races(ROWS["results"], ROWS["cards"], source_url="copy") if r.track_id == "4"]

    ingest_races(s, Copy())
    stored = s.scalars(select(Race).where(Race.provider == "kra", Race.source_url == "copy")).all()
    assert len(stored) == 1
    before = s.scalar(select(func.count(Entry.id)))
    assert load_month(s, kra(serve), f"{stored[0].race_date:%Y%m}:4") == 1
    s.expire_all()
    assert s.scalar(select(func.count(Entry.id))) == before
    assert "data.go.kr" in s.get(Race, stored[0].id).source_url


def test_cross_check_reports_a_disagreement(s, monkeypatch):
    race = next(r for r in build_races(ROWS["results"], ROWS["cards"]) if r.track_id == "4")
    load_month(s, kra(serve), f"{race.race_date:%Y%m}:4")
    q = select(Horse.external_id, Result.finish_position, Result.finish_time_s, Race.race_number)
    q = q.join(Entry, Entry.horse_id == Horse.id).join(Result, Result.entry_id == Entry.id)
    q = q.join(Race, Race.id == Entry.race_id).join(Track, Track.id == Race.track_id).where(Race.provider == "kra")
    rows = [(no, h, pos, t, None) for h, pos, t, no in s.execute(q)]
    wrong = [(rows[0][0], rows[0][1], rows[0][2], rows[0][3] + 1, None), *rows[1:]]
    monkeypatch.setattr("firingponies.workers.kra.cross_check_rows", lambda *a: {"detail": rows, "ai": wrong})
    lines = cross_check(s, None, 4, race.race_date)
    assert "0 differences" in lines[0] and "1 differences" in lines[1] and "time" in lines[2]


def test_the_window_is_respected():
    p = KraProvider(kra(serve), meets=[4])
    day = next(r for r in build_races(ROWS["results"], ROWS["cards"]) if r.track_id == "4").race_date
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    assert len(list(p.fetch_races(start, start.replace(hour=23)))) == 1
    assert list(p.fetch_races(start.replace(hour=23), start.replace(hour=23, minute=30))) == []


def test_a_card_for_next_week_is_a_complete_field_and_known_as_soon_as_it_arrives(s):
    ahead = real_now().astimezone(KST).date() + timedelta(days=5)
    cards = [{**r, "rcDate": int(f"{ahead:%Y%m%d}")} for r in ROWS["cards"] if r["meet"] == "부산경남"]

    def cards_only(request):
        op = OPERATIONS["cards"].path
        rows = cards if request.url.path.endswith(op) and request.url.params["rc_month"] == f"{ahead:%Y%m}" else []
        return httpx.Response(200, json=envelope(rows))

    ingest_races(s, KraProvider(kra(cards_only), meets=[3]), real_now(), real_now() + timedelta(days=7))
    race = s.scalars(select(Race).where(Race.provider == "kra")).one()
    assert race.status is RaceStatus.SCHEDULED and race.coverage is Coverage.COMPLETE
    assert race.known_at <= real_now() and not race.known_at_imputed
    # This real card still lists nine horses after one was withdrawn, and says eight run without saying which.
    unclear = build_races([], [r for r in ROWS["cards"] if r["meet"] == "서울"])[0]
    assert len(unclear.runners) == 9 and unclear.coverage is Coverage.UNVERIFIED
