"""Synthetic records. Tests never use the source database or real client data."""

from datetime import UTC, date, datetime

from localops.domain.models import DAYS, Client, Listing, Location, Offer, Review

AS_OF = date(2026, 12, 24)
HOURS = {day: "09:00-18:00" for day in DAYS}


def client(**changes) -> Client:
    values = {
        "client_id": "T1",
        "client_name": "Teal Bakery",
        "brand_voice": "Warm and simple. One emoji max.",
        "never_say": ["cheap", "guarantee"],
        "escalation_contact": "ops@example.test",
    }
    return Client(**values | changes)


def location(**changes) -> Location:
    values = {
        "location_id": "T1-01",
        "client_id": "T1",
        "name": "Teal Bakery – Riverside",
        "address": "10 90 Feet Road, Riverside, Bengaluru 560901",
        "phone": "+91 80 5550 0001",
        "hours": HOURS,
        "categories": ["Bakery", "Cafe"],
        "website": "https://tealbakery.example/riverside",
        "status": "open",
    }
    return Location(**values | changes)


def other_location(**changes) -> Location:
    values = {
        "location_id": "T1-02",
        "name": "Teal Bakery – Hilltop",
        "address": "4 Lake Road, Hilltop, Bengaluru 560902",
        "phone": "+91 80 5550 0002",
        "website": "https://tealbakery.example/hilltop",
    }
    return location(**values | changes)


def listing(**changes) -> Listing:
    """A listing that matches `location()` exactly. Its ID deliberately says nothing useful."""
    source = location()
    values = {
        "listing_id": "ggl-7f3a",
        "name": source.name,
        "address": source.address,
        "phone": source.phone,
        "hours": source.hours,
        "holiday_hours": None,
        "categories": source.categories,
        "website": source.website,
        "photo_count": 20,
        "last_photo_date": date(2026, 12, 1),
        "verified": True,
    }
    return Listing(**values | changes)


def review(**changes) -> Review:
    values = {
        "review_id": "rv-1",
        "listing_id": "ggl-7f3a",
        "rating": 5,
        "text": "Lovely bread.",
        "author": "Asha Example",
        "posted_at": datetime(2026, 12, 20, 9, tzinfo=UTC),
        "replied": False,
    }
    return Review(**values | changes)


def offer(**changes) -> Offer:
    values = {
        "offer_id": "of-1",
        "client_id": "T1",
        "location_ids": ["T1-01"],
        "title": "Rye week",
        "details": "Up to 30% off selected rye loaves.",
        "start_date": date(2026, 12, 28),
        "end_date": date(2027, 1, 10),
    }
    return Offer(**values | changes)
