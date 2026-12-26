"""A client that is not in the Passionfruit data, and what it may not disturb."""

import pytest
import yaml
from sqlalchemy import select
from typer.testing import CliRunner

from localops.cli import app
from localops.db.models import ClientRow, OfferRow
from localops.domain.enums import IssueType, MatchOutcome
from localops.domain.models import FromGoogle
from localops.ingest.own_client import read_client_file
from localops.ingest.snapshot import Snapshot, save_snapshot
from localops.listings.audit import audit
from localops.listings.match import match_all
from tests.factories import AS_OF, HOURS, listing, location, other_location
from tests.world import load_world, source_rows

FILE = {
    "client": {
        "client_id": "OWN",
        "client_name": "Olive Studio",
        "brand_voice": "Plain and friendly.",
        "never_say": ["cheapest"],
        "escalation_contact": "owner@example.test",
    },
    "locations": [
        {
            "location_id": "OWN-1",
            "name": "Olive Studio",
            "address": "",
            "phone": "+91 80 5550 0100",
            "hours": HOURS,
            "categories": ["Design agency"],
            "website": "https://olive.example",
            "status": "open",
        }
    ],
    "offers": [
        {
            "offer_id": "OWN-O1",
            "location_ids": ["OWN-1"],
            "title": "Open day",
            "details": "Meet the team, 10:00 to 16:00.",
            "start_date": "2027-01-10",
            "end_date": "2027-01-10",
        }
    ],
}


@pytest.fixture
def write(tmp_path):
    def write(**changes):
        path = tmp_path / "client.yaml"
        path.write_text(yaml.safe_dump(FILE | changes))
        return path

    return write


def test_a_complete_file_is_read(write):
    data = read_client_file(write())
    assert data["locations"][0]["client_id"] == "OWN" == data["offers"][0]["client_id"]
    assert data["listings"] == data["reviews"] == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"hours": HOURS | {"mon": "nine to five"}}, "09:00-18:00"),
        ({"hours": {"mon": "09:00-18:00"}}, "09:00-18:00"),
        ({"status": "maybe"}, "open or closed"),
        ({"phone": None}, "phone"),
    ],
)
def test_a_mistake_is_named(write, change, problem):
    with pytest.raises(ValueError, match=problem):
        read_client_file(write(locations=[FILE["locations"][0] | change]))


@pytest.mark.parametrize("change", [{"locations": []}, {"client": None}, {"clients": []}])
def test_a_file_that_is_not_a_client_is_refused(write, change):
    with pytest.raises(ValueError):
        read_client_file(write(**change))


@pytest.mark.db
def test_the_two_kinds_of_client_leave_each_other_alone(db, write):
    load_world(db)
    result = CliRunner().invoke(app, ["add-client", str(write())])
    assert result.exit_code == 0, result.output
    load_world(db)  # a new import must not withdraw the offers of a client it does not know
    with db() as session:
        withdrawn = session.scalars(select(OfferRow.offer_id).where(OfferRow.withdrawn_at.is_not(None))).all()
        assert withdrawn == []
        assert session.get_one(ClientRow, "OWN").is_local
        imported = Snapshot(session)
        assert "OWN" not in imported.clients
        assert {place.client_id for place in imported.locations} == {"T1", "T2"}
    CliRunner().invoke(app, ["add-client", str(write(offers=[]))])
    with db() as session:
        withdrawn = session.scalars(select(OfferRow.offer_id).where(OfferRow.withdrawn_at.is_not(None))).all()
        assert withdrawn == ["OWN-O1"]


@pytest.mark.db
def test_an_id_cannot_be_taken_over(db, write):
    load_world(db)
    taken = FILE["client"] | {"client_id": "T1"}
    result = CliRunner().invoke(app, ["add-client", str(write(client=taken))])
    assert result.exit_code == 1
    assert "already has the ID T1" in result.output
    with db() as session:
        assert session.get_one(ClientRow, "T1").client_name == "Teal Bakery"
    CliRunner().invoke(app, ["add-client", str(write())])
    rows = source_rows()
    rows["clients"].append(FILE["client"])
    with pytest.raises(ValueError, match="OWN"), db() as session:
        save_snapshot(session, rows)


# --- Matching -------------------------------------------------------------------------------------


def test_a_business_without_a_public_address_is_compared_on_the_rest():
    private = location(address="")
    (match,) = match_all([listing(address="")], [private])
    assert (match.outcome, match.agreeing) == (MatchOutcome.MATCHED, ["name", "phone", "website"])
    result = audit([listing(address="")], [private], [], {}, AS_OF)
    assert result.findings == []
    assert result.scores[0].components["address"] is None
    (weaker,) = match_all([listing(address="", phone="+91 80 5550 9999")], [private])
    assert weaker.outcome is MatchOutcome.AMBIGUOUS  # a missing address never counts as one that agrees


def test_what_a_person_confirmed_wins_over_the_details():
    odd = listing(name="Teal Bakery – Hilltop", phone="+91 80 5550 9999", website="https://other.example")
    places = [location(), other_location()]
    (guess,) = match_all([odd], places)
    assert guess.outcome is not MatchOutcome.MATCHED
    (match,) = match_all([odd], places, confirmed={odd.listing_id: "T1-01"})
    assert (match.outcome, match.location_id, match.agreeing) == (MatchOutcome.MATCHED, "T1-01", ["address"])
    assert match.reason == "Confirmed by a person. 1 of 4 details agree"
    found = audit([odd], places, [], {}, AS_OF, FromGoogle(confirmed={odd.listing_id: "T1-01"})).findings
    assert {f.issue_type for f in found if f.location_id == "T1-01"} == {
        IssueType.NAME,
        IssueType.PHONE,
        IssueType.WEBSITE,
    }


def test_two_confirmed_listings_for_one_location_are_a_duplicate():
    second = listing(listing_id="ggl-copy", phone="+91 80 5550 9999")
    matches = match_all([listing(), second], [location()], confirmed={"ggl-7f3a": "T1-01", "ggl-copy": "T1-01"})
    assert [m.outcome for m in matches] == [MatchOutcome.MATCHED, MatchOutcome.DUPLICATE_CANDIDATE]
