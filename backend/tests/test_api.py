from datetime import timedelta

import pytest
from conftest import POST, make_race
from fastapi.testclient import TestClient

from firingponies.api.main import app
from firingponies.db import get_session
from firingponies.notice import NOTICE
from firingponies.orm import DataQualityIssue, ModelRun, OwnRating, Prediction
from firingponies.providers.base import RatingRecord

FINISH = [1, 2, 3, 4, 5, 6, 7, 8]
DECISION = POST - timedelta(minutes=10)


@pytest.fixture
def api(s, monkeypatch):
    from firingponies.api import cache

    monkeypatch.setattr(cache, "cached", lambda key, seconds, compute: compute())
    app.dependency_overrides[get_session] = lambda: s
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def race(s, load, api, configure):
    configure(replay_at=(POST - timedelta(hours=1)).isoformat())
    r = make_race(finish=FINISH, pools={"win": [2000, 1000, 1000, 1000, 1000, 1000, 500, 500]})
    r.ratings = [RatingRecord("Maker", "speed", 104.0, False, POST + timedelta(days=7), "alpha", True)]
    ids = load(r)
    run = ModelRun(name="test", dataset_fingerprint="0" * 64, config={"gammas": [1, 1, 1]}, metrics={})
    s.add(run)
    s.flush()
    for i, e in enumerate(ids.values()):
        p = (8 - i) / 36
        s.add(
            Prediction(
                model_run_id=run.id, entry_id=e, as_of=DECISION, p_win=p, p_place=min(1, 1.8 * p),
                p_show=min(1, 2.5 * p), components={"morning_line": 1 / 8}, factors=[],
            )
        )  # fmt: skip
    s.flush()
    day = api.get("/races", params={"day": POST.date().isoformat()}).json()
    return day[0]["id"], ids


def runner(api, race_id, name="Alpha"):
    d = api.get(f"/races/{race_id}").json()
    return d, next(e for e in d["entries"] if e["horse"] == name)


def test_nothing_from_the_future_is_shown_before_the_race(api, race, configure):
    rid, _ = race
    d, a = runner(api, rid)
    assert d["open"] and d["status"] == "scheduled" and d["win_pool"] is None and not d["results_public"]
    assert [a[k] for k in ("p_win", "p_final", "final_odds", "finish")] == [None] * 4
    assert a["ratings"] == [] and d["prediction_pending"]
    assert api.get(f"/races/{rid}/simulation").status_code == 404

    configure(replay_at=DECISION.isoformat())
    d, a = runner(api, rid)
    assert a["p_win"] == pytest.approx(8 / 36) and a["finish"] is None
    assert a["edge"] == pytest.approx(8 / 36 * 3 - 1) and a["edge_basis"] == "morning_line"

    configure(replay_at=(POST + timedelta(minutes=1)).isoformat())
    d, a = runner(api, rid)
    assert a["p_final"] == pytest.approx(0.25) and a["finish"] is None and not d["open"]

    configure(replay_at=(POST + timedelta(minutes=15)).isoformat())
    assert runner(api, rid)[1]["finish"] == 1

    configure(replay_at=(POST + timedelta(days=7)).isoformat())
    (rating,) = runner(api, rid)[1]["ratings"]
    assert (rating["value"], rating["date_estimated"], rating["published_before_race"]) == (104.0, True, False)


def test_a_card_is_hidden_until_it_was_published(api, race, configure):
    rid, _ = race
    configure(replay_at=(POST - timedelta(days=2)).isoformat())
    assert api.get(f"/races/{rid}").status_code == 404
    assert api.get("/calendar", params={"start": POST.date().isoformat()}).json() == []


def test_calendar_simulation_and_horse_pages(api, race, configure):
    rid, _ = race
    (day,) = api.get("/calendar", params={"start": POST.date().isoformat()}).json()
    assert (day["track"], day["races"], day["runners"]) == ("Test Park", 1, 8)
    configure(replay_at=DECISION.isoformat())
    sim = api.get(f"/races/{rid}/simulation", params={"n": 20000}).json()
    assert sum(r["win"] for r in sim["runners"]) == pytest.approx(1)
    assert sum(r["show"] for r in sim["runners"]) == pytest.approx(3)
    (h,) = api.get("/horses", params={"q": "Alph"}).json()
    start = api.get(f"/horses/{h['id']}").json()["starts"][0]
    assert start["finish"] is None and not start["has_result"]
    assert api.get("/horses", params={"q": "%%"}).json() == []


