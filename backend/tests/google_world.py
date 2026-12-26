"""The mock Google with one invented bakery, which matches `factories.location()`."""

from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient

from mock_google.world import MockGoogle, Place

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
    def __init__(self) -> None:
        self.now = NOW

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
