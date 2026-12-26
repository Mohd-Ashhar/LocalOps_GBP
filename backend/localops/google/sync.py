"""Copies what Google shows into LocalOps. The client's own records are never changed by it."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from localops.db.models import GoogleLocation, ListingRow, ReviewRow
from localops.domain.enums import Mapping, MatchOutcome
from localops.domain.models import Location
from localops.google.client import Google
from localops.google.translate import changed_by_google, listing_id, to_listing, to_review
from localops.ingest.snapshot import content_hash
from localops.listings.match import match_listing
from localops.settings import load_config

Found = dict[str, tuple[list[str], dict[str, Any]]]  # location: (its accounts, what Google says)


# --- Which locations there are --------------------------------------------------------------------


def find_locations(api: Google) -> Found:
    """Everything the connected person can manage. One location can be in several accounts."""
    found: Found = {}
    for account in api.accounts():
        for data in api.locations(account["name"]):
            accounts, _ = found.setdefault(data["name"], ([], data))
            accounts.append(account["name"])
    return found


def save_locations(session: Session, client_id: str, found: Found, official: list[Location]) -> dict[str, int]:
    """Notes what is new and what is gone. Until an admin has said whose a location is, only its name is kept."""
    now = datetime.now(UTC)
    rows = {
        row.name: row
        for row in session.scalars(
            select(GoogleLocation).where(GoogleLocation.client_id == client_id).with_for_update()
        )
    }
    for name, (accounts, data) in found.items():
        row = rows.get(name)
        if row is None:
            row = GoogleLocation(client_id=client_id, name=name, account=accounts[0], mapping=Mapping.PROPOSED)
            session.add(row)
        elif row.account not in accounts:
            row.account = accounts[0]
        row.title, row.last_seen_at, row.gone_at = data.get("title", ""), now, None
        if row.mapping == Mapping.PROPOSED:
            _propose(row, data, official)
    gone = [row for name, row in rows.items() if name not in found and row.gone_at is None]
    for row in gone:
        row.gone_at = now
        session.execute(update(ListingRow).where(ListingRow.google_location_id == row.id).values(gone_at=now))
    session.flush()
    return {"locations": len(found), "new": len(found.keys() - rows.keys()), "gone": len(gone)}


def _propose(row: GoogleLocation, data: dict[str, Any], official: list[Location]) -> None:
    """The same matching as for imported listings. It only suggests: an admin decides."""
    match = match_listing(to_listing(data), official)
    row.location_id = match.location_id if match.outcome is not MatchOutcome.UNMATCHED else None
    row.match = {
        "outcome": match.outcome,
        "agreeing": match.agreeing,
        "disagreeing": match.disagreeing,
        "reason": match.reason,
        "duplicate_on_google": bool((data.get("metadata") or {}).get("duplicateLocation")),
    }


# --- One confirmed location -----------------------------------------------------------------------


def read_listing(api: Google, account: str, name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The listing as customers see it, and what to remember about it. Google changes some profiles by itself."""
    data = api.location(name)
    metadata, changed = data.get("metadata") or {}, []
    if metadata.get("hasGoogleUpdated"):
        seen = api.seen_by_customers(name)
        changed = changed_by_google(seen.get("diffMask", ""))
        data = seen["location"] | {"name": name, "metadata": metadata}
    listing = to_listing(data, api.photos(f"{account}/{name}"))
    return listing.model_dump(), {"changed_by_google": changed, "maps": metadata.get("mapsUri")}


def save_listing(session: Session, row: GoogleLocation, values: dict[str, Any], details: dict[str, Any]) -> None:
    now = datetime.now(UTC)
    session.merge(
        ListingRow(
            **values,
            content_hash=content_hash(values),
            google_location_id=row.id,
            synced_at=now,
            gone_at=None,
            cleared_at=None,
        )
    )
    row.details, row.synced_at, row.problem = details, now, None


# --- Its reviews ----------------------------------------------------------------------------------


def read_reviews(api: Google, row: GoogleLocation) -> tuple[list[dict[str, Any]], bool]:
    """Reviews that are new or were changed, newest first. Once a week it reads all of them, because only a full
    list shows which ones were deleted, and which ones someone answered outside LocalOps."""
    age = timedelta(days=load_config("google")["read_all_reviews_every_days"])
    last_full = row.reviews_complete_at
    everything = last_full is None or datetime.now(UTC) - last_full > age
    found = []
    for data in api.reviews(f"{row.account}/{row.name}"):
        review = to_review(data)
        if not everything and row.reviews_until and review["changed_at"] < row.reviews_until:
            break
        found.append(review)
    return found, everything


def keep_reviews(session: Session, reviews: list[dict[str, Any]]) -> None:
    fresh = {"synced_at": datetime.now(UTC), "gone_at": None, "cleared_at": None}
    rows = [review | {"content_hash": content_hash(review)} | fresh for review in reviews]
    statement = insert(ReviewRow).values(rows)
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["review_id"],
            set_={column: statement.excluded[column] for column in rows[0] if column != "review_id"},
        )
    )


def save_reviews(
    session: Session, row: GoogleLocation, found: list[dict[str, Any]], everything: bool
) -> dict[str, int]:
    """Reading the same review twice changes nothing: its ID comes from Google's own name for it."""
    now = datetime.now(UTC)
    # A review can move to another page while we read. Then it comes twice, and the first one is the newest.
    unique = {review["review_id"]: review for review in reversed(found)}
    if unique:
        keep_reviews(session, list(unique.values()))
        row.reviews_until = max(review["changed_at"] for review in unique.values())
    gone = 0
    if everything:
        row.reviews_complete_at = now
        missing = (
            ReviewRow.listing_id == listing_id(row.name),
            ReviewRow.gone_at.is_(None),
            ReviewRow.review_id.not_in(unique),
        )
        gone = session.execute(update(ReviewRow).where(*missing).values(gone_at=now)).rowcount
    return {"reviews": len(unique), "gone": gone, "all": everything}
