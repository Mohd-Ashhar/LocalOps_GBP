import uuid
from datetime import date, datetime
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
    CheckedWith,
    CheckOut,
    EventOut,
    ItemDetail,
    ItemPage,
    ItemSummary,
    PayloadIn,
    ProblemOut,
    PublishIn,
    PublishingOut,
    RequestPreview,
    VersionOut,
)
from localops.api.tokens import needs_a_person
from localops.approvals.actions import (
    CHECKED,
    act,
    allowed_actions,
    approve_many,
    edit_and_check,
    lock_item,
    publish,
    readiness,
    why_not_bulk,
)
from localops.approvals.checks import POSTS, check_with_code, rules_changed
from localops.approvals.publisher import build_request
from localops.approvals.queue import current_version
from localops.approvals.target import find_target
from localops.content.copy import buttons_for
from localops.db.models import (
    AccessToken,
    ClientRow,
    LocationRow,
    PublishJob,
    User,
    WorkItem,
    WorkItemEvent,
    WorkItemVersion,
)
from localops.domain.enums import (
    OPEN_STATUSES,
    CheckState,
    OfferKind,
    PublishState,
    WorkItemStatus,
    WorkItemType,
)

router = APIRouter(tags=["approvals"])
SENT_OFF = {
    WorkItemStatus.PUBLISHING,
    WorkItemStatus.PUBLISHED,
    WorkItemStatus.PUBLISH_FAILED,
    WorkItemStatus.PUBLISHED_SIMULATED,
}


def with_details() -> Select[Any]:
    """Items joined to their current wording, location name and client."""
    return (
        select(WorkItem, WorkItemVersion, LocationRow.name, ClientRow)
        .join(
            WorkItemVersion,
            and_(WorkItemVersion.work_item_id == WorkItem.id, WorkItemVersion.version_no == WorkItem.current_version),
        )
        .join(LocationRow, LocationRow.location_id == WorkItem.location_id)
        .join(ClientRow, ClientRow.client_id == WorkItem.client_id)
    )


def summary(item: WorkItem, version: WorkItemVersion, location_name: str, client: ClientRow) -> ItemSummary:
    payload = version.payload
    outdated = rules_changed(client, version)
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
        check=version.validation,
        outdated=outdated,
        bulk_ok=why_not_bulk(item, version) is None and not outdated,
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
        passed = WorkItemVersion.validation == CheckState.PASSED
        query = query.where(~passed if has_problems else passed)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    due = WorkItemVersion.payload["post_date"].astext
    rows = session.execute(
        query.order_by(WorkItem.priority, due.nulls_first(), WorkItem.location_id, WorkItem.subject_key)
        .limit(limit)
        .offset(offset)
    )
    return ItemPage(items=[summary(*row) for row in rows], total=total or 0, counts=counts)


def get_item(session: Session, access: Scope, item_id: uuid.UUID, lock: bool = False) -> WorkItem:
    item = lock_item(session, item_id) if lock else session.get(WorkItem, item_id)
    if item is None:
        raise not_found("This item")
    access.require(item.client_id, "This item")
    return item


