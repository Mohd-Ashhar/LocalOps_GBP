"""Source data with gaps and mistakes in it. Whatever can be used is used, and the rest is named."""

from datetime import date

import pytest
from sqlalchemy import select

from localops.db.models import IngestRun, LocationRow, ReviewRow, WorkItem
from localops.domain.enums import RunStatus
from localops.domain.models import DAYS
from localops.ingest.snapshot import Snapshot, save_snapshot, tidy
from tests.factories import HOURS, listing, review
from tests.people import add_people, sign_in
from tests.test_runs import go
from tests.world import source_rows

SEASIDE = listing(
    listing_id="ggl-seaside",
    name="Teal Bakery – Seaside",
    address="1 Sea Road, Seaside, Bengaluru 560999",
    phone="+91 80 1111 1111",
    website="https://tealbakery.example/seaside",
)


def with_change(table: str, **change) -> dict[str, list[dict]]:
    """The example rows, with one change in the first row of one table."""
    rows = source_rows()
    rows[table][0] |= change
    return rows


@pytest.mark.parametrize(
    ("table", "field"),
    [
        *[("clients", field) for field in ("brand_voice", "never_say", "escalation_contact")],
        *[("locations", field) for field in ("address", "phone", "hours", "categories", "website", "status")],
        *[("listings", field) for field in ("name", "address", "phone", "hours", "categories", "website")],
        *[("listings", field) for field in ("photo_count", "last_photo_date", "verified", "holiday_hours")],
        *[("reviews", field) for field in ("text", "author", "replied")],
        *[("offers", field) for field in ("location_ids", "title", "details")],
    ],
)
def test_an_empty_field_never_stops_the_import(table, field):
    data = with_change(table, **{field: None})
    rows, set_aside = tidy(data)
    assert set_aside == []
    assert {name: len(items) for name, items in rows.items()} == {name: len(items) for name, items in data.items()}


@pytest.mark.parametrize(
    ("table", "change", "problem"),
    [
        ("reviews", {"rating": 9}, "rating"),
        ("reviews", {"listing_id": "nowhere"}, "not in the listings"),
        ("offers", {"end_date": date(2026, 1, 1)}, "ends before it starts"),
        ("offers", {"location_ids": ["T2-01"]}, "T2-01"),
    ],
)
def test_one_bad_review_or_offer_is_set_aside_with_its_reason(table, change, problem):
    data = with_change(table, **change)
    rows, (said,) = tidy(data)
    assert len(rows[table]) == len(data[table]) - 1
    assert said.startswith(next(iter(data[table][0].values())))
    assert problem in said


def test_a_reason_never_repeats_what_a_customer_wrote():
    _, (said,) = tidy(with_change("reviews", rating="my number is 98450"))
    assert "98450" not in said


@pytest.mark.parametrize("table", ["clients", "locations", "listings"])
def test_a_record_that_everything_depends_on_stops_the_import_and_is_named(table):
    rows = source_rows()
    key, name = list(rows[table][0])[:2]
    broken = "client_name" if table == "clients" else "hours"
    rows[table][0][broken] = 7
    with pytest.raises(ValueError, match=f"{rows[table][0][key]} in {table}: {broken}"):
        tidy(rows)


def test_hours_are_stored_in_one_way():
    rows, _ = tidy(with_change("locations", hours={"Monday-Sunday": "9 AM – 6 PM"}))
    assert rows["locations"][0]["hours"] == HOURS
    assert list(HOURS) == list(DAYS)


@pytest.mark.db
def test_messy_rows_are_saved_and_the_rest_is_reported(db):
    rows = with_change("locations", status="Temporarily closed", phone=None)
    rows["reviews"][0]["rating"] = 9
    with db() as session:
        first = save_snapshot(session, rows)
        assert len(first.set_aside) == 1
    with db() as session:
        again = save_snapshot(session, rows)
        assert set(again.rows_changed.values()) == {0}  # the same data again changes nothing
        place = session.get_one(LocationRow, "T1-01")
        assert (place.status, place.phone) == ("temporarily_closed", "")
        assert session.get(ReviewRow, "r-praise-1") is None
        assert len(session.scalars(select(IngestRun)).all()) == 2
        assert Snapshot(session).locations[0].is_closed


@pytest.mark.db
def test_a_whole_run_works_on_a_client_with_gaps(db):
    """No crash, no guess: what is missing becomes a question."""
    rows = source_rows()
    rows["clients"][0] |= {"brand_voice": None, "never_say": None}
    rows["locations"][1] |= {"phone": None, "website": None, "hours": None}
    rows["listings"].append(SEASIDE.model_dump())
    rows["reviews"].append(review(review_id="r-seaside", listing_id="ggl-seaside").model_dump())
    rows["offers"][0] |= {"details": None}
    with db() as session:
        save_snapshot(session, rows)
        add_people(session)
    status, _, _ = go(db)
    assert status is RunStatus.SUCCEEDED
    with db() as session:
        titles = session.scalars(select(WorkItem.title).where(WorkItem.client_id == "T1")).all()
        assert "Listing that fits no location" in titles
        assert not session.scalars(select(WorkItem).where(WorkItem.type == "post")).all()  # nothing to promote yet
    page = sign_in("csm").get("/api/v1/listings?client_id=T1").json()
    (stray,) = [row for row in page["listings"] if row["listing_id"] == "ggl-seaside"]
    assert (stray["match"], stray["score"]) == ("UNMATCHED", None)
    assert stray["findings"][0]["issue_type"] == "uncertain_match"
    assert "incomplete client record" in [advisory["topic"] for advisory in page["advisories"]]
