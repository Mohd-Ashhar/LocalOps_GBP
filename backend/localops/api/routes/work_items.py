import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from localops.api.access import Access, Db, Editor, Scope
from localops.api.ai import Ai
from localops.api.audit import record, record_refusal
from localops.api.errors import not_found
from localops.api.schemas import (
    ActionIn,
    BulkIn,
    BulkResult,
    CheckOut,
    EventOut,
    ItemDetail,
    ItemPage,
    ItemSummary,
    PayloadIn,
    ProblemOut,
    RequestPreview,
    VersionIn,
    VersionOut,
)
from localops.approvals.actions import (
    act,
    allowed_actions,
    approve_many,
    check_before_locking,
    lock_item,
    only_unchecked,
    open_problems,
    publish,
    who_may_accept,
    why_not_bulk,
)
from localops.approvals.checks import POSTS, check_with_code
from localops.approvals.publisher import build_request
from localops.approvals.queue import current_version
from localops.content.copy import buttons_for
from localops.db.models import ClientRow, LocationRow, PublishJob, User, WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import OPEN_STATUSES, OfferKind, Role, WorkItemStatus, WorkItemType

router = APIRouter(tags=["approvals"])


def with_details() -> Select[Any]:
    """Items joined to their current wording and location name."""
    return (
        select(WorkItem, WorkItemVersion, LocationRow.name)
        .join(
            WorkItemVersion,
            and_(WorkItemVersion.work_item_id == WorkItem.id, WorkItemVersion.version_no == WorkItem.current_version),
        )
        .join(LocationRow, LocationRow.location_id == WorkItem.location_id)
    )


def check_state(version: WorkItemVersion) -> str:
    if not version.problems:
        return "passed"
    return "not_checked" if only_unchecked(version.problems) else "problems"


def summary(item: WorkItem, version: WorkItemVersion, location_name: str) -> ItemSummary:
    payload = version.payload
    preview = payload.get("text") or payload.get("suggested_fix") or ""
    due = payload.get("post_date")
    return ItemSummary(
        id=item.id,
        type=item.type,
        client_id=item.client_id,
        location_id=item.location_id,
        location_name=location_name,
        title=item.title,
        lane=item.lane,
        priority=item.priority,
        status=item.status,
        current_version=item.current_version,
        problems=len(version.problems),
        check=check_state(version),
        bulk_ok=why_not_bulk(item, version) is None,
        preview=preview,
        due=date.fromisoformat(due) if due else None,
        updated_at=item.updated_at,
    )


