"""Reading locations and listings from Google, and auditing what customers really see."""

import pytest
from sqlalchemy import func, select

from localops.db.models import AdvisoryRow, AuditFinding, ClientRow, ListingRow, LocationRow, WorkflowRun
from localops.domain.enums import RunStatus
from localops.google.translate import address, changed_by_google, special_hours, to_listing, weekly_hours
from localops.workflows.runner import RunRefused
from tests.factories import HOURS, listing
from tests.google_world import (
    HILLTOP,
    RIVERSIDE,
    add_hilltop,
    connect,
    decide,
    every_day,
    mock_google,
    profile,
    profiles,
    read_from_google,
)
from tests.people import sign_in
from tests.test_runs import go

# --- Google's format ------------------------------------------------------------------------------


def test_a_profile_becomes_the_listing_we_already_know():
    _, place = mock_google()
    photos = [{"mediaFormat": "PHOTO", "createTime": at} for at in place.photos]
    photos.append({"mediaFormat": "VIDEO", "createTime": "2026-12-23T08:00:00Z"})
    found = to_listing(place.data, photos)
    same = listing(listing_id="G-101", phone="080 5550 0001", open_status="OPEN")
    assert found == same.model_copy(update={"last_photo_date": found.last_photo_date})
    assert str(found.last_photo_date) == "2026-12-20"


def test_an_empty_profile_stays_empty():
    found = to_listing({"name": "locations/5"})
    assert (found.name, found.address, found.phone, found.website, found.categories) == ("", "", "", "", [])
    assert (found.hours, found.holiday_hours, found.photo_count, found.last_photo_date) == ({}, None, 0, None)
    assert found.verified is False


def period(first: str, opens: dict, last: str, closes: dict) -> dict:
    return {"openDay": first, "openTime": opens, "closeDay": last, "closeTime": closes}


NINE, SIX, TEN_PM, TWO = {"hours": 9}, {"hours": 18}, {"hours": 22}, {"hours": 2}
ALWAYS = "00:00-00:00"


@pytest.mark.parametrize(
    ("periods", "expected"),
    [
        (every_day(NINE, SIX)["periods"], HOURS),
        ([period("MONDAY", NINE, "MONDAY", SIX)], {"mon": "09:00-18:00"}),
        ([period("FRIDAY", SIX, "SATURDAY", TWO)], {"fri": "18:00-02:00"}),
        ([period("FRIDAY", SIX, "FRIDAY", {"hours": 24})], {"fri": "18:00-00:00"}),
        ([period("FRIDAY", SIX, "SATURDAY", {})], {"fri": "18:00-00:00"}),
        (
            [
                period("MONDAY", {"hours": 17, "minutes": 30}, "MONDAY", TEN_PM),
                period("MONDAY", NINE, "MONDAY", {"hours": 13}),
            ],
            {"mon": "09:00-13:00 and 17:30-22:00"},
        ),
        ([period("SUNDAY", {}, "SUNDAY", {"hours": 24})], {"sun": ALWAYS}),
        ([period("MONDAY", {}, "MONDAY", {})], dict.fromkeys(HOURS, ALWAYS)),
        ([period("MONDAY", {}, "SUNDAY", {"hours": 24})], dict.fromkeys(HOURS, ALWAYS)),
        (
            [period("SATURDAY", NINE, "MONDAY", {"hours": 12})],
            {"sat": "09:00-00:00", "sun": ALWAYS, "mon": "00:00-12:00"},
        ),
    ],
)
def test_every_kind_of_opening_hours(periods, expected):
    assert weekly_hours({"periods": periods}) == dict.fromkeys(HOURS, "closed") | expected


def test_no_hours_are_not_the_same_as_closed():
    assert weekly_hours(None) == weekly_hours({}) == {}


def test_hours_for_single_dates():
    new_year = {"year": 2027, "month": 1, "day": 1}
    second = new_year | {"day": 2}
    given = {
        "specialHourPeriods": [
            {"startDate": second, "openTime": {"hours": 10}, "endDate": second, "closeTime": {"hours": 18}},
            {"startDate": new_year, "closed": True},
        ]
    }
    assert special_hours(given) == {"2027-01-01": "closed", "2027-01-02": "10:00-18:00"}
    assert special_hours({}) is None


