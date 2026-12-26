"""Copies source rows into the application database. Running it again with the same data changes nothing."""

import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from localops import logs
from localops.db.models import (
    ClientRow,
    EvalLabel,
    GoogleLocation,
    IngestRun,
    ListingRow,
    LocationRow,
    OfferRow,
    ReviewRow,
)
from localops.domain.enums import DataSource, Mapping
from localops.domain.models import Client, Listing, Location, Offer, Review

# Parents before children, so foreign keys hold.
TABLES = {
    "clients": (ClientRow, Client),
    "locations": (LocationRow, Location),
    "listings": (ListingRow, Listing),
    "reviews": (ReviewRow, Review),
    "offers": (OfferRow, Offer),
}


def content_hash(row: dict[str, Any]) -> str:
    canonical = json.dumps(row, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def check_offer_locations(data: dict[str, list[dict[str, Any]]]) -> None:
    """The source declares no foreign keys, so array references are checked here."""
    owner = {row["location_id"]: row["client_id"] for row in data["locations"]}
    for offer in data["offers"]:
        for location_id in offer["location_ids"]:
            if owner.get(location_id) != offer["client_id"]:
                raise ValueError(f"Offer {offer['offer_id']} names {location_id}, which is not its client's")


def save_snapshot(session: Session, data: dict[str, list[dict[str, Any]]], is_local: bool = False) -> IngestRun:
    """`is_local` is for a client that was added by hand. Neither kind can overwrite the other."""
    started = time.monotonic()
    check_offer_locations(data)
    ours = [row["client_id"] for row in data["clients"]]
    taken = session.scalars(
        select(ClientRow.client_id).where(ClientRow.client_id.in_(ours), ClientRow.is_local != is_local)
    ).all()
    if taken:
        raise ValueError(f"Another client already has the ID {', '.join(taken)}")
    run = IngestRun(rows_read={}, rows_changed={})
    session.add(run)
    read, changed = {}, {}
    for name, (table, model) in TABLES.items():
        rows = []
        for raw in data[name]:
            model.model_validate(raw)  # rejects bad types before anything is stored
            rows.append({**raw, "content_hash": content_hash(raw)})
        read[name] = len(rows)
        changed[name] = _upsert(session, table, rows) if rows else 0
    session.execute(update(ClientRow).where(ClientRow.client_id.in_(ours)).values(is_local=is_local))
    _mark_withdrawn(session, ours, [row["offer_id"] for row in data["offers"]])
    run.rows_read, run.rows_changed = read, changed
    run.finished_at = datetime.now(UTC)
    logs.once_saved(session, "ingested", rows_read=read, rows_changed=changed, ms=logs.since(started))
    return run


def _mark_withdrawn(session: Session, client_ids: list[str], current: list[str]) -> None:
    """An offer that left the calendar stays on file, because old plans refer to it, but is not used again."""
    ours, listed = OfferRow.client_id.in_(client_ids), OfferRow.offer_id.in_(current)
    back, gone = OfferRow.withdrawn_at.is_not(None), OfferRow.withdrawn_at.is_(None)
    session.execute(update(OfferRow).where(ours, listed, back).values(withdrawn_at=None))
    session.execute(update(OfferRow).where(ours, ~listed, gone).values(withdrawn_at=func.now()))


def _upsert(session: Session, table: Any, rows: list[dict[str, Any]]) -> int:
    key = table.__table__.primary_key.columns.keys()
    statement = insert(table).values(rows)
    updates = {c: statement.excluded[c] for c in rows[0] if c not in key}
    updates["ingested_at"] = func.now()
    statement = statement.on_conflict_do_update(
        index_elements=key,
        set_=updates,
        where=table.content_hash.is_distinct_from(statement.excluded.content_hash),
    ).returning(*[table.__table__.c[c] for c in key])
    return len(session.execute(statement).all())


def save_labels(session: Session, dataset: str, rows: list[dict[str, Any]]) -> int:
    values = [
        {"dataset": dataset, "item_id": r["item_id"], "data": {k: v for k, v in r.items() if k != "item_id"}}
        for r in rows
    ]
    statement = insert(EvalLabel).values(values)
    session.execute(
        statement.on_conflict_do_update(index_elements=["dataset", "item_id"], set_={"data": statement.excluded.data})
    )
    return len(values)


class Snapshot:
    """Everything the engines need, loaded once per run.

    Imported listings are matched against every imported client, so none can be claimed by the wrong one. A client
    that is connected to Google is loaded alone, with only the listings that an admin has confirmed to be theirs.
    """

    def __init__(self, session: Session, client_id: str | None = None) -> None:
        client = session.get_one(ClientRow, client_id) if client_id else None
        live = client is not None and client.data_source == DataSource.GOOGLE
        chosen = ClientRow.client_id == client_id if live else ~ClientRow.is_local
        ours = select(ClientRow.client_id).where(chosen)
        self.confirmed: dict[str, str] = self._confirmed(session, client_id) if live else {}
        listed = ListingRow.listing_id.in_(self.confirmed) if live else ListingRow.google_location_id.is_(None)
        usable = select(ListingRow.listing_id).where(listed)

        def load(name: str, order: str, *where: Any) -> list[Any]:
            table, model = TABLES[name]
            rows = session.scalars(select(table).where(*where).order_by(getattr(table, order)))
            return [model.model_validate(row) for row in rows]

        self.clients: dict[str, Client] = {c.client_id: c for c in load("clients", "client_id", chosen)}
        self.locations: list[Location] = load("locations", "location_id", LocationRow.client_id.in_(ours))
        self.listings: list[Listing] = load("listings", "listing_id", listed)
        still_there = (ReviewRow.gone_at.is_(None), ReviewRow.cleared_at.is_(None))
        self.reviews: list[Review] = load("reviews", "review_id", ReviewRow.listing_id.in_(usable), *still_there)
        current = (OfferRow.client_id.in_(ours), OfferRow.withdrawn_at.is_(None))
        self.offers: list[Offer] = load("offers", "offer_id", *current)

    @staticmethod
    def _confirmed(session: Session, client_id: str) -> dict[str, str]:
        """Which official location each Google listing belongs to, as an admin decided."""
        rows = session.execute(
            select(ListingRow.listing_id, GoogleLocation.location_id)
            .join(GoogleLocation, GoogleLocation.id == ListingRow.google_location_id)
            .where(
                GoogleLocation.client_id == client_id,
                GoogleLocation.mapping == Mapping.CONFIRMED,
                ListingRow.gone_at.is_(None),
                ListingRow.cleared_at.is_(None),
            )
        )
        return dict(rows.all())