@router.get("/work-items")
def list_items(
    session: Db,
    access: Access,
    client_id: str | None = None,
    type: Annotated[list[WorkItemType] | None, Query()] = None,
    status: Annotated[list[WorkItemStatus] | None, Query()] = None,
    lane: str | None = None,
    location_id: str | None = None,
    has_problems: bool | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ItemPage:
    query = with_details().where(WorkItem.client_id.in_(access.narrow(client_id)))
    if type:
        query = query.where(WorkItem.type.in_(type))
    if location_id:
        query = query.where(WorkItem.location_id == location_id)
    if search:
        query = query.where(WorkItem.title.icontains(search, autoescape=True))
    counts = dict(
        session.execute(
            query.with_only_columns(WorkItem.status, func.count(), maintain_column_froms=True).group_by(
                WorkItem.status
            )
        ).all()
    )
    query = query.where(WorkItem.status.in_(status or OPEN_STATUSES))
    if lane:
        query = query.where(WorkItem.lane == lane)
    if has_problems is not None:
        length = func.jsonb_array_length(WorkItemVersion.problems)
        query = query.where(length > 0 if has_problems else length == 0)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    due = WorkItemVersion.payload["post_date"].astext
    rows = session.execute(
        query.order_by(WorkItem.priority, due.nulls_first(), WorkItem.location_id, WorkItem.subject_key)
        .limit(limit)
        .offset(offset)
    )
    return ItemPage(items=[summary(*row) for row in rows], total=total or 0, counts=counts)


def _get(session: Session, access: Scope, item_id: uuid.UUID, lock: bool = False) -> WorkItem:
    item = lock_item(session, item_id) if lock else session.get(WorkItem, item_id)
    if item is None:
        raise not_found("This item")
    access.require(item.client_id, "This item")
    return item


def _detail(session: Session, access: Scope, item: WorkItem) -> ItemDetail:
    session.flush()
    session.refresh(item)
    version = current_version(session, item)
    still_open = open_problems(session, item, version)
    names = dict(session.execute(select(User.id, User.name)).all())
    versions = session.scalars(
        select(WorkItemVersion)
        .where(WorkItemVersion.work_item_id == item.id)
        .order_by(WorkItemVersion.version_no.desc())
    )
    events = session.scalars(
        select(WorkItemEvent).where(WorkItemEvent.work_item_id == item.id).order_by(WorkItemEvent.id.desc())
    )
    job = session.scalars(select(PublishJob).where(PublishJob.work_item_id == item.id)).one_or_none()
    place = session.get_one(LocationRow, item.location_id)
    confirm = item.context.get("needs_confirmation")
    if item.context.get("confirm_with_client"):
        confirm = "Confirm this with the client before approving it."
    return ItemDetail(
        item=summary(item, version, place.name),
        context=item.context,
        payload=version.payload,
        problems=[ProblemOut(**p) for p in version.problems],
        blocked=bool(still_open),
        accept_role=who_may_accept(item) if only_unchecked(still_open) else None,
        needs_confirmation=confirm,
        buttons=buttons_for(item.client_id, OfferKind(item.context["offer"]["kind"])) if item.type in POSTS else [],
        allowed_actions=allowed_actions(item, access.user, still_open),
        escalation_owner=session.get_one(ClientRow, item.client_id).escalation_contact
        if item.status == WorkItemStatus.ESCALATED and access.user.role != Role.VIEWER
        else None,
        versions=[
            VersionOut(
                version_no=v.version_no,
                payload=v.payload,
                problems=[ProblemOut(**p) for p in v.problems],
                created_by=names.get(v.created_by, "LocalOps"),
                by_person=v.created_by is not None,
                created_at=v.created_at,
            )
            for v in versions
        ],
        events=[
            EventOut(
                action=e.action,
                from_status=e.from_status,
                to_status=e.to_status,
                to_version=e.to_version,
                user=names.get(e.user_id, "LocalOps"),
                reason=e.reason,
                created_at=e.created_at,
            )
            for e in events
        ],
        # Once published, show what was recorded, not what would be built today.
        request=RequestPreview(**(job.request if job else build_request(item, version))),
        published_at=job.created_at if job else None,
    )


@router.get("/work-items/{item_id}")
def read_item(session: Db, access: Access, item_id: uuid.UUID) -> ItemDetail:
    return _detail(session, access, _get(session, access, item_id))


@router.post("/work-items/{item_id}/check")
def check_item(session: Db, access: Editor, item_id: uuid.UUID, body: PayloadIn) -> CheckOut:
    """Checks a draft with code while someone is typing. Saves nothing and costs nothing."""
    item = _get(session, access, item_id)
    _, problems = check_with_code(session, item, body.payload)
    note = None if item.type == WorkItemType.LISTING_FIX else "The AI check for meaning runs when you save"
    return CheckOut(problems=[ProblemOut(**p.as_dict()) for p in problems], blocked=bool(problems), note=note)


@router.post("/work-items/{item_id}/actions")
def take_action(session: Db, access: Editor, ai: Ai, item_id: uuid.UUID, body: ActionIn) -> ItemDetail:
    item = _get(session, access, item_id)
    checked = check_before_locking(session, item, access.user, body.action, body.version_no, body.payload, ai)
    item = _get(session, access, item_id, lock=True)
    act(session, item, access.user, body.action, body.version_no, body.reason, checked)
    return _detail(session, access, item)


@router.post("/work-items/bulk-approve")
def bulk_approve(session: Db, access: Editor, body: BulkIn, request: Request) -> list[BulkResult]:
    def may_see(client_id: str) -> bool:
        if not access.sees(client_id):
            record_refusal(request, client_id)
        return access.sees(client_id)

    chosen = [(entry.id, entry.version_no) for entry in body.items]
    return [BulkResult(**result) for result in approve_many(session, chosen, access.user, may_see)]


@router.post("/work-items/{item_id}/publish")
def publish_item(session: Db, access: Editor, item_id: uuid.UUID, body: VersionIn, request: Request) -> ItemDetail:
    """Records the Google request as simulated. Nothing leaves this system."""
    item = _get(session, access, item_id, lock=True)
    job = publish(session, item, access.user, body.version_no)
    record(session, request, "publish_simulated", access.user, item.client_id, work_item=str(item.id))
    session.flush()
    assert job.status == "simulated"
    return _detail(session, access, item)
