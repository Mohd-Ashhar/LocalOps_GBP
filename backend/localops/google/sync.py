"""Copies what Google shows into LocalOps. The client's own records are never changed by it."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from localops.db.models import GoogleLocation, ListingRow
from localops.domain.enums import Mapping, MatchOutcome
from localops.domain.models import Location
from localops.google.client import Google
from localops.google.translate import changed_by_google, to_listing
from localops.ingest.snapshot import content_hash
from localops.listings.match import match_listing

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
