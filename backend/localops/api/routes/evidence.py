"""What the engines found: listings, reviews and planned content."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from localops.api.access import Access, Db
from localops.api.routes.work_items import with_details
from localops.api.schemas import (
    AdvisoryOut,
    CalendarPost,
    ContentPage,
    ExclusionOut,
    FindingOut,
    ListingOut,
    ListingsPage,
    OfferOut,
    ReviewOut,
    ReviewsPage,
)
from localops.content.offers import parse_offer
from localops.db.models import (
    AdvisoryRow,
    AuditFinding,
    ListingMatchRow,
    ListingRow,
    ListingScoreRow,
    LocationRow,
    OfferRow,
    PostExclusion,
    ReviewAnalysis,
    ReviewRow,
    WorkItem,
)
from localops.domain.enums import Decision, Part, WorkItemStatus, WorkItemType
from localops.domain.models import Offer
from localops.exports import latest_runs
from localops.settings import load_config

router = APIRouter(tags=["evidence"])


def _advisories(session: Session, runs: list, topics_from_listings: bool) -> list[AdvisoryOut]:
    rows = session.scalars(select(AdvisoryRow).where(AdvisoryRow.run_id.in_(runs)).order_by(AdvisoryRow.id))
    return [AdvisoryOut.model_validate(row) for row in rows if (row.listing_id is not None) == topics_from_listings]


@router.get("/listings")
def listings(session: Db, access: Access, client_id: str | None = None) -> ListingsPage:
    ids = access.narrow(client_id)
    runs = latest_runs(session, Part.LISTINGS, ids)
    findings: dict[tuple[str, str | None], list[AuditFinding]] = {}
    for f in session.scalars(select(AuditFinding).where(AuditFinding.run_id.in_(runs)).order_by(AuditFinding.id)):
        findings.setdefault((f.location_id, f.listing_id), []).append(f)
    items = dict(
        session.execute(
            select(WorkItem.subject_key, WorkItem.id).where(
                WorkItem.client_id.in_(ids), WorkItem.type == WorkItemType.LISTING_FIX
            )
        ).all()
    )
    scores = {
        s.listing_id: s for s in session.scalars(select(ListingScoreRow).where(ListingScoreRow.run_id.in_(runs)))
    }
    names = dict(session.execute(select(ListingRow.listing_id, ListingRow.name)).all())
    matches: dict[str | None, list[ListingMatchRow]] = {}
    for match in session.scalars(select(ListingMatchRow).where(ListingMatchRow.run_id.in_(runs))):
        matches.setdefault(match.location_id, []).append(match)

    def finding(f: AuditFinding) -> FindingOut:
        columns = FindingOut.model_fields.keys() - {"work_item_id"}
        return FindingOut(work_item_id=items.get(f.finding_key), **{c: getattr(f, c) for c in columns})

    found = []
    places = session.scalars(
        select(LocationRow).where(LocationRow.client_id.in_(ids)).order_by(LocationRow.location_id)
    )
    for place in places if runs else []:
        # The main listing comes first, then any duplicates. A location without one still gets a row.
        for match in sorted(matches.get(place.location_id, []), key=lambda m: not m.is_primary) or [None]:
            listing_id = match.listing_id if match else None
            score = scores.get(listing_id)
            found.append(
                ListingOut(
                    client_id=place.client_id,
                    location_id=place.location_id,
                    location_name=place.name,
                    listing_id=listing_id,
                    listing_name=names.get(listing_id),
                    match=match.outcome if match else "NO_LISTING",
                    match_reason=match.reason if match else "No listing matched this location",
                    score=score.score if score else None,
                    components=score.components if score else {},
                    comparison=score.comparison if score else [],
                    findings=[finding(f) for f in findings.get((place.location_id, listing_id), [])],
                )
            )
    scoring = load_config("scoring")
    formula = {key: scoring[key] for key in ("graded", "pass_fail", "min_photos", "max_photo_age_days")}
    return ListingsPage(listings=found, advisories=_advisories(session, runs, True), formula=formula)


@router.get("/reviews")
def reviews(
    session: Db,
    access: Access,
    client_id: str | None = None,
    decision: Decision | None = None,
    location_id: str | None = None,
    replied: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReviewsPage:
    ids = access.narrow(client_id)
    runs = latest_runs(session, Part.REVIEWS, ids)
    query = (
        select(ReviewAnalysis, ReviewRow, LocationRow.name, WorkItem)
        .join(ReviewRow, ReviewRow.review_id == ReviewAnalysis.review_id)
        .join(LocationRow, LocationRow.location_id == ReviewAnalysis.location_id)
        .outerjoin(
            WorkItem,
            (WorkItem.subject_key == ReviewAnalysis.review_id) & (WorkItem.type == WorkItemType.REVIEW_REPLY),
        )
        .where(ReviewAnalysis.run_id.in_(runs))
    )
    if location_id:
        query = query.where(ReviewAnalysis.location_id == location_id)
    if replied is not None:
        query = query.where(ReviewRow.replied == replied)
    counts = dict(
        session.execute(
            query.with_only_columns(ReviewAnalysis.decision, func.count(), maintain_column_froms=True).group_by(
                ReviewAnalysis.decision
            )
        ).all()
    )
    if decision:
        query = query.where(ReviewAnalysis.decision == decision)
    total = sum(counts.values()) if decision is None else counts.get(decision, 0)
    rows = session.execute(
        query.order_by(ReviewRow.posted_at.desc(), ReviewRow.review_id).limit(limit).offset(offset)
    )
    return ReviewsPage(
        reviews=[
            ReviewOut(
                review_id=review.review_id,
                client_id=analysis.client_id,
                location_id=analysis.location_id,
                location_name=name,
                rating=review.rating,
                text=review.text,
                author=review.author,
                posted_at=review.posted_at,
                replied=review.replied,
                decision=analysis.decision,
                theme=analysis.primary_theme,
                intents=analysis.intents,
                reason=analysis.reason,
                decided_by=analysis.decided_by,
                work_item_id=item.id if item else None,
                work_item_status=item.status if item else None,
            )
            for analysis, review, name, item in rows
        ],
        total=total,
        counts=counts,
    )


@router.get("/content")
def content(session: Db, access: Access, client_id: str | None = None) -> ContentPage:
    ids = access.narrow(client_id)
    runs = latest_runs(session, Part.CONTENT, ids)
    rows = session.execute(
        with_details().where(
            WorkItem.client_id.in_(ids),
            WorkItem.type.in_([WorkItemType.POST, WorkItemType.HOURS_POST]),
            WorkItem.status != WorkItemStatus.SUPERSEDED,
        )
    )
    posts = [
        CalendarPost(
            work_item_id=item.id,
            client_id=item.client_id,
            location_id=item.location_id,
            location_name=name,
            offer_id=item.context["offer_id"],
            offer_title=item.context["offer"]["title"],
            kind=item.context["offer"]["kind"],
            post_date=version.payload["post_date"],
            text=version.payload["text"],
            cta=version.payload["cta"],
            status=item.status,
            problems=len(version.problems),
            needs_confirmation=item.context["needs_confirmation"],
        )
        for item, version, name in rows
    ]
    offers = []
    calendar = select(OfferRow).where(OfferRow.client_id.in_(ids), OfferRow.withdrawn_at.is_(None))
    for row in session.scalars(calendar.order_by(OfferRow.start_date)):
        spec = parse_offer(Offer.model_validate(row))
        offers.append(
            OfferOut(
                offer_id=spec.offer_id,
                client_id=spec.client_id,
                title=spec.title,
                details=spec.terms,
                kind=spec.kind,
                start_date=spec.start_date,
                end_date=spec.end_date,
                allowed_days=spec.allowed_days,
                location_ids=spec.location_ids,
            )
        )
    exclusions = session.scalars(
        select(PostExclusion).where(PostExclusion.run_id.in_(runs)).order_by(PostExclusion.id)
    )
    return ContentPage(
        posts=sorted(posts, key=lambda p: (p.post_date, p.location_id)),
        offers=offers,
        exclusions=[ExclusionOut.model_validate(row) for row in exclusions],
        advisories=_advisories(session, runs, False),
    )
