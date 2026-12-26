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
    IngestRun,
    ListingRow,
    LocationRow,
    OfferRow,
    ReviewRow,
)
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


def save_snapshot(session: Session, data: dict[str, list[dict[str, Any]]]) -> IngestRun:
    started = time.monotonic()
    check_offer_locations(data)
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
    _mark_withdrawn(session, [row["offer_id"] for row in data["offers"]])
    run.rows_read, run.rows_changed = read, changed
    run.finished_at = datetime.now(UTC)
    logs.once_saved(session, "ingested", rows_read=read, rows_changed=changed, ms=logs.since(started))
    return run


def _mark_withdrawn(session: Session, current: list[str]) -> None:
    """An offer that left the calendar stays on file, because old plans refer to it, but is not used again."""
    listed = OfferRow.offer_id.in_(current)
    session.execute(update(OfferRow).where(listed, OfferRow.withdrawn_at.is_not(None)).values(withdrawn_at=None))
    session.execute(update(OfferRow).where(~listed, OfferRow.withdrawn_at.is_(None)).values(withdrawn_at=func.now()))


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
    """Everything the engines need, loaded once per run."""

    def __init__(self, session: Session) -> None:
        def load(name: str, order: str, *where: Any) -> list[Any]:
            table, model = TABLES[name]
            rows = session.scalars(select(table).where(*where).order_by(getattr(table, order)))
            return [model.model_validate(row) for row in rows]

        self.clients: dict[str, Client] = {c.client_id: c for c in load("clients", "client_id")}
        self.locations: list[Location] = load("locations", "location_id")
        self.listings: list[Listing] = load("listings", "listing_id")
        self.reviews: list[Review] = load("reviews", "review_id")
        self.offers: list[Offer] = load("offers", "offer_id", OfferRow.withdrawn_at.is_(None))
