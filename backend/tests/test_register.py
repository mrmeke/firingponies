"""The source register: complete, honest about rights, and consistent with the providers that exist."""

from firingponies.ingest.register import FIELDS, OWNER, SOURCES, render, rows, store
from firingponies.orm import DataSource
from firingponies.providers.registry import ADAPTERS


def test_every_connector_is_in_the_register():
    assert set(ADAPTERS) <= {r["key"] for r in rows()}


def test_each_entry_says_what_the_brief_asks_for():
    must = ("name", "licence", "coverage", "disciplines", "dates", "fields", "update_frequency", "cost", "status")
    assert all(len(x) == len(FIELDS) for x in SOURCES)
    for r in rows():
        assert all(r[k] for k in must), r["key"]


def test_authorisation_is_recorded_as_the_owners_statement_and_never_overrides_a_refusal():
    by_key = {r["key"]: r for r in rows()}
    assert by_key["pmu_history"]["authorisation"] == OWNER and "no written agreement" in OWNER.lower()
    assert all(r["authorisation"] is None for r in rows() if r["status"] == "rejected")


def test_register_is_stored_and_printed(s):
    assert store(s) == store(s) == s.query(DataSource).count()
    page = render(s)
    assert "**Status**: Must not be used" in page and "Platform owner" in page
