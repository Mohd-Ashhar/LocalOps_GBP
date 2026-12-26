"""Where an approved item would go: to one place on Google, or nowhere, because its data was only imported."""

import hashlib
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.db.models import (
    ClientRow,
    GoogleConnection,
    GoogleLocation,
    ListingRow,
    LocationRow,
    ReviewRow,
    WorkItem,
)
from localops.domain.enums import ConnectionState, DataSource, Mapping, WorkItemType
from localops.settings import get_settings

SIMULATED = "simulated"


@dataclass(frozen=True)
class Target:
    website: str  # the location's official page, which the button of a post opens
    mode: str = SIMULATED  # simulated, mock or live
    account: str = "accounts/{accountId}"
    location: str = "locations/{locationId}"
    review: str = "locations/{locationId}/reviews/{reviewId}"
    reply: str | None = None  # what customers see under the review now
    problem: str | None = None  # why nothing can be published at the moment

    @property
    def parent(self) -> str:
        return f"{self.account}/{self.location}"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def find_target(session: Session, item: WorkItem) -> Target:
    """Fixes to a listing are always simulated, and so is everything for a client whose data was imported."""
    target = Target(website=session.get_one(LocationRow, item.location_id).website)
    if item.type == WorkItemType.LISTING_FIX:
        return target
    review = session.get(ReviewRow, item.subject_key) if item.type == WorkItemType.REVIEW_REPLY else None
    if item.type == WorkItemType.REVIEW_REPLY:
        # An imported review is never deleted, so one that is missing here came from Google.
        from_google = review is None or review.google_name is not None
    else:
        from_google = session.get_one(ClientRow, item.client_id).data_source == DataSource.GOOGLE
    if not from_google:
        return target

    connection = session.get(GoogleConnection, item.client_id)
    target = replace(target, mode=connection.mode if connection else "live")
    if problem := _why_not(connection):
        return replace(target, problem=problem)
    places = _profiles(session, item, review)
    if not places:
        few = "This location has no confirmed Google profile. An admin has to confirm it first"
        return replace(target, problem=few)
    if review is None and item.type == WorkItemType.REVIEW_REPLY:
        return replace(target, problem="Our copy of this review was deleted. Read from Google again first")
    if len(places) > 1:
        many = "Two Google profiles belong to this location. An admin has to set one of them to ignored first"
        return replace(target, problem=many)
    place, verified = places[0]
    target = replace(target, account=place.account, location=place.name)
    if not verified:
        return replace(target, problem="Google has not verified this location, so it cannot reply or post")
    if review is None:
        return target
    target = replace(target, review=review.google_name, reply=review.reply_text if review.replied else None)
    return replace(target, problem="This review is no longer on Google" if review.gone_at else None)


def _why_not(connection: GoogleConnection | None) -> str | None:
    if get_settings().google_mode == "off":
        return "The connection to Google is switched off on this server"
    if connection is None or connection.mode != get_settings().google_mode:
        return "An admin has to connect this client to Google first"
    if connection.state != ConnectionState.CONNECTED:
        return "Google no longer accepts this connection. An admin has to connect it again"
    if connection.publishing_agreed_at is None:
        return "An admin has to record first that the client agreed to publishing"
    return None


def _profiles(session: Session, item: WorkItem, review: ReviewRow | None) -> list[tuple[GoogleLocation, bool]]:
    """The profile of this review, or every profile of this post's location."""
    query = (
        select(GoogleLocation, ListingRow.verified)
        .join(ListingRow, ListingRow.google_location_id == GoogleLocation.id)
        .where(
            GoogleLocation.client_id == item.client_id,
            GoogleLocation.location_id == item.location_id,
            GoogleLocation.mapping == Mapping.CONFIRMED,
            GoogleLocation.gone_at.is_(None),
        )
    )
    if review:
        query = query.where(ListingRow.listing_id == review.listing_id)
    return [(place, verified) for place, verified in session.execute(query)]