def _detail(session: Session, access: Scope, item: WorkItem) -> ItemDetail:
    session.flush()
    session.refresh(item)
    version = current_version(session, item)
    check = readiness(session, item, version)
    names = dict(session.execute(select(User.id, User.name)).all())
    assistants = dict(session.execute(select(AccessToken.id, AccessToken.name)).all())
    versions = session.scalars(
        select(WorkItemVersion)
        .where(WorkItemVersion.work_item_id == item.id)
        .order_by(WorkItemVersion.version_no.desc())
    )
    events = session.scalars(
        select(WorkItemEvent).where(WorkItemEvent.work_item_id == item.id).order_by(WorkItemEvent.id.desc())
    )
    job = session.scalars(
        select(PublishJob).where(PublishJob.work_item_id == item.id).order_by(PublishJob.created_at.desc()).limit(1)
    ).one_or_none()
    target, sent_off = find_target(session, item), job is not None and item.status in SENT_OFF
    place = session.get_one(LocationRow, item.location_id)
    confirm = item.context.get("needs_confirmation")
    if item.context.get("confirm_with_client"):
        confirm = "Confirm this with the client before approving it."
    client = session.get_one(ClientRow, item.client_id)
    return ItemDetail(
        # Here the offer and the location are compared as well, which would be slow for a whole list.
        item=summary(item, version, place.name, client).model_copy(update={"outdated": check.outdated}),
        context=item.context,
        payload=version.payload,
        problems=[ProblemOut(**p) for p in version.problems],
        blocked=not check.ready,
        needs_confirmation=confirm,
        buttons=buttons_for(item.client_id, OfferKind(item.context["offer"]["kind"])) if item.type in POSTS else [],
        allowed_actions=allowed_actions(item, access.user, check),
        escalation_owner=client.escalation_contact
        if item.status == WorkItemStatus.ESCALATED and access.sees_contacts
        else None,
        versions=[
            VersionOut(
                version_no=v.version_no,
                payload=v.payload,
                check=v.validation,
                problems=[ProblemOut(**p) for p in v.problems],
                checked_with=CheckedWith.model_validate(v.checked_with) if v.checked_with else None,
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
                through=assistants.get(e.token_id),
                reason=e.reason,
                created_at=e.created_at,
            )
            for e in events
        ],
        # Once a person has published it, show what was recorded, not what would be built today.
        request=RequestPreview(**(job.request if sent_off else build_request(item, version, target))),
        publishing=PublishingOut(
            mode=job.mode if sent_off else target.mode,
            blocked=target.problem,
            current_reply=target.reply,
            state=job.status if job else None,
            problem=job.problem if job else None,
            next_try_at=job.next_try_at if job else None,
        ),
        published_at=_published_at(job),
    )


def _published_at(job: PublishJob | None) -> datetime | None:
    if job and job.status == PublishState.SIMULATED:
        return job.created_at
    return job.finished_at if job and job.status == PublishState.LIVE else None


@router.get("/work-items/{item_id}")
def read_item(session: Db, access: Access, item_id: uuid.UUID) -> ItemDetail:
    return _detail(session, access, get_item(session, access, item_id))


@router.post("/work-items/{item_id}/check")
def check_item(session: Db, access: Editor, item_id: uuid.UUID, body: PayloadIn) -> CheckOut:
    """Checks a draft with code while someone is typing. Saves nothing and costs nothing."""
    item = get_item(session, access, item_id)
    _, problems = check_with_code(session, item, body.payload)
    note = None if item.type == WorkItemType.LISTING_FIX else "The AI check for meaning runs when you save"
    return CheckOut(problems=[ProblemOut(**p.as_dict()) for p in problems], blocked=bool(problems), note=note)


@router.post("/work-items/{item_id}/actions")
def take_action(
    session: Db, access: Editor, ai: Ai, item_id: uuid.UUID, body: ActionIn, request: Request
) -> ItemDetail:
    if access.token and body.action not in CHECKED:
        raise needs_a_person()
    item = get_item(session, access, item_id, lock=body.action not in CHECKED)
    if body.action in CHECKED:
        token_id = access.token.id if access.token else None
        edit_and_check(item_id, access.user, body.action, body.version_no, body.payload, ai, token_id)
        return _detail(session, access, item)
    act(session, item, access.user, body.action, body.version_no, body.reason)
    if body.action == "accept_unchecked":
        what = {"work_item": str(item.id), "version": item.current_version, "reason": body.reason}
        record(session, request, "check_overridden", access.user, item.client_id, **what)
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
def publish_item(session: Db, access: Editor, item_id: uuid.UUID, body: PublishIn, request: Request) -> ItemDetail:
    """Hands the approved text to the publisher. If the client's data was imported, it only records the request."""
    item = get_item(session, access, item_id, lock=True)
    job = publish(session, item, access.user, body.version_no, body.replace)
    record_publishing(session, request, access.user, item, job, body.replace)
    return _detail(session, access, item)


def record_publishing(
    session: Session, request: Request, user: User, item: WorkItem, job: PublishJob, replace: bool = False
) -> None:
    what = {"work_item": str(item.id), "version": job.version_no, "mode": job.mode, "replace": replace}
    record(session, request, "publish_requested", user, item.client_id, **what)