def test_an_address_reads_like_the_client_record():
    parts = {"addressLines": ["4 Lake Road"], "sublocality": "Hilltop", "administrativeArea": "Karnataka"}
    assert address(parts | {"locality": "Bengaluru", "postalCode": "560902"}) == (
        "4 Lake Road, Hilltop, Bengaluru 560902"
    )
    assert address(None) == ""
    assert changed_by_google("title,phoneNumbers.primaryPhone,storefrontAddress.addressLines,labels") == [
        "address",
        "name",
        "phone",
    ]


# --- Finding the locations ------------------------------------------------------------------------

db_test = pytest.mark.db


def count(db, table, **filters) -> int:
    with db() as session:
        return session.scalar(select(func.count()).select_from(table).filter_by(**filters))


def issues(db) -> dict[str, AuditFinding]:
    """The findings of the newest listing audit."""
    with db() as session:
        newest = session.scalars(
            select(WorkflowRun.id).where(WorkflowRun.parts == ["listings"]).order_by(WorkflowRun.created_at.desc())
        ).first()
        return {f.issue_type: f for f in session.scalars(select(AuditFinding).filter_by(run_id=newest))}


@db_test
def test_a_profile_is_proposed_and_nothing_else_is_kept_until_an_admin_confirms(connected, google):
    add_hilltop(google)
    google.add_place("locations/999", title="Somebody else")
    status, _ = read_from_google(connected)
    assert status is RunStatus.SUCCEEDED
    found = profiles(connected)
    assert {name: (row.location_id, row.mapping) for name, row in found.items()} == {
        RIVERSIDE: ("T1-01", "proposed"),
        HILLTOP: ("T1-02", "proposed"),
        "locations/999": (None, "proposed"),
    }
    assert found[RIVERSIDE].match["agreeing"] == ["name", "address", "phone", "website"]
    assert found[RIVERSIDE].details is None
    assert "Feet Road" not in str([row.match for row in found.values()])
    assert count(connected, ListingRow) == 2  # the imported ones
    with connected() as session:
        assert session.get_one(ClientRow, "T1").data_source == "import"
        assert session.scalar(select(func.count()).select_from(WorkflowRun)) == 1  # nothing to audit yet


@db_test
def test_every_page_and_account_is_read_and_a_shared_location_counts_once(connected, google):
    google.add_account("accounts/2", "Group", "LOCATION_GROUP")
    for number in range(200, 205):
        google.add_place(f"locations/{number}", "accounts/2", title=f"Place {number}")
    google.places["accounts/2"][RIVERSIDE] = google.places["accounts/1"][RIVERSIDE]
    google.page_size = 2
    read_from_google(connected)
    found = profiles(connected)
    assert len(found) == 6
    assert found[RIVERSIDE].account == "accounts/1"
    assert found["locations/204"].account == "accounts/2"


@db_test
def test_only_an_admin_decides_and_only_for_the_clients_own_locations(connected, google):
    read_from_google(connected)
    url = f"/api/v1/clients/T1/google/locations/{profiles(connected)[RIVERSIDE].id}"
    body = {"mapping": "confirmed", "location_id": "T1-01"}
    for role in ("csm", "viewer"):
        assert sign_in(role).put(url, json=body).status_code == 403
    assert decide(connected, RIVERSIDE, "T2-01").json()["code"] == "unknown_location"
    assert decide(connected, RIVERSIDE, None).json()["code"] == "unknown_location"
    assert sign_in("admin").put(url.replace("/T1/", "/T2/"), json=body).status_code == 404
    seen = decide(connected, RIVERSIDE, "T1-01").json()
    assert (seen["data_source"], seen["locations"][0]["mapping"]) == ("google", "confirmed")


