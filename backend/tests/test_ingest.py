from datetime import timedelta

import pytest
from conftest import POST, make_race
from sqlalchemy import select

from firingponies.features.frame import load_frame
from firingponies.ingest.quality import run_checks
from firingponies.ingest.service import counts
from firingponies.orm import DataQualityIssue, Entry, EntryChange, EntryStatus, Payout, Race, Rating, Result
from firingponies.providers.base import RatingRecord


def test_loading_twice_changes_nothing(s, load):
    race = make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8], payouts=[("win", "1", 3.4)])
    load(race)
    before = counts(s)
    load(race)
    assert counts(s) == before
    assert not s.scalars(select(EntryChange)).all()


def test_card_changes_are_logged_with_old_and_new_values(s, load):
    load(make_race())
    at = POST - timedelta(hours=2)
    load(make_race(Alpha={"jockey_id": "new", "jockey_name": "New Rider"}, Bravo={"scratched_at": at}))
    changes = {c.field: c for c in s.scalars(select(EntryChange))}
    assert set(changes) == {"jockey_id", "status"}
    assert changes["jockey_id"].old_value != changes["jockey_id"].new_value
    assert (changes["status"].new_value, changes["status"].known_at) == ("scratched", at)


def test_a_stale_feed_cannot_undo_a_scratch_or_blank_out_a_value(s, load):
    at = POST - timedelta(hours=2)
    ids = load(make_race(Alpha={"scratched_at": at}, Bravo={"weight_lbs": 121.0, "equipment": "blinkers"}))
    load(make_race())
    s.expire_all()
    alpha, bravo = s.get(Entry, ids["Alpha"]), s.get(Entry, ids["Bravo"])
    assert (alpha.status, alpha.scratched_at) == (EntryStatus.SCRATCHED, at)
    assert (bravo.weight_lbs, bravo.equipment) == (121.0, "blinkers")


def test_a_corrected_result_replaces_the_first_one(s, load):
    ids = load(make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8], payouts=[("win", "1", 3.4)]))
    load(make_race(finish=[2, 1, 3, 4, 5, 6, 7, 8], payouts=[("win", "2", 4.2)]))
    s.expire_all()
    assert s.get(Result, ids["Bravo"]).finish_position == 1
    assert [(p.combination, p.return_per_unit) for p in s.scalars(select(Payout))] == [("2", 4.2)]


def test_ratings_are_stored_but_never_reach_the_modelling_frame(s, load):
    race = make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8])
    load(race)
    before = load_frame(s, "test")
    race.ratings = [
        RatingRecord("Maker", "speed", 104.0, False, POST + timedelta(days=7), horse_id="alpha"),
        RatingRecord("Maker", "class", 200.0, True, POST - timedelta(hours=1)),
    ]
    load(race)
    load(race)
    rows = s.scalars(select(Rating).order_by(Rating.value)).all()
    assert [(r.value, r.entry_id is None) for r in rows] == [(104.0, False), (200.0, True)]
    assert load_frame(s, "test").equals(before)


def test_frame_uses_only_prices_seen_by_decision_time(s, load):
    from firingponies.orm import OddsKind
    from firingponies.providers.base import OddsRecord

    def quotes(first, last):
        return [
            OddsRecord(OddsKind.MORNING_LINE, 3.0, POST - timedelta(days=1)),
            OddsRecord(OddsKind.INDICATIVE, first, POST - timedelta(minutes=30)),
            OddsRecord(OddsKind.INDICATIVE, last, POST - timedelta(minutes=2)),
        ]

    load(make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8], Alpha={"odds": quotes(3.5, 1.8)}))
    row = load_frame(s, "test").query("horse_name == 'Alpha'").iloc[0]
    assert row["live_odds"] == 3.5


def test_quality_checks_open_and_close(s, load):
    run_checks(s)
    load(make_race(finish=[2, 2, 3, 4, 5, 6, 7, 8]))
    run_checks(s)
    q = select(DataQualityIssue).where(
        DataQualityIssue.provider == "test", DataQualityIssue.check_name == "official_race_without_winner"
    )
    issue = s.scalars(q).one()
    assert issue.severity == "critical" and issue.resolved_at is None
    load(make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8]))
    run_checks(s)
    s.refresh(issue)
    assert issue.resolved_at is not None


def test_no_upcoming_races_is_reported(s, load, configure):
    configure(replay_at=(POST + timedelta(days=400)).isoformat())
    load(make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8]))
    run_checks(s)
    q = select(DataQualityIssue).where(
        DataQualityIssue.check_name == "no_upcoming_races", DataQualityIssue.resolved_at.is_(None)
    )
    issue = s.scalars(q).one()
    configure(replay_at=(POST - timedelta(hours=1)).isoformat())
    run_checks(s)
    s.refresh(issue)
    assert issue.resolved_at is not None


@pytest.mark.parametrize("field", ["known_at", "post_time"])
def test_leaky_timestamps_are_flagged(s, load, field):
    race = make_race(finish=[1, 2, 3, 4, 5, 6, 7, 8])
    if field == "known_at":
        race.runners[0].known_at = POST + timedelta(minutes=1)
        expected = "fact_known_after_post"
    else:
        race.result_known_at = POST - timedelta(minutes=1)
        expected = "result_known_before_post"
    load(race)
    run_checks(s)
    found = s.scalars(select(DataQualityIssue.check_name).where(DataQualityIssue.provider == "test")).all()
    assert expected in found
    assert s.scalar(select(Race.id)) is not None
