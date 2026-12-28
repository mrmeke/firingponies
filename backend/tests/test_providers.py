"""Adapters are tested on made-up input. No test touches the network."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from firingponies.orm import OddsKind, PoolType, RaceStatus
from firingponies.providers.base import LicenceError
from firingponies.providers.csv_bundle import CsvBundleProvider
from firingponies.providers.nws import NwsProvider
from firingponies.providers.registry import UNAVAILABLE, describe_all, get_provider
from firingponies.providers.rss import RssProvider
from firingponies.providers.triple_crown import TripleCrownProvider, fractional

# --- licence gate --------------------------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(UNAVAILABLE))
def test_blocked_sources_cannot_be_switched_on(key, configure):
    configure(enabled_providers=key, acknowledged_providers=key)
    with pytest.raises(LicenceError):
        get_provider(key)


def test_caution_sources_need_acknowledgement(configure, tmp_path):
    configure(csv_bundle_dir=tmp_path)
    with pytest.raises(LicenceError, match="FP_ENABLED_PROVIDERS"):
        get_provider("csv_bundle")
    configure(enabled_providers="csv_bundle")
    with pytest.raises(LicenceError, match="FP_ACKNOWLEDGED_PROVIDERS"):
        get_provider("csv_bundle")
    configure(acknowledged_providers="csv_bundle")
    assert isinstance(get_provider("csv_bundle"), CsvBundleProvider)


def test_nothing_is_active_by_default():
    assert not any(p["active"] for p in describe_all())


# --- CSV bundle ----------------------------------------------------------------------------------

RACES = """race_id,track_id,track_name,race_date,post_time,breed,known_at,result_known_at,surface,discipline,coverage
A,T,Test,2030-05-01,2030-05-01T20:00:00+00:00,Thoroughbred,2030-04-30T12:00:00+00:00,{result},Dirt,thoroughbred,complete
"""
RUNNERS = """race_id,horse_id,horse_name,known_at,program_number,finish_position,scratched_at
A,h1,Alpha,2030-04-30T12:00:00+00:00,1,1,
A,h2,Bravo,2030-04-30T12:00:00+00:00,1A,2,
A,h3,Charlie,2030-04-30T12:00:00+00:00,3,,2030-05-01T15:00:00+00:00
"""
ODDS = """race_id,horse_id,kind,decimal_odds,pool_amount,pool_type,captured_at
A,h1,morning_line,3.0,,,2030-04-30T12:00:00+00:00
A,h1,final,,5000,win,2030-05-01T20:00:00+00:00
"""


def bundle(tmp_path, result="2030-05-01T20:15:00+00:00", races=RACES):
    (tmp_path / "races.csv").write_text(races.format(result=result))
    (tmp_path / "runners.csv").write_text(RUNNERS)
    (tmp_path / "odds.csv").write_text(ODDS)
    return list(CsvBundleProvider(tmp_path).fetch_races())


def test_csv_bundle_reads_results_scratches_prices_and_pools(tmp_path):
    (race,) = bundle(tmp_path)
    a, b, c = race.runners
    assert race.status is RaceStatus.OFFICIAL and race.surface == "dirt"
    assert (a.odds[0].kind, a.odds[0].decimal_odds) == (OddsKind.MORNING_LINE, 3.0)
    assert (a.pools[0].pool_type, a.pools[0].amount, a.pools[0].is_final) == (PoolType.WIN, 5000, True)
    assert b.program_number == "1A"  # coupled entries keep their letter
    assert c.scratched_at and not c.has_result


def test_csv_bundle_without_results_is_scheduled(tmp_path):
    (race,) = bundle(tmp_path, result="")
    assert race.status is RaceStatus.SCHEDULED and not any(r.has_result for r in race.runners)


def test_csv_bundle_refuses_times_without_an_offset(tmp_path):
    with pytest.raises(ValueError, match="UTC offset"):
        bundle(tmp_path, races=RACES.replace("T20:00:00+00:00,Thor", "T20:00:00,Thor"))


def test_csv_bundle_names_missing_columns(tmp_path):
    with pytest.raises(ValueError, match="known_at"):
        bundle(tmp_path, races="race_id,track_id,track_name,race_date,post_time,breed\n")


# --- Triple Crown --------------------------------------------------------------------------------


def test_fractional_odds():
    assert fractional("9-5") == pytest.approx(2.8)
    assert fractional("20-1") == pytest.approx(21)


def test_triple_crown_reads_prices_payouts_and_timed_ratings(tmp_path):
    (tmp_path / "races.csv").write_text(
        "race_id,race_date,track,country,breed,surface,distance_furlongs,track_condition,race_name,grade_number,"
        "purse_usd,field_size,results_source_url\n"
        "X,2030-05-04,Test Downs,USA,Thoroughbred,Dirt,10,fast,Test Derby,1,1000,2,https://example.org\n"
    )
    head = (
        "race_id,horse,program_number,jockey,trainer,finish_position,runner_finish_time_seconds,morning_line_odds,"
        "final_odds_decimal,win_payout_usd_per_2,place_payout_usd_per_2,show_payout_usd_per_2\n"
    )
    (tmp_path / "runners.csv").write_text(
        head + "X,Alpha,1,Todd Pletcher,Todd Pletcher,1,121.5,5-1,7.5,15.0,6.0,4.0\n"
        "X,Bravo,2,B Rider,B Trainer,2,,2-1,2.5,0,3.0,2.4\n"
    )
    (tmp_path / "reported_ratings.csv").write_text(
        "race_id,horse,provider,metric,value,observation_timing,source_url,notes,usage_status\n"
        "X,Alpha,Maker,speed,100,POST_RACE,https://example.org/a,,\n"
        "X,,Maker,class,200,PRE_RACE,https://example.org/b,,\n"
    )
    (race,) = TripleCrownProvider(tmp_path).fetch_races()
    a, b = race.runners
    assert race.distance_yards == 2200
    assert a.trainer_name == "Todd A. Pletcher"
    assert {o.kind: o.decimal_odds for o in a.odds} == {OddsKind.MORNING_LINE: 6.0, OddsKind.FINAL: 7.5}
    assert b.finish_time_s is None
    assert {(p.pool_type.value, p.combination): p.return_per_unit for p in race.payouts} == {
        ("win", "1"): 7.5, ("place", "1"): 3.0, ("show", "1"): 2.0, ("place", "2"): 1.5, ("show", "2"): 1.2,
    }  # fmt: skip
    after, before = race.ratings
    assert after.known_at > race.result_known_at and not after.published_before_race
    assert before.known_at < race.post_time and before.horse_id is None
    assert after.known_at_imputed and before.known_at_imputed


# --- weather -------------------------------------------------------------------------------------


def nws(forecast_url="https://api.weather.gov/gridpoints/OKX/1,2/forecast/hourly"):
    period = {
        "startTime": "2030-05-01T16:00:00-04:00",
        "endTime": "2030-05-01T17:00:00-04:00",
        "temperature": 20,
        "temperatureUnit": "C",
        "probabilityOfPrecipitation": {"value": 40},
        "windSpeed": "10 mph",
        "windDirection": "NW",
        "shortForecast": "Showers",
    }

    def reply(request):
        if "/points/" in str(request.url):
            return httpx.Response(200, json={"properties": {"forecastHourly": forecast_url}})
        return httpx.Response(
            200, json={"properties": {"updateTime": "2030-05-01T18:00:00+00:00", "periods": [period]}}
        )

    return NwsProvider(httpx.Client(transport=httpx.MockTransport(reply)))


def test_nws_forecast():
    (f,) = nws().fetch_forecast(40.0, -73.0)
    assert f.temperature_f == pytest.approx(68)
    assert f.precip_probability == 0.4
    assert f.wind == "10 mph NW"
    assert f.valid_from == datetime(2030, 5, 1, 20, tzinfo=UTC)


def test_nws_will_not_follow_a_link_to_another_host():
    with pytest.raises(ValueError, match="unexpected forecast host"):
        list(nws("https://evil.example/forecast").fetch_forecast(40.0, -73.0))


# --- news feeds ----------------------------------------------------------------------------------

FEED = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Test News</title>
<item><title>Alpha scratched</title><link>https://example.org/1</link>
<description>&lt;p&gt;Alpha is &lt;b&gt;out&lt;/b&gt;&lt;/p&gt;</description>
<pubDate>Wed, 01 May 2030 12:00:00 GMT</pubDate></item>
<item><title>Bad link</title><link>javascript:alert(1)</link></item></channel></rss>"""


def test_rss_strips_markup_and_drops_unsafe_links(configure):
    configure(news_feeds="official|https://example.org/feed,https://down.example/feed")

    def reply(request):
        return httpx.Response(200, content=FEED) if request.url.host == "example.org" else httpx.Response(503)

    p = RssProvider(httpx.Client(transport=httpx.MockTransport(reply)))
    (item,) = p.fetch_news()
    assert (item.title, item.summary, item.source_is_official) == ("Alpha scratched", "Alpha is out", True)
    assert item.published_at == datetime(2030, 5, 1, 12, tzinfo=UTC)
    assert [n.check_name for n in p.notes] == ["feed_unreachable"]
    assert json.dumps(p.notes[0].detail)
