"""What people did with the drafts: approved, edited, rejected, and how long it took.

Everything comes from the versions and events that approvals already save. Nothing is tracked twice.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import Row, Subquery, and_, case, func, or_, select, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session, aliased

from localops.db.models import WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import OPEN_STATUSES, CheckState, WorkItemType
from localops.domain.enums import WorkItemStatus as S
from localops.validation.meaning import NOT_CHECKED

WRITTEN_BY_AI = (WorkItemType.REVIEW_REPLY, WorkItemType.POST, WorkItemType.HOURS_POST)
# What happened at Google later does not change the decision.
APPROVED = (S.APPROVED, S.PUBLISHING, S.PUBLISHED, S.PUBLISH_FAILED, S.PUBLISHED_SIMULATED)


def _histories(client_ids: list[str], since: datetime) -> Subquery:
    """One row for each draft whose decision still stands. An item that was reopened is not decided."""
    event, by_person = WorkItemEvent, WorkItemEvent.user_id.is_not(None)

    def last(*actions: str) -> Any:
        return func.max(event.created_at).filter(event.action.in_(actions))

    edits = func.count().filter(by_person, event.action == "edit")
    asked = func.count().filter(by_person, event.action.in_(["ask", "escalate"]))
    approved = WorkItem.status.in_(APPROVED)
    return (
        select(
            WorkItem.id,
            WorkItem.type,
            approved.label("approved"),
            edits.label("edits"),
            case((and_(approved, edits == 0, asked == 0), 0), else_=1).label("intervened"),
            last("approve", "reject").label("decided_at"),
            # From the moment the last draft was ready until somebody decided.
            func.extract("epoch", last("approve") - last("created", "regenerated")).label("seconds"),
        )
        .join(event, event.work_item_id == WorkItem.id)
        .where(
            WorkItem.client_id.in_(client_ids),
            WorkItem.type.in_(WRITTEN_BY_AI),
            WorkItem.status.in_([*APPROVED, S.REJECTED]),
        )
        .group_by(WorkItem.id)
        .having(last("approve", "reject") > since)
        .subquery()
    )


def decisions(session: Session, client_ids: list[str], since: datetime) -> list[Row[Any]]:
    """Counts per type of draft, and one row without a type for all of them together."""
    draft = _histories(client_ids, since)
    approved = func.count().filter(draft.c.approved)
    return list(
        session.execute(
            select(
                draft.c.type,
                func.count().label("decided"),
                approved.label("approved"),
                (func.count() - approved).label("rejected"),
                func.count().filter(draft.c.edits > 0).label("edited"),
                func.count().filter(draft.c.approved, draft.c.edits == 0).label("unchanged"),
                func.coalesce(func.sum(draft.c.intervened), 0).label("intervened"),
                func.avg(draft.c.edits).label("average_edits"),
                func.avg(draft.c.seconds).filter(draft.c.approved).label("average_seconds"),
            )
            .group_by(func.rollup(draft.c.type))
            .order_by(draft.c.type.nulls_last())
        )
    )


def latest(session: Session, client_ids: list[str], since: datetime, approved: bool, limit: int) -> list[Row[Any]]:
    """The newest rejections, or the newest approvals of a text that a person changed. With both texts."""
    draft = _histories(client_ids, since)
    now, ours = aliased(WorkItemVersion), aliased(WorkItemVersion)
    last_of_ours = (
        select(func.max(WorkItemVersion.version_no))
        .where(WorkItemVersion.work_item_id == WorkItem.id, WorkItemVersion.created_by.is_(None))
        .scalar_subquery()
    )
    reason = (
        select(WorkItemEvent.reason)
        .where(WorkItemEvent.work_item_id == WorkItem.id, WorkItemEvent.action == "reject")
        .order_by(WorkItemEvent.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(
            WorkItem.id.label("item_id"),
            WorkItem.type,
            WorkItem.client_id,
            WorkItem.title,
            draft.c.decided_at,
            draft.c.edits,
            ours.payload["text"].astext.label("ai_text"),
            now.payload["text"].astext.label("final_text"),
            reason.label("reason"),
        )
        .join(draft, draft.c.id == WorkItem.id)
        .join(now, and_(now.work_item_id == WorkItem.id, now.version_no == WorkItem.current_version))
        .join(ours, and_(ours.work_item_id == WorkItem.id, ours.version_no == last_of_ours))
        .where(draft.c.approved.is_(approved))
        .order_by(draft.c.decided_at.desc())
        .limit(limit)
    )
    return list(session.execute(query.where(draft.c.edits > 0) if approved else query))


def waiting(session: Session, client_ids: list[str]) -> int:
    """Drafts that nobody has decided on yet, however old they are."""
    drafts = [WorkItem.client_id.in_(client_ids), WorkItem.type.in_(WRITTEN_BY_AI)]
    return session.scalar(select(func.count(WorkItem.id)).where(*drafts, WorkItem.status.in_(OPEN_STATUSES)))


def common_failures(session: Session, client_ids: list[str], since: datetime, limit: int) -> list[Row[Any]]:
    """What the checks found most often. A text counts once for each kind of problem, however often it was edited."""
    version = WorkItemVersion
    code = func.jsonb_array_elements(version.problems).table_valued("value").render_derived()
    kind = code.c.value.cast(JSONB)["code"].astext.label("code")
    by_ai = version.created_by.is_(None)
    count = func.count(version.work_item_id.distinct())
    return list(
        session.execute(
            select(kind, count.filter(by_ai).label("drafts"), count.filter(~by_ai).label("edits"))
            .select_from(version)
            .join(WorkItem, WorkItem.id == version.work_item_id)
            .join(code, true())
            .where(
                WorkItem.client_id.in_(client_ids),
                WorkItem.type.in_(WRITTEN_BY_AI),
                version.created_at > since,
                # Beside another problem it only means that the AI had no reason to read the text yet.
                or_(kind != NOT_CHECKED, version.validation == CheckState.NOT_CHECKED),
            )
            .group_by(kind)
            .order_by(count.desc(), kind)
            .limit(limit)
        )
    )


def accepted_unchecked(session: Session, client_ids: list[str], since: datetime) -> int:
    """How often an admin took responsibility for a text that the AI check had not read."""
    accepted = [WorkItemEvent.action == "accept_unchecked", WorkItemEvent.created_at > since]
    query = select(func.count(WorkItemEvent.id)).join(WorkItem, WorkItem.id == WorkItemEvent.work_item_id)
    return session.scalar(query.where(WorkItem.client_id.in_(client_ids), *accepted))


def escalations(session: Session, client_ids: list[str], since: datetime) -> Row[Any]:
    """Items that were escalated in this period, and where they are now."""
    event = WorkItemEvent
    began = func.min(event.created_at).filter(
        event.to_status == S.ESCALATED, event.from_status.is_distinct_from(S.ESCALATED)
    )
    ended = func.max(event.created_at).filter(event.action.in_(["approve", "reject"]))
    item = (
        select(WorkItem.status, func.extract("epoch", ended - began).label("seconds"))
        .join(event, event.work_item_id == WorkItem.id)
        .where(WorkItem.client_id.in_(client_ids))
        .group_by(WorkItem.id)
        .having(began > since)
        .subquery()
    )
    approved, rejected = item.c.status.in_(APPROVED), item.c.status == S.REJECTED
    return session.execute(
        select(
            func.count().label("opened"),
            func.count().filter(item.c.status.in_(OPEN_STATUSES)).label("waiting"),
            func.count().filter(approved).label("approved"),
            func.count().filter(rejected).label("rejected"),
            func.count().filter(item.c.status == S.SUPERSEDED).label("closed"),
            func.avg(item.c.seconds).filter(or_(approved, rejected)).label("average_seconds"),
        ).select_from(item)
    ).one()


def drafts_with_problems(session: Session, client_ids: list[str], since: datetime) -> tuple[int, int]:
    """How many drafts still broke a rule, or were not checked, when they reached a person. And of how many."""
    bad = func.count().filter(func.jsonb_array_length(WorkItemVersion.problems) > 0)
    row = session.execute(_drafts(client_ids, since, bad, func.count())).one()
    return row[0], row[1]


def drafts_written(session: Session, client_ids: list[str], since: datetime, run_id: Any = None) -> dict[str, int]:
    """How many texts the AI delivered, by type. Used to work out what one of them costs."""
    query = _drafts(client_ids, since, WorkItem.type, func.count()).group_by(WorkItem.type)
    query = query.where(WorkItemVersion.payload["text"].astext != "")
    return dict(session.execute(query.where(WorkItemEvent.run_id == run_id) if run_id else query).all())


def _drafts(client_ids: list[str], since: datetime, *columns: Any) -> Any:
    return (
        select(*columns)
        .select_from(WorkItemEvent)
        .join(WorkItem, WorkItem.id == WorkItemEvent.work_item_id)
        .join(
            WorkItemVersion,
            and_(WorkItemVersion.work_item_id == WorkItem.id, WorkItemVersion.version_no == WorkItemEvent.to_version),
        )
        .where(
            WorkItem.client_id.in_(client_ids),
            WorkItem.type.in_(WRITTEN_BY_AI),
            WorkItemEvent.action.in_(["created", "regenerated"]),
            WorkItemEvent.created_at > since,
        )
    )
