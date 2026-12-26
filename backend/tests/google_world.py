"""The mock Google with one invented bakery, which matches `factories.location()`."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from localops.db.models import GoogleLocation
from localops.domain.enums import RunStatus
from localops.google import publish
from localops.workflows.runner import claim_next, execute
from mock_google.world import MockGoogle, Place
from tests.people import sign_in
from tests.test_runs import go

NOW = datetime(2026, 12, 24, 6, tzinfo=UTC)
WEEK = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
RIVERSIDE, HILLTOP = "locations/101", "locations/102"


def every_day(opens: dict, closes: dict) -> dict:
    return {"periods": [{"openDay": day, "openTime": opens, "closeDay": day, "closeTime": closes} for day in WEEK]}


def profile(**changes) -> dict:
    """In Google's format, the same facts as `factories.location()`."""
    return {
        "title": "Teal Bakery – Riverside",
        "storefrontAddress": {
            "regionCode": "IN",
            "postalCode": "560901",
            "locality": "Bengaluru",
            "addressLines": ["10 90 Feet Road, Riverside"],
        },
        "phoneNumbers": {"primaryPhone": "080 5550 0001"},
        "websiteUri": "https://tealbakery.example/riverside",
        "categories": {
            "primaryCategory": {"name": "categories/gcid:bakery", "displayName": "Bakery"},
            "additionalCategories": [{"name": "categories/gcid:cafe", "displayName": "Cafe"}],
        },
        "regularHours": every_day({"hours": 9}, {"hours": 18}),
        "openInfo": {"status": "OPEN"},
    } | changes


def hilltop(**changes) -> dict:
    return (
        profile(
            title="Teal Bakery – Hilltop",
            storefrontAddress={
                "regionCode": "IN",
                "postalCode": "560902",
                "locality": "Bengaluru",
                "addressLines": ["4 Lake Road", "Hilltop"],
            },
            phoneNumbers={"primaryPhone": "+91 80 5550 0002"},
            websiteUri="https://tealbakery.example/hilltop",
        )
        | changes
    )


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **time) -> None:
        self.now += timedelta(**time)


def mock_google() -> tuple[MockGoogle, Place]:
    google = MockGoogle(Clock())
    google.add_account()
    place = google.add_place(RIVERSIDE, **profile())
    place.photos = [f"2026-12-{day:02}T08:00:00Z" for day in range(1, 21)]
    return google, place


def add_hilltop(google: MockGoogle) -> Place:
    """The second shop, which matches `factories.other_location()`."""
    place = google.add_place(HILLTOP, **hilltop())
    place.photos = [f"2026-12-{day:02}T08:00:00Z" for day in range(1, 21)]
    return place


def web(google: MockGoogle) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(google.handle))


def at_google(google: MockGoogle, address: str, decision: str = "allow") -> str:
    """What the person does on Google's page. Returns the address that Google sends the browser back to."""
    answer = google.handle(httpx.Request("GET", f"{address}&decision={decision}"))
    return answer.headers["location"].removeprefix("http://localhost:3000")


def connect(admin: TestClient, google: MockGoogle, client_id: str = "T1", decision: str = "allow") -> str:
    """The whole way to Google and back. Returns the page the person ends on."""
    address = admin.post(f"/api/v1/clients/{client_id}/google").json()["address"]
    return admin.get(at_google(google, address, decision), follow_redirects=False).headers["location"]


def read_from_google(db, client_id: str = "T1") -> tuple[RunStatus, uuid.UUID]:
    """One sync, and the listing audit that follows it."""
    status, run_id, _ = go(db, client_id=client_id, parts=["google"])
    with db() as session:
        mine = claim_next(session)
    if mine:
        assert execute(mine, None) is RunStatus.SUCCEEDED
    return status, run_id


def profiles(db, client_id: str = "T1") -> dict[str, GoogleLocation]:
    with db() as session:
        return {row.name: row for row in session.scalars(select(GoogleLocation).filter_by(client_id=client_id))}


def decide(db, name: str, location_id: str | None, mapping: str = "confirmed", client_id: str = "T1"):
    """An admin says which official location a profile belongs to."""
    url = f"/api/v1/clients/{client_id}/google/locations/{profiles(db, client_id)[name].id}"
    return sign_in("admin").put(url, json={"mapping": mapping, "location_id": location_id})


def agree(client_id: str = "T1", agreed: bool = True):
    """An admin notes that the client wants its replies and posts published."""
    note = {"agreed": agreed, "note": "Agreed by e-mail on 2 December"}
    return sign_in("admin").put(f"/api/v1/clients/{client_id}/google/publishing", json=note)


def ask_to_publish(client: TestClient, item: str, version: int = 1, replace: bool = False):
    return client.post(f"/api/v1/work-items/{item}/publish", json={"version_no": version, "replace": replace})


def deliver(db) -> bool:
    """One step of the publisher. Returns whether anything was due."""
    with db() as session:
        mine = publish.claim_next(session)
    if mine:
        publish.work_on(mine)
    return mine is not None
