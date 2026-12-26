"""Puts proposals in front of a human. A new run never overwrites something a person has touched."""

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, aliased

from localops.db.models import WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import OPEN_STATUSES, WorkItemStatus, WorkItemType
from localops.settings import load_config
from localops.validation.meaning import state_of


@dataclass(frozen=True)
class Proposal:
    type: WorkItemType
    subject_key: str
    client_id: str
    location_id: str
    title: str
    lane: str
    payload: dict[str, Any]
    context: dict[str, Any]
    problems: list[dict[str, str]] = field(default_factory=list)
    checked_with: dict[str, Any] | None = None
    status: WorkItemStatus = WorkItemStatus.PENDING_REVIEW
    failed: bool = False  # the AI did not finish this, so it must not replace anything that is finished

    @property
    def priority(self) -> int:
        return load_config("approvals")["priority"][self.type][self.lane]


PUBLISHED = (WorkItemStatus.PUBLISHING, WorkItemStatus.PUBLISHED, WorkItemStatus.PUBLISHED_SIMULATED)


def touched_by_a_person():
    """Since LocalOps last wrote a proposal for it."""
    later = aliased(WorkItemEvent)
    proposed_again = exists().where(
        later.work_item_id == WorkItemEvent.work_item_id, later.action == "regenerated", later.id > WorkItemEvent.id
    )
    return exists().where(
        WorkItemEvent.work_item_id == WorkItem.id, WorkItemEvent.user_id.is_not(None), ~proposed_again
    )


def current_version(session: Session, item: WorkItem) -> WorkItemVersion:
    return session.scalars(
        select(WorkItemVersion).where(
            WorkItemVersion.work_item_id == item.id, WorkItemVersion.version_no == item.current_version
        )
    ).one()


def propose(session: Session, run_id: uuid.UUID, new: Proposal) -> Literal["created", "updated", "unchanged", "kept"]:
    item = session.scalars(
        select(WorkItem).where(WorkItem.type == new.type, WorkItem.subject_key == new.subject_key).with_for_update()
    ).one_or_none()
    if item is None:
        item = WorkItem(
            type=new.type,
            subject_key=new.subject_key,
            client_id=new.client_id,
            location_id=new.location_id,
            title=new.title,
            lane=new.lane,
            priority=new.priority,
            status=new.status,
            context=new.context,
            run_id=run_id,
        )
        session.add(item)
        session.flush()
        _add_version(session, item, 1, new, run_id, "created", None)
        return "created"

    # A reviewer can change a review. Whatever a person decided was about the earlier one.
    rewritten = new.type == WorkItemType.REVIEW_REPLY and any(
        new.context[key] != item.context[key] for key in ("rating", "text")
    )
    touched = session.scalar(select(touched_by_a_person()).where(WorkItem.id == item.id))
    decided = touched or item.status not in (*OPEN_STATUSES, WorkItemStatus.SUPERSEDED)
    if item.status in PUBLISHED or (decided and not rewritten):
        return "kept"

    previous = current_version(session, item)
    before = item.status
    newly_escalated = new.status == WorkItemStatus.ESCALATED and before != WorkItemStatus.ESCALATED
    worth_keeping = previous.payload.get("text") or before == WorkItemStatus.ESCALATED
    # Under the same facts, a draft that needs editing is no improvement on one that passed.
    worse = bool(new.problems) and not previous.problems and new.context == item.context
    if (new.failed or worse) and before in OPEN_STATUSES and worth_keeping and not (newly_escalated or rewritten):
        item.run_id = run_id
        return "kept"
    item.title, item.lane, item.priority = new.title, new.lane, new.priority
    item.context, item.run_id, item.status = new.context, run_id, new.status
    same_rules = (previous.checked_with or {}).get("rules") == (new.checked_with or {}).get("rules")
    if (previous.payload, previous.problems, before) == (new.payload, new.problems, new.status) and same_rules:
        return "unchanged"
    item.current_version += 1
    why = "The reviewer has changed the review" if rewritten else None
    _add_version(session, item, item.current_version, new, run_id, "regenerated", before, why)
    return "updated"


def _add_version(
    session: Session,
    item: WorkItem,
    number: int,
    new: Proposal,
    run_id: uuid.UUID,
    action: str,
    before: str | None,
    reason: str | None = None,
) -> None:
    session.add(
        WorkItemVersion(
            work_item_id=item.id,
            version_no=number,
            payload=new.payload,
            validation=state_of(new.problems),
            problems=new.problems,
            checked_with=new.checked_with,
        )
    )
    session.add(
        WorkItemEvent(
            work_item_id=item.id,
            action=action,
            from_status=before,
            to_status=new.status,
            from_version=number - 1 or None,
            to_version=number,
            reason=reason,
            run_id=run_id,
        )
    )
    session.flush()


def retire_unproposed(session: Session, run_id: uuid.UUID, client_id: str, types: list[WorkItemType]) -> int:
    """Closes open items this run did not propose again, unless a person has acted on them."""
    stale = session.scalars(
        select(WorkItem).where(
            WorkItem.client_id == client_id,
            WorkItem.type.in_(types),
            WorkItem.status.in_(OPEN_STATUSES),
            WorkItem.run_id.is_distinct_from(run_id),
            ~touched_by_a_person(),
        )
    ).all()
    for item in stale:
        session.add(
            WorkItemEvent(
                work_item_id=item.id,
                action="superseded",
                from_status=item.status,
                to_status=WorkItemStatus.SUPERSEDED,
                from_version=item.current_version,
                to_version=item.current_version,
                reason="A later run no longer proposes this",
                run_id=run_id,
            )
        )
    session.execute(
        update(WorkItem).where(WorkItem.id.in_([i.id for i in stale])).values(status=WorkItemStatus.SUPERSEDED)
    )
    return len(stale)


def texts_in_queue(session: Session, client_id: str, types: list[WorkItemType]) -> dict[str, str]:
    """Current wording of every live reply or post, used to spot repeats."""
    rows = session.execute(
        select(WorkItem.subject_key, WorkItemVersion.payload)
        .join(
            WorkItemVersion,
            (WorkItemVersion.work_item_id == WorkItem.id) & (WorkItemVersion.version_no == WorkItem.current_version),
        )
        .where(
            WorkItem.client_id == client_id,
            WorkItem.type.in_(types),
            WorkItem.status.not_in([WorkItemStatus.REJECTED, WorkItemStatus.SUPERSEDED]),
        )
        .order_by(WorkItem.created_at, WorkItem.subject_key)
    )
    return {key: payload["text"] for key, payload in rows if payload.get("text")}
