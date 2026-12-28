"""Incomplete fields must never reach a model, and overlapping files must never count twice."""

import csv

import pytest
from conftest import Card, make_race
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from firingponies.features.frame import load_frame
from firingponies.ingest import raw
from firingponies.ingest.quality import run_checks
from firingponies.ingest.service import field_is_complete, ingest_races
from firingponies.orm import Coverage, DataQualityIssue, Horse, Race, RawDocument, ReferenceResult
from firingponies.providers.regional_index import FILE, RegionalIndexProvider, horse_key

FINISH = [1, 2, 3, 4, 5, 6, 7, 8]


def test_a_top_five_race_is_kept_as_history_but_never_modelled(s, load):
    r = make_race(finish=FINISH[:5], n=5)
    r.coverage = Coverage.TOP_FINISHERS
    load(make_race("FULL", finish=FINISH), r)
    assert s.scalar(select(func.count(Race.id)).where(Race.provider == "test")) == 2
    df = load_frame(s, "test")
    assert df["race_id"].nunique() == 1 and len(df) == 8


@pytest.mark.parametrize(
    ("n", "finish", "starters", "ok"),
    [
        (8, FINISH, 8, True),
        (8, FINISH, None, True),
        (5, FINISH[:5], 9, False),  # the source itself says nine ran
        (5, [1, 2, 3, 6, 9], None, False),  # someone finished ninth in a five-runner list
        (1, [1], None, False),
    ],
)
def test_claims_of_a_complete_field_are_checked(n, finish, starters, ok):
    r = make_race(finish=finish, n=n)
    r.official_starters = starters
    assert field_is_complete(r) is ok


def test_a_false_claim_is_downgraded_and_reported(s, load):
    r = make_race(finish=FINISH[:5], n=5)
    r.official_starters = 9
    load(r)
    assert s.scalar(select(Race.coverage).where(Race.provider == "test")) is Coverage.UNVERIFIED
    checks = s.scalars(select(DataQualityIssue.check_name).where(DataQualityIssue.provider == "test")).all()
    assert "field_not_verified" in checks


def test_scratched_runners_do_not_count_as_starters():
    r = make_race(finish=FINISH)
    r.runners[7].scratched_at, r.official_starters = r.known_at, 7
    r.runners[7].finish_position = None
    assert field_is_complete(r)


def test_the_same_race_from_two_sources_is_reported(s, load):
    load(make_race(finish=FINISH))
    other = Card(make_race("OTHER-ID", finish=FINISH))
    other.key = "test2"
    ingest_races(s, other)
    run_checks(s)
    issue = s.scalars(select(DataQualityIssue).where(DataQualityIssue.check_name == "same_race_from_two_sources")).one()
    assert issue.provider == "test + test2" and issue.affected == 1


# --- the supplied pack ---------------------------------------------------------------------------

COLUMNS = (
    "race_id,race_date,race_name,track,country,breed,distance_furlongs,surface,race_class,purse_usd,results_source_url,"
    "finish_position,horse,jockey,trainer,runner_finish_time_seconds,race_year,coverage_level,purse_currency"
).split(",")


@pytest.fixture
def pack(tmp_path):
    def row(**kw):
        base = dict.fromkeys(COLUMNS, "")
        base.update(country="USA", breed="Thoroughbred", distance_furlongs="8", race_year="2030", **kw)
        return base

    q = {"race_id": "Q", "race_date": "2030-02-01", "race_name": "Prep", "track": "Oak"}
    rows = [
        row(**q, horse="Alpha (JPN)", finish_position="1", coverage_level="TOP_FINISHERS_ONLY"),
        row(**q, horse="Bravo", finish_position="2", coverage_level="TOP_FINISHERS_ONLY"),
        row(race_id="W", race_name="Derby", track="Elm", horse="Alpha", finish_position="1",
            coverage_level="WINNER_ONLY", runner_finish_time_seconds="110.5"),
        row(race_id="S", race_date="2030-05-01", race_name="Starter", track="Oak", horse="Alpha",
            finish_position="1", coverage_level="STARTER_AS_PROVIDED"),
    ]  # fmt: skip
    with (tmp_path / FILE).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return tmp_path


def test_pack_keeps_the_three_kinds_of_record_apart(s, pack):
    assert ingest_races(s, RegionalIndexProvider(pack)) == 1  # the repeated starter race is not loaded again
    race = s.scalars(select(Race).where(Race.provider == "regional_index")).one()
    assert (race.external_id, race.coverage) == ("Q", Coverage.TOP_FINISHERS)
    ref = s.scalars(select(ReferenceResult)).one()
    assert (ref.external_id, ref.finish_time_s) == ("W", 110.5)
    assert load_frame(s, "regional_index").empty
    ingest_races(s, RegionalIndexProvider(pack))
    assert s.scalar(select(func.count(ReferenceResult.id))) == 1


def test_a_horse_has_one_record_across_both_owner_files(s, pack):
    assert horse_key("Alpha (JPN)") == horse_key("alpha")
    ingest_races(s, RegionalIndexProvider(pack))
    other = Card(make_race(finish=FINISH))
    other.identity = "wikipedia"
    ingest_races(s, other)
    q = select(func.count(Horse.id)).where(Horse.provider == "wikipedia", Horse.external_id == "alpha")
    assert s.scalar(q) == 1


# --- raw store -----------------------------------------------------------------------------------


def test_raw_records_are_kept_exactly_and_cannot_be_changed(s, pack):
    p = RegionalIndexProvider(pack)
    ingest_races(s, p)
    doc = s.scalars(select(RawDocument).where(RawDocument.provider == "regional_index")).one()
    assert raw.load(doc.stored_as) == (pack / FILE).read_bytes()
    path = raw.root() / doc.stored_as
    path.chmod(0o644)
    path.write_bytes(__import__("gzip").compress(b"changed"))
    with pytest.raises(ValueError, match="altered"):
        raw.load(doc.stored_as)
    with pytest.raises(DBAPIError, match="cannot be changed"):
        s.execute(text("UPDATE raw_documents SET location = 'x'"))
