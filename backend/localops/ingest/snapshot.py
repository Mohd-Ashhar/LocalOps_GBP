"""Copies source rows into the application database. Running it again with the same data changes nothing."""

import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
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
from localops.domain.models import Client, FromGoogle, Listing, Location, Offer, Review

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


# An empty field in the source becomes a finding or a question for the client. It is no reason to stop.
BLANKS: dict[str, dict[str, Any]] = {
    "clients": {"brand_voice": "", "never_say": [], "escalation_contact": ""},
    "locations": {"address": "", "phone": "", "hours": {}, "categories": [], "website": "", "status": ""},
    "listings": {"name": "", "address": "", "phone": "", "hours": {}, "categories": [], "website": ""}
    | {"photo_count": 0, "verified": False},
    "reviews": {"text": "", "author": "", "replied": False},
    "offers": {"location_ids": [], "title": "", "details": ""},
}


def tidy(data: dict[str, list[dict[str, Any]]]) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Fills empty fields and writes hours in one way. Also returns the rows nobody could use, with the reason.

    One bad review or offer is set aside, so the rest still gets done. A client, location or listing that cannot be
    read stops the import, because everything else depends on it.
    """
    rows: dict[str, list[dict[str, Any]]] = {name: [] for name in TABLES}
    listings = {row["listing_id"] for row in data["listings"]}
    owner = {row["location_id"]: row["client_id"] for row in data["locations"]}
    set_aside = []
    for name, (table, model) in TABLES.items():
        key = table.__table__.primary_key.columns.keys()[0]
        for raw in data[name]:
            row = raw | {field: blank for field, blank in BLANKS[name].items() if raw.get(field) is None}
            try:
                clean = model.model_validate(row)
                if name == "reviews" and row["listing_id"] not in listings:
                    raise ValueError(f"it belongs to {row['listing_id']}, which is not in the listings")
                if name == "offers":
                    _check_offer(row, owner)
            except ValueError as error:  # a ValidationError is one too
                problem = _in_words(error)
                if name not in ("reviews", "offers"):
                    raise ValueError(f"{raw[key]} in {name}: {problem}") from None
                set_aside.append(f"{raw[key]}: {problem}")
                continue
            read = {field: getattr(clean, field) for field in model.model_fields if field in row}
            rows[name].append(row | read | {"content_hash": content_hash(raw)})
    return rows, set_aside


def _check_offer(row: dict[str, Any], owner: dict[str, str]) -> None:
    """The source declares no foreign keys, so the locations of an offer are checked here."""
    if row["end_date"] < row["start_date"]:
        raise ValueError("it ends before it starts")
    if strangers := [place for place in row["location_ids"] if owner.get(place) != row["client_id"]]:
        raise ValueError(f"it names {', '.join(strangers)}, which is not its client's")


def _in_words(error: ValueError) -> str:
    """Names the field, and never repeats the value: it can be a customer's words."""
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
    return str(error)


def save_snapshot(session: Session, data: dict[str, list[dict[str, Any]]], is_local: bool = False) -> IngestRun:
    """`is_local` is for a client that was added by hand. Neither kind can overwrite the other."""
    started = time.monotonic()
    data, set_aside = tidy(data)
    if is_local and set_aside:
        raise ValueError("; ".join(set_aside))
    ours = [row["client_id"] for row in data["clients"]]
    taken = session.scalars(
        select(ClientRow.client_id).where(ClientRow.client_id.in_(ours), ClientRow.is_local != is_local)
    ).all()
    if taken:
        raise ValueError(f"Another client already has the ID {', '.join(taken)}")
    run = IngestRun(rows_read={}, rows_changed={}, set_aside=set_aside)
    session.add(run)
    read, changed = {}, {}
    for name, (table, _) in TABLES.items():
        read[name] = len(data[name])
        changed[name] = _upsert(session, table, data[name]) if data[name] else 0
    session.execute(update(ClientRow).where(ClientRow.client_id.in_(ours)).values(is_local=is_local))
    if is_local:  # there is nowhere else its listings could come from
        session.execute(update(ClientRow).where(ClientRow.client_id.in_(ours)).values(data_source=DataSource.GOOGLE))
    _mark_withdrawn(session, ours, [row["offer_id"] for row in data["offers"]])
    run.rows_read, run.rows_changed = read, changed
    run.finished_at = datetime.now(UTC)
    counts = {"rows_read": read, "rows_changed": changed, "rows_set_aside": len(set_aside)}
    logs.once_saved(session, "ingested", **counts, ms=logs.since(started))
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
        self.google: FromGoogle | None = self._from_google(session, client_id) if live else None
        listed = ListingRow.google_location_id.is_(None)
        if self.google:
            listed = ListingRow.listing_id.in_(self.google.confirmed)
        usable = select(ListingRow.listing_id).where(listed)

        def load(name: str, order: str, *where: Any) -> list[Any]:
            table, model = TABLES[name]
            rows = session.scalars(select(table).where(*where).order_by(getattr(table, order)))
            return [model.model_validate(row) for row in rows]

        self.clients: dict[str, Client] = {c.client_id: c for c in load("clients", "client_id", chosen)}
        self.locations: list[Location] = load("locations", "location_id", LocationRow.client_id.in_(ours))
        self.listings: list[Listing] = load("listings", "listing_id", listed)
        still_there = (ReviewRow.listing_id.in_(usable), ReviewRow.gone_at.is_(None))
        self.reviews: list[Review] = load("reviews", "review_id", *still_there)
        current = (OfferRow.client_id.in_(ours), OfferRow.withdrawn_at.is_(None))
        self.offers: list[Offer] = load("offers", "offer_id", *current)

    @staticmethod
    def _from_google(session: Session, client_id: str) -> FromGoogle:
        """Which official location each Google listing belongs to, as an admin decided."""
        profiles = session.scalars(
            select(GoogleLocation).where(GoogleLocation.client_id == client_id, GoogleLocation.gone_at.is_(None))
        ).all()
        listed = dict(
            session.execute(
                select(ListingRow.google_location_id, ListingRow.listing_id).where(
                    ListingRow.google_location_id.in_([profile.id for profile in profiles]),
                    ListingRow.gone_at.is_(None),
                    ListingRow.cleared_at.is_(None),
                )
            ).all()
        )
        confirmed = [p for p in profiles if p.mapping == Mapping.CONFIRMED]
        read = {listed[p.id]: p for p in confirmed if p.id in listed}
        return FromGoogle(
            confirmed={key: profile.location_id for key, profile in read.items()},
            # Before the first sync nothing is known, so nothing may be called missing.
            undecided=not profiles or len(read) < len([p for p in profiles if p.mapping != Mapping.IGNORED]),
            changed={key: (profile.details or {}).get("changed_by_google", []) for key, profile in read.items()},
        )