@db_test
def test_one_profile_belongs_to_one_client(connected, google):
    connect(sign_in("admin"), google, "T2")
    read_from_google(connected)
    read_from_google(connected, "T2")
    assert decide(connected, RIVERSIDE, "T1-01").status_code == 200
    assert decide(connected, RIVERSIDE, "T2-01", client_id="T2").json()["code"] == "google_location_taken"
    decide(connected, RIVERSIDE, None, mapping="ignored")
    assert decide(connected, RIVERSIDE, "T2-01", client_id="T2").status_code == 200


# --- Reading and auditing a listing ---------------------------------------------------------------


@db_test
def test_a_confirmed_listing_is_read_and_compared_with_the_clients_record(connected, google):
    google.places["accounts/1"][RIVERSIDE].data |= {
        "phoneNumbers": {"primaryPhone": "080 5550 9999"},
        "regularHours": every_day({"hours": 9}, {"hours": 17}),
    }
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    status, run_id = read_from_google(connected)
    assert status is RunStatus.SUCCEEDED
    found = issues(connected)
    assert found.keys() == {"phone_mismatch", "hours_mismatch", "missing_listing"}  # T1-02 is not on Google
    phone = found["phone_mismatch"]
    assert (phone.current_value, phone.correct_value, phone.severity) == (
        "080 5550 9999",
        "+91 80 5550 0001",
        "high",
    )
    assert "another Google account" in found["missing_listing"].suggested_fix
    with connected() as session:
        official = session.get_one(LocationRow, "T1-01")
        assert (official.phone, official.hours) == ("+91 80 5550 0001", HOURS)  # never overwritten
        row = session.get_one(ListingRow, "G-101")
        assert row.phone == "080 5550 9999"
        assert row.synced_at
    screen = sign_in("csm").get("/api/v1/listings?client_id=T1").json()["listings"]
    assert [one["listing_id"] for one in screen] == ["G-101", None]  # the second row is the missing one


@db_test
def test_nothing_is_called_missing_while_a_profile_waits_for_a_decision(connected, google):
    add_hilltop(google)
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    read_from_google(connected)
    assert issues(connected) == {}
    assert count(connected, AdvisoryRow, topic="Google profile not linked", location_id="T1-02") == 1
    decide(connected, HILLTOP, None, mapping="ignored")
    read_from_google(connected)
    assert issues(connected).keys() == {"missing_listing"}


@db_test
def test_customers_see_what_google_changed_and_nobody_undoes_it_blindly(connected, google):
    place = google.places["accounts/1"][RIVERSIDE]
    place.data["metadata"]["hasGoogleUpdated"] = True
    place.google_updates = {"phoneNumbers": {"primaryPhone": "080 5550 1234"}}
    add_hilltop(google)
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    decide(connected, HILLTOP, "T1-02")
    read_from_google(connected)
    finding = issues(connected)["phone_mismatch"]
    assert finding.current_value == "080 5550 1234"
    assert finding.evidence["changed_by_google"] is True
    assert finding.confirm_with_client is True
    assert finding.suggested_fix.startswith("Google changed this itself")


@db_test
@pytest.mark.parametrize(
    ("official", "on_google", "issue"),
    [
        ("open", "OPEN", None),
        ("open", "CLOSED_TEMPORARILY", "shown_as_closed"),
        ("closed", "OPEN", "closed_still_listed"),
        ("closed", "CLOSED_PERMANENTLY", None),
    ],
)
def test_open_and_closed_are_compared(connected, google, official, on_google, issue):
    google.places["accounts/1"][RIVERSIDE].data["openInfo"] = {"status": on_google}
    add_hilltop(google)
    with connected() as session:
        session.get_one(LocationRow, "T1-01").status = official
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    decide(connected, HILLTOP, "T1-02")
    read_from_google(connected)
    assert set(issues(connected)) == ({issue} if issue else set())


