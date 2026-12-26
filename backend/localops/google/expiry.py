"""Google lets us keep what we read from it for 30 days. After that it goes, and also when a client disconnects.

What stays is ours or the client's: decisions, approved texts, Google's IDs, the audit trail, and imported data.
Policy: https://developers.google.com/my-business/content/policies
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from localops import clock, logs
from localops.approvals.queue import CLEARED, OURS, add_event, what_it_said
from localops.db.models import (
    AdvisoryRow,
    AnalysisCache,
    AuditFinding,
    ClientRow,
    GoogleLocation,
    GoogleMetric,
    ListingMatchRow,
    ListingRow,
    ListingScoreRow,
    LocationRow,
    LocationSummary,
    PlannedPost,
    ReviewAnalysis,
    ReviewRow,
    WorkflowRun,
    WorkItem,
)
from localops.domain.enums import OPEN_STATUSES, DataSource, Mapping, WorkItemStatus, WorkItemType
from localops.domain.models import Location
from localops.settings import load_config

ABOUT_A_LISTING = (ListingMatchRow, AuditFinding, AdvisoryRow, ListingScoreRow)
BLANK = {WorkItemType.REVIEW_REPLY: {"text": "", "author": ""}, WorkItemType.LISTING_FIX: {"current_value": ""}}
WHY = "Our copy of what Google showed was deleted, so there is nothing left to decide about"
EMPTY_LISTING = {
    **dict.fromkeys(("name", "address", "phone", "website"), ""),
    **{"hours": {}, "holiday_hours": None, "categories": [], "photo_count": 0, "last_photo_date": None},
    **{"verified": False, "open_status": None},
}


def clear_old(session: Session) -> dict[str, int]:
    """Deletes everything that Google has not confirmed for 30 days. Running it again changes nothing."""
    limit = clock.now() - timedelta(days=load_config("google")["keep_days"])
    from_google = ReviewRow.google_name.is_not(None)
    reviews = session.scalars(select(ReviewRow.review_id).where(from_google, ReviewRow.synced_at < limit)).all()
    forget_reviews(session, reviews)
    places = session.scalars(select(GoogleLocation).where(GoogleLocation.synced_at < limit)).all()
    forget_places(session, places)
    _clear_old_copies(session, limit)
    session.execute(delete(GoogleMetric).where(GoogleMetric.synced_at < limit))
    quoting = AnalysisCache.google_client_id.is_not(None)
    session.execute(delete(AnalysisCache).where(quoting, AnalysisCache.created_at < limit))
    _forget_names(session, limit)
    cleared = {"places": len(places), "reviews": len(reviews)}
    if any(cleared.values()):
        logs.once_saved(session, "google_content_deleted", rows_changed=cleared)
    return cleared


def forget_places(session: Session, places: Sequence[GoogleLocation]) -> None:
    """Deletes what was read about these profiles. The next sync can read it again."""
    ids = [place.id for place in places]
    listings = session.scalars(select(ListingRow.listing_id).where(ListingRow.google_location_id.in_(ids))).all()
    forget_reviews(
        session, session.scalars(select(ReviewRow.review_id).where(ReviewRow.listing_id.in_(listings))).all()
    )
    for table in ABOUT_A_LISTING:
        session.execute(delete(table).where(table.listing_id.in_(listings)))
    _clear_items(session, WorkItemType.LISTING_FIX, WorkItem.context["listing_id"].astext.in_(listings))
    blank = EMPTY_LISTING | {"cleared_at": clock.now(), "content_hash": ""}
    session.execute(update(ListingRow).where(ListingRow.listing_id.in_(listings)).values(blank))
    session.execute(delete(GoogleMetric).where(GoogleMetric.google_location_id.in_(ids)))
    for place in places:
        place.details = place.synced_at = place.reviews_until = place.reviews_complete_at = place.problem = None
    session.flush()


def forget_client(session: Session, client_id: str) -> None:
    """For a client that disconnects. An imported client goes back to its imported listings and reviews."""
    places = session.scalars(select(GoogleLocation).where(GoogleLocation.client_id == client_id)).all()
    forget_places(session, places)
    ids = [place.id for place in places]
    listings = select(ListingRow.listing_id).where(ListingRow.google_location_id.in_(ids))
    session.execute(delete(PlannedPost).where(PlannedPost.listing_id.in_(listings)))
    session.execute(delete(ListingRow).where(ListingRow.google_location_id.in_(ids)))
    session.execute(delete(GoogleLocation).where(GoogleLocation.id.in_(ids)))
    session.execute(delete(AnalysisCache).where(AnalysisCache.google_client_id == client_id))
    client = session.get_one(ClientRow, client_id)
    client.data_source = DataSource.GOOGLE if client.is_local else DataSource.IMPORT


def forget_reviews(session: Session, ids: Sequence[str]) -> None:
    runs = select(ReviewAnalysis.run_id).where(ReviewAnalysis.review_id.in_(ids))
    session.execute(delete(LocationSummary).where(LocationSummary.run_id.in_(runs)))
    session.execute(delete(ReviewAnalysis).where(ReviewAnalysis.review_id.in_(ids)))
    _clear_items(session, WorkItemType.REVIEW_REPLY, WorkItem.subject_key.in_(ids))
    session.execute(delete(ReviewRow).where(ReviewRow.review_id.in_(ids)))


def _clear_old_copies(session: Session, limit: datetime) -> None:
    """Results and items hold copies, which can be older than the listing or the review they came from."""
    runs = select(WorkflowRun.id).where(WorkflowRun.created_at < limit)
    listings = select(ListingRow.listing_id).where(ListingRow.google_location_id.is_not(None))
    # A reading quotes the review. While the review still says the same, Google has confirmed the quotes too.
    changed = select(ReviewRow.review_id).where(
        ReviewRow.review_id == ReviewAnalysis.review_id,
        WorkflowRun.id == ReviewAnalysis.run_id,
        ReviewRow.changed_at > WorkflowRun.created_at,
    )
    old_readings = (ReviewAnalysis.run_id.in_(runs), changed.exists())
    about = select(ReviewAnalysis.run_id).where(*old_readings)
    session.execute(delete(LocationSummary).where(LocationSummary.run_id.in_(about)))
    session.execute(delete(ReviewAnalysis).where(*old_readings))
    for table in ABOUT_A_LISTING:
        session.execute(delete(table).where(table.run_id.in_(runs), table.listing_id.in_(listings)))
    old = WorkItem.updated_at < limit
    _clear_items(session, WorkItemType.LISTING_FIX, old, WorkItem.context["listing_id"].astext.in_(listings))
    still_says_so = select(ReviewRow.review_id).where(
        ReviewRow.review_id == WorkItem.subject_key,
        ReviewRow.text == WorkItem.context["text"].astext,
        ReviewRow.rating == WorkItem.context["rating"].as_integer(),
    )
    _clear_items(session, WorkItemType.REVIEW_REPLY, old, ~still_says_so.exists())


def _clear_items(session: Session, kind: WorkItemType, *which: Any) -> None:
    """Takes Google's content out of these items. One that still waits for a person is closed, because nobody can
    decide about something they cannot see. A later run proposes it again."""
    not_yet = ~WorkItem.context.has_key("cleared_at")
    items = session.scalars(select(WorkItem).where(WorkItem.type == kind, *which, not_yet).with_for_update()).all()
    for item in items:
        kept = {key: value for key, value in item.context.items() if key in OURS}
        if kind == WorkItemType.REVIEW_REPLY:
            kept["digest"] = what_it_said(item.context)
            item.title = f"Review: {Location.model_validate(session.get_one(LocationRow, item.location_id)).area}"
        item.context = kept | BLANK[kind] | {"cleared_at": clock.now().isoformat()}
        if item.status in OPEN_STATUSES:
            before, item.status = item.status, WorkItemStatus.SUPERSEDED
            add_event(session, item, CLEARED, before, WHY)
    session.flush()


def _forget_names(session: Session, limit: datetime) -> None:
    """The name of a profile that nobody confirmed, or that has left the account."""
    unseen = GoogleLocation.last_seen_at < limit
    listed = select(ListingRow.google_location_id).where(ListingRow.google_location_id.is_not(None))
    never_read = or_(GoogleLocation.mapping != Mapping.CONFIRMED, GoogleLocation.gone_at.is_not(None))
    session.execute(delete(GoogleLocation).where(unseen, never_read, GoogleLocation.id.not_in(listed)))
    session.execute(update(GoogleLocation).where(unseen).values(title="", match={}))
