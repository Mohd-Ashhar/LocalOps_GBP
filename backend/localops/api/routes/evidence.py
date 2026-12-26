"""What the engines found: listings, reviews and planned content."""

from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from localops.api.access import Access, Db
from localops.api.errors import not_found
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
    ProblemOut,
    ReviewDetail,
    ReviewOut,
    ReviewsPage,
    SavedReply,
)
from localops.approvals.checks import rules_changed
from localops.approvals.queue import current_version
from localops.content.offers import parse_offer
from localops.db.models import (
    AdvisoryRow,
    AuditFinding,
    ClientRow,
    ListingMatchRow,
    ListingRow,
    ListingScoreRow,
    LocationRow,
    OfferRow,
    PostExclusion,
    ReviewAnalysis,
    ReviewRow,
    WorkflowRun,
    WorkItem,
    WorkItemVersion,
)
from localops.domain.enums import Decision, MatchOutcome, Part, WorkItemStatus, WorkItemType
from localops.domain.models import Offer
from localops.exports import latest_runs
from localops.settings import load_config

router = APIRouter(tags=["evidence"])


def _advisories(session: Session, runs: list, part: Part) -> list[AdvisoryOut]:
    asked = select(AdvisoryRow).where(AdvisoryRow.run_id.in_(runs), AdvisoryRow.part == part)
    return [AdvisoryOut.model_validate(row) for row in session.scalars(asked.order_by(AdvisoryRow.id))]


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
        shown = {match.listing_id for match in matches.get(place.location_id, [])}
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
                    capped_by=score.capped_by if score else None,
                    components=score.components if score else {},
                    comparison=score.comparison if score else [],
                    findings=[finding(f) for f in findings.get((place.location_id, listing_id), [])],
                )
            )
        for (location_id, listing_id), about in findings.items():
            if location_id == place.location_id and listing_id and listing_id not in shown:
                found.append(
                    ListingOut(
                        client_id=place.client_id,
                        location_id=place.location_id,
                        location_name=place.name,
                        listing_id=listing_id,
                        listing_name=names.get(listing_id),
                        match=MatchOutcome.UNMATCHED,
                        match_reason=about[0].method,
                        score=None,
                        capped_by=None,
                        components={},
                        comparison=[],
                        findings=[finding(f) for f in about],
                    )
                )
    scoring = load_config("scoring")
    formula = {
        key: scoring[key] for key in ("graded", "pass_fail", "serious_fault_cap", "min_photos", "max_photo_age_days")
    }
    return ListingsPage(listings=found, advisories=_advisories(session, runs, Part.LISTINGS), formula=formula)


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
    query = _latest_analyses(session, access.narrow(client_id))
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
        reviews=[ReviewOut(**_review(*row)) for row in rows],
        total=total,
        counts=counts,
    )


def _latest_analyses(session: Session, client_ids: list[str]) -> Select[Any]:
    """Each review with its newest analysis, its location, and its reply if one was proposed."""
    is_reply = (WorkItem.subject_key == ReviewAnalysis.review_id) & (WorkItem.type == WorkItemType.REVIEW_REPLY)
    return (
        select(ReviewAnalysis, ReviewRow, LocationRow.name, WorkItem)
        .join(ReviewRow, ReviewRow.review_id == ReviewAnalysis.review_id)
        .join(LocationRow, LocationRow.location_id == ReviewAnalysis.location_id)
        .outerjoin(WorkItem, is_reply)
        .where(ReviewAnalysis.run_id.in_(latest_runs(session, Part.REVIEWS, client_ids)))
    )


def _review(analysis: ReviewAnalysis, review: ReviewRow, location_name: str, item: WorkItem | None) -> dict[str, Any]:
    from_review = ("review_id", "rating", "text", "author", "posted_at", "replied")
    from_analysis = ("client_id", "location_id", "decision", "intents", "reason", "decided_by")
    return {
        **{column: getattr(review, column) for column in from_review},
        **{column: getattr(analysis, column) for column in from_analysis},
        "location_name": location_name,
        "theme": analysis.primary_theme,
        "work_item_id": item.id if item else None,
        "work_item_status": item.status if item else None,
    }


@router.get("/review-policy")
def review_policy(access: Access) -> dict[str, Any]:
    """What each kind of review content leads to. The same for every client."""
    return load_config("review_policy")


@router.get("/reviews/{review_id}")
def read_review(session: Db, access: Access, review_id: str) -> ReviewDetail:
    """Everything behind one decision, also for reviews that already have a reply."""
    owner = session.scalar(select(ReviewAnalysis.client_id).where(ReviewAnalysis.review_id == review_id).limit(1))
    if owner is None:
        raise not_found("This review")
    access.require(owner, "This review")
    row = session.execute(
        _latest_analyses(session, [owner]).where(ReviewAnalysis.review_id == review_id)
    ).one_or_none()
    if row is None:
        raise not_found("This review")
    analysis, _, _, item = row
    same = ("risk_level", "language", "evidence", "trace", "model", "prompt_version", "reused")
    return ReviewDetail(
        **_review(*row),
        **{column: getattr(analysis, column) for column in same},
        signals=analysis.rule_signals,
        as_of=session.get_one(WorkflowRun, analysis.run_id).as_of,
        reply=_saved_reply(current_version(session, item), session.get_one(ClientRow, owner)) if item else None,
    )


def _saved_reply(version: WorkItemVersion, client: ClientRow) -> SavedReply:
    return SavedReply(
        text=version.payload["text"],
        check=version.validation,
        outdated=rules_changed(client, version),
        problems=[ProblemOut(**problem) for problem in version.problems],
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
            check=version.validation,
            outdated=rules_changed(client, version),
            needs_confirmation=item.context["needs_confirmation"],
        )
        for item, version, name, client in rows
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
        advisories=_advisories(session, runs, Part.CONTENT),
    )