def test_market_moves_say_whether_the_market_is_final(api, race, configure):
    configure(replay_at=(POST + timedelta(hours=1)).isoformat())
    rows = api.get("/market/moves", params={"day": POST.date().isoformat()}).json()
    assert len(rows) == 8 and all(r["market_is_final"] for r in rows)
    assert abs(rows[0]["change"]) >= abs(rows[-1]["change"])


def test_paper_betting_end_to_end(api, race, configure):
    rid, ids = race
    configure(replay_at=DECISION.isoformat())
    acc = api.post("/accounts", json={"name": "Test", "bankroll": 500}).json()
    assert api.post("/accounts", json={"name": "Test", "bankroll": 500}).status_code == 409
    r = api.post(f"/accounts/{acc['id']}/bets", json={"entry_id": ids["Alpha"], "stake": 10})
    assert r.status_code == 201 and r.json()["bets"][0]["p_model"] == pytest.approx(8 / 36)
    r = api.post(f"/accounts/{acc['id']}/bets", json={"entry_id": ids["Alpha"], "stake": 50})
    assert (r.status_code, r.json()["code"]) == (409, "max_single_stake")
    configure(replay_at=(POST + timedelta(hours=1)).isoformat())
    assert api.post("/settle").json() == {"settled": 1}
    a = api.get("/accounts").json()[0]
    # (8000 + 10) x 0.83 / 2010 = 3.307, broken down to 3.30.
    assert a["bets"][0]["returned"] == pytest.approx(33.0) and a["balance"] == pytest.approx(523.0)
    assert a["roi"] == pytest.approx(2.3)
    log = api.get("/audit").json()
    assert log["intact"] and [x["action"] for x in log["records"]] == ["bet.settle", "bet.place", "account.create"]


def test_an_official_notice_scratches_a_runner_and_keeps_its_link(api, race):
    rid, ids = race
    body = {
        "race_id": rid,
        "entry_id": ids["Bravo"],
        "field": "status",
        "new_value": "scratched",
        "known_at": (POST - timedelta(hours=2)).isoformat(),
        "source_url": "https://example.org/notice",
    }
    assert api.post("/notices", json={**body, "source_url": "javascript:alert(1)"}).status_code == 422
    assert api.post("/notices", json={**body, "known_at": "2030-05-01T18:00:00"}).status_code == 422
    assert api.post("/notices", json=body).status_code == 201
    d = api.get(f"/races/{rid}").json()
    assert d["scratched"][0]["horse"] == "Bravo" and d["runners"] == 7
    assert d["changes"][0]["source_url"] == "https://example.org/notice"


def test_changes_need_the_key_when_one_is_set(api, race, configure):
    configure(api_key="secret")
    body = {"name": "Test", "bankroll": 500}
    assert api.post("/accounts", json=body).status_code == 401
    assert api.post("/accounts", json=body, headers={"X-API-Key": "wrong"}).status_code == 401
    assert api.post("/accounts", json=body, headers={"X-API-Key": "secret"}).status_code == 201
    assert api.get("/accounts").status_code == 200


def test_notice_and_mode_are_always_reported(api):
    m = api.get("/meta").json()
    assert m["notice"] == NOTICE and m["mode"] == "paper" and m["live_card_feed"] is False


def test_no_route_deals_in_real_money():
    paths = " ".join(app.openapi()["paths"])
    assert not any(w in paths for w in ("deposit", "withdraw", "fund", "wager", "real"))


@pytest.mark.parametrize("path", ["/news", "/weather", "/models", "/backtests", "/quality", "/providers", "/jobs"])
def test_pages_work_with_no_data(api, path):
    assert api.get(path).status_code == 200


def test_filters_narrow_the_card_and_point_to_the_nearest_race_day(api, race):
    day = POST.date().isoformat()
    every = api.get("/races", params={"day": day}).json()
    assert len(every) == 1
    keep = {"surface": every[0]["surface"], "discipline": "thoroughbred", "min_yards": 1000, "max_yards": 1400}
    assert len(api.get("/races", params={"day": day, **keep}).json()) == 1
    for miss in ({"discipline": "harness"}, {"min_yards": 2000}, {"country": "XXX"}, {"race_class": "none such"}):
        assert api.get("/races", params={"day": day, **miss}).json() == [], miss
    before = (POST - timedelta(days=9)).date().isoformat()
    assert api.get("/days", params={"day": before}).json()["next"] == day
    assert api.get("/days", params={"day": day}).json()["last_priced"] == day
    assert api.get("/days", params={"day": before}).json()["last_priced"] is None
    assert "thoroughbred" in api.get("/filters").json()["disciplines"]


