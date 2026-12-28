from datetime import UTC, datetime, timedelta

import pytest
from conftest import make_race
from sqlalchemy import select

from firingponies.news.extract import extract
from firingponies.news.service import ingest_news
from firingponies.orm import Horse, NewsClaim, NewsItem, Verification
from firingponies.providers.base import NewsProvider, NewsRecord

T = datetime(2030, 5, 1, 12, tzinfo=UTC)


def one(title, official=False):
    claims = extract(title, None, official)
    assert len(claims) == 1, claims
    return claims[0]


@pytest.mark.parametrize(
    ("title", "category", "subject", "polarity"),
    [
        ("Silver Arrow scratched from Saturday feature", "scratch", "Silver Arrow", 1),
        ("Silver Arrow has been withdrawn", "scratch", "Silver Arrow", 1),
        ("Trainer says Silver Arrow will run in the Test Stakes", "scratch", "Silver Arrow", -1),
        ("Silver Arrow to miss Test Stakes", "scratch", "Silver Arrow", 1),
        ("Queen of Spades adds blinkers for Friday", "equipment", "Queen of Spades", 1),
        ("Silver Arrow has not been scratched", "scratch", "Silver Arrow", -1),
        ("Silver Arrow was badly injured in training", "injury", "Silver Arrow", 1),
        ("Silver Arrow is not injured", "injury", "Silver Arrow", -1),
        ("Silver Arrow retired to stud", "retirement", "Silver Arrow", 1),
        ("J. Smith suspended 14 days", "suspension", "J. Smith", 1),
        ("Racing cancelled at Test Park", "cancellation", "Test Park", 1),
        ("Races taken off the turf at Test Park", "surface", "Test Park", 1),
    ],
)
def test_claims_are_read_from_headlines(title, category, subject, polarity):
    c = one(title)
    assert (c.category, c.subject, c.polarity, c.evidence) == (category, subject, polarity, title)


def test_wording_and_source_decide_how_far_a_claim_is_trusted():
    assert one("Silver Arrow scratched").verification is Verification.REPORTED
    assert one("Silver Arrow scratched", official=True).verification is Verification.OFFICIAL
    assert one("Silver Arrow is reportedly injured").verification is Verification.RUMOR
    # Hedged wording stays a rumour even when the source is official.
    assert one("Silver Arrow is likely injured", official=True).verification is Verification.RUMOR


def test_unrelated_headlines_make_no_claims():
    assert extract("Handle rises at summer meet", "Attendance was up four percent.", False) == []


class Feed(NewsProvider):
    key = "rss"
    name = "test"

    def __init__(self, *items):
        super().__init__()
        self.items = items

    def fetch_news(self):
        yield from self.items


def item(n, title, at=T, official=False):
    return NewsRecord(f"https://example.org/{n}", "Test", official, title, None, at)


def test_contradicting_claims_are_flagged_on_both_sides(s):
    assert ingest_news(s, Feed(item(1, "Silver Arrow scratched"), item(2, "Silver Arrow will run Saturday"))) == 2
    a, b = s.scalars(select(NewsClaim).join(NewsItem).order_by(NewsItem.url)).all()
    assert (a.conflicts_with, b.conflicts_with) == ([b.id], [a.id])


def test_old_news_about_a_different_race_is_not_a_conflict(s):
    ingest_news(s, Feed(item(1, "Silver Arrow scratched"), item(2, "Silver Arrow will run", T + timedelta(days=30))))
    assert all(c.conflicts_with == [] for c in s.scalars(select(NewsClaim)))


def test_the_same_story_is_stored_once(s):
    feed = Feed(item(1, "Silver Arrow scratched"))
    assert (ingest_news(s, feed), ingest_news(s, feed)) == (1, 0)


def test_horses_are_linked_only_when_the_name_is_unique(s, load):
    load(make_race())
    ingest_news(s, Feed(item(1, "Alpha scratched")))
    alpha = s.scalar(select(Horse.id).where(Horse.name == "Alpha"))
    assert s.scalars(select(NewsClaim)).one().horse_id == alpha
    s.add(Horse(provider="other", external_id="x", name="Bravo"))
    s.flush()
    ingest_news(s, Feed(item(2, "Bravo scratched")))
    assert s.scalars(select(NewsClaim).where(NewsClaim.subject == "Bravo")).one().horse_id is None