@db_test
def test_two_profiles_for_one_location_are_a_duplicate(connected, google):
    google.add_place("locations/103", **profile(title="Teal Bakery Riverside", websiteUri="https://old.example"))
    add_hilltop(google)
    read_from_google(connected)
    for name, location_id in ((RIVERSIDE, "T1-01"), ("locations/103", "T1-01"), (HILLTOP, "T1-02")):
        decide(connected, name, location_id)
    read_from_google(connected)
    found = issues(connected)
    assert found.keys() == {"duplicate_listing"}
    assert (found["duplicate_listing"].listing_id, found["duplicate_listing"].evidence["primary"]) == (
        "G-103",
        "G-101",
    )


@db_test
def test_a_profile_that_disappears_is_noticed_and_can_come_back(connected, google):
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    read_from_google(connected)
    place = google.places["accounts/1"].pop(RIVERSIDE)
    read_from_google(connected)
    assert profiles(connected)[RIVERSIDE].gone_at
    assert set(issues(connected)) == set()  # with no profile left, it may just be the wrong account
    google.places["accounts/1"][RIVERSIDE] = place
    read_from_google(connected)
    assert profiles(connected)[RIVERSIDE].gone_at is None
    assert "phone_mismatch" not in issues(connected)
    assert count(connected, ListingRow, listing_id="G-101", gone_at=None) == 1


@db_test
def test_reading_twice_changes_nothing(connected, google):
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    for _ in range(2):
        read_from_google(connected)
    assert len(profiles(connected)) == 1
    assert count(connected, ListingRow) == 3
    queue = sign_in("csm").get("/api/v1/work-items?client_id=T1").json()["items"]
    assert [item["current_version"] for item in queue] == [1]


# --- When it goes wrong ---------------------------------------------------------------------------


@db_test
def test_a_list_that_stops_halfway_marks_nothing_as_gone(connected, google):
    add_hilltop(google)
    read_from_google(connected)
    google.page_size = 1
    google.fail("/accounts/1/locations", 400, times=9, skip=1)
    status, run_id = read_from_google(connected)
    assert status is RunStatus.FAILED
    assert [row.gone_at for row in profiles(connected).values()] == [None, None]
    with connected() as session:
        assert "Google refused the request" in session.get_one(WorkflowRun, run_id).error


@db_test
def test_one_location_that_fails_does_not_stop_the_others(connected, google):
    add_hilltop(google)
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    decide(connected, HILLTOP, "T1-02")
    google.fail(f"{RIVERSIDE}/media", 403, times=9, code="PERMISSION_DENIED")
    status, _ = read_from_google(connected)
    assert status is RunStatus.PARTIAL
    found = profiles(connected)
    assert found[RIVERSIDE].problem == "The connected Google account may not do this for this location"
    assert found[HILLTOP].problem is None
    assert count(connected, ListingRow, listing_id="G-102") == 1


@db_test
def test_an_ended_permission_stops_the_run_with_what_to_do(connected, google):
    google.revoke_everything()
    status, run_id = read_from_google(connected)
    assert status is RunStatus.FAILED
    with connected() as session:
        assert session.get_one(WorkflowRun, run_id).error.startswith("Google no longer accepts this connection")
    with pytest.raises(RunRefused, match="Connect this client"):
        go(connected, parts=["google"])


@db_test
def test_the_sync_runs_alone_and_only_for_a_connected_client(connected, google):
    csm = sign_in("csm")
    body = {"client_id": "T1", "as_of": "2026-12-24", "parts": ["google", "listings"]}
    assert "Read from Google first" in csm.post("/api/v1/runs", json=body).json()["message"]
    assert csm.post("/api/v1/runs", json=body | {"parts": ["google"]}).status_code == 201
    other = sign_in("admin").post("/api/v1/runs", json=body | {"parts": ["google"], "client_id": "T2"})
    assert other.json()["message"] == "Connect this client to Google first"


@db_test
def test_the_imported_clients_are_untouched(connected, google):
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    read_from_google(connected)
    status, run_id, _ = go(connected, client_id="T2", parts=["listings"])
    assert status is RunStatus.SUCCEEDED
    with connected() as session:
        assert session.scalars(select(AuditFinding).filter_by(run_id=run_id)).all() == []