def test_a_racecard_says_how_complete_it_is_and_never_shows_ratings_from_the_race_itself(api, race, s, configure):
    rid, ids = race
    for stage, at in (("prerace", DECISION), ("performance", POST + timedelta(minutes=30))):
        s.add(
            OwnRating(
                entry_id=ids["Alpha"], stage=stage, metric="figure", value=90, sample_size=1, known_at=at, method="v1"
            )
        )
    s.flush()
    configure(replay_at=DECISION.isoformat())
    alpha = next(e for e in api.get(f"/races/{rid}").json()["entries"] if e["horse"] == "Alpha")
    assert alpha["own_ratings"]["figure"]["value"] == 90 and alpha["run_ratings"] == {}
    assert 0 < alpha["completeness"] < 1
    configure(replay_at=(POST + timedelta(hours=1)).isoformat())
    alpha = next(e for e in api.get(f"/races/{rid}").json()["entries"] if e["horse"] == "Alpha")
    assert alpha["run_ratings"]["figure"]["n"] == 1


def test_people_coverage_and_sources(api, race):
    assert api.get("/people", params={"role": "groom"}).status_code == 422
    assert isinstance(api.get("/people", params={"role": "trainer", "days": 30}).json(), list)
    rows = {r["key"]: r for r in api.get("/sources").json()}
    assert rows["kra"]["status"] == "needs_key" and rows["kra"]["switched_on"] is False
    assert {"summary", "fields"} == set(api.get("/coverage").json())


def test_model_monitor_scores_only_public_results_and_compares_on_priced_races(api, race, s, configure):
    run = s.query(ModelRun).filter_by(name="test").one().id
    configure(replay_at=DECISION.isoformat())
    assert api.get(f"/models/{run}/monitor").json() == []
    configure(replay_at=(POST + timedelta(hours=1)).isoformat())
    (d,) = api.get(f"/models/{run}/monitor").json()
    # Every runner's line is the same here, which stands for "no price", so there is nothing to compare with.
    assert (d["races"], d["priced_races"], d["early_price"]) == (1, 0, None)
    assert d["model"] == pytest.approx(1.504, abs=0.001)  # -log(8/36)
    for p, share in zip(
        s.query(Prediction).filter_by(model_run_id=run).order_by(Prediction.entry_id), FINISH, strict=True
    ):
        p.components = {"early_price": (9 - share) / 36}
    s.flush()
    (d,) = api.get(f"/models/{run}/monitor").json()
    assert d["priced_races"] == 1 and d["early_price"] == pytest.approx(d["model_priced"])


def test_problems_are_shown_once_per_check_and_source(api, s):
    for detail in ("race 1", "race 2"):
        s.add(
            DataQualityIssue(
                check_name="gap", severity="warning", provider="x", affected=2, detail=detail, detected_at=POST
            )
        )
    s.add(
        DataQualityIssue(check_name="bad", severity="critical", provider="x", affected=1, detail="z", detected_at=POST)
    )
    s.flush()
    rows = api.get("/quality").json()
    assert [(r["check"], r["affected"]) for r in rows] == [("bad", 1), ("gap", 4)]


def test_a_forecast_stored_before_the_race_is_shown_ahead_of_a_later_backtest(api, race, s, configure):
    rid, ids = race
    for name, p in (("forecast/test", 0.2), ("ensemble/test", 0.1)):
        run = ModelRun(name=name, dataset_fingerprint="0" * 64, config={"gammas": [1, 1, 1]}, metrics={})
        s.add(run)
        s.flush()
        s.add_all(
            Prediction(model_run_id=run.id, entry_id=e, as_of=DECISION, p_win=p, components={}, factors=[])
            for e in ids.values()
        )
    s.flush()
    configure(replay_at=DECISION.isoformat())
    assert {e["p_win"] for e in api.get(f"/races/{rid}").json()["entries"]} == {0.2}
