"""Puts proposals in front of a human. A new run never overwrites something a person has touched."""

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, aliased

from localops.approvals.target import digest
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


# What an item may always keep about its subject: our decision, the client's own data, and IDs. The rest is a copy of
# what Google shows, which google/expiry.py takes out when it is too old.
OURS = {
    *("review_id", "listing_id", "client_id", "location_id", "decision", "risk_level", "theme", "decided_by"),
    *("model", "prompt_version", "issue_type", "field", "severity", "correct_value", "official"),
    *("confirm_with_client", "needs_confirmation"),
}


def what_it_said(review: dict[str, Any]) -> str:
    """A digest of a review, which can still be compared after the review itself was deleted here."""
    return review.get("digest") or digest(json.dumps([review["rating"], review["text"]]))


CLEARED = "cleared"  # the event when LocalOps closes an item because nobody can see what it is about any more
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
    rewritten = new.type == WorkItemType.REVIEW_REPLY and what_it_said(new.context) != what_it_said(item.context)
    touched = session.scalar(select(touched_by_a_person()).where(WorkItem.id == item.id))
    if "cleared_at" in item.context and not rewritten:
        _show_again(session, item, new, run_id, touched)
    decided = touched or item.status not in (*OPEN_STATUSES, WorkItemStatus.SUPERSEDED)
    if item.status in PUBLISHED or (decided and not rewritten):
        return "kept"

    previous = current_version(session, item)
    before = item.status
    newly_escalated = new.status == WorkItemStatus.ESCALATED and before != WorkItemStatus.ESCALATED
    worth_keeping = previous.payload.get("text") or before == WorkItemStatus.ESCALATED
    same_rules = (previous.checked_with or {}).get("rules") == (new.checked_with or {}).get("rules")
    # Under the same facts and rules, a draft that needs editing is no improvement on one that passed. A pass under
    # earlier rules proves nothing today, and approval would refuse that text.
    worse = bool(new.problems) and not previous.problems and new.context == item.context and same_rules
    if (new.failed or worse) and before in OPEN_STATUSES and worth_keeping and not (newly_escalated or rewritten):
        item.run_id = run_id
        return "kept"
    item.title, item.lane, item.priority = new.title, new.lane, new.priority
    item.location_id = new.location_id
    item.context, item.run_id, item.status = new.context, run_id, new.status
    if (previous.payload, previous.problems, before) == (new.payload, new.problems, new.status) and same_rules:
        return "unchanged"
    item.current_version += 1
    why = "The reviewer has changed the review" if rewritten else None
    _add_version(session, item, item.current_version, new, run_id, "regenerated", before, why)
    return "updated"


def _show_again(session: Session, item: WorkItem, new: Proposal, run_id: uuid.UUID, touched: bool) -> None:
    """Google's content was deleted here, and now it has been read again. A decision and a person's own words stay as
    they were, so an item that was only closed because of the deletion opens again with the same version."""
    item.title = new.title
    item.context = new.context | {key: value for key, value in item.context.items() if key in OURS}
    closed = session.scalars(
        select(WorkItemEvent).where(WorkItemEvent.work_item_id == item.id).order_by(WorkItemEvent.id.desc()).limit(1)
    ).one()
    if touched and closed.action == CLEARED:
        item.status, item.location_id, item.run_id = closed.from_status, new.location_id, run_id
        add_event(session, item, "shown_again", closed.to_status, "It was read from Google again")


def add_event(session: Session, item: WorkItem, action: str, before: str, reason: str) -> None:
    """Something that LocalOps did to the item itself, and not to its words."""
    session.add(
        WorkItemEvent(
            work_item_id=item.id,
            action=action,
            from_status=before,
            to_status=item.status,
            from_version=item.current_version,
            to_version=item.current_version,
            reason=reason,
            run_id=item.run_id,
        )
    )
    session.flush()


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
