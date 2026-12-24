"""What a person may do with a proposal. Every change is checked, versioned and recorded."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.approvals.checks import validate_payload
from localops.approvals.publisher import build_request
from localops.approvals.queue import current_version
from localops.db.models import PublishJob, User, WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import Decision, Role, WorkItemStatus

S = WorkItemStatus
# A problem of this kind asks the reader to take care. Any other problem blocks approval until it is fixed.
WARNINGS = {"not_checked"}


class Refused(Exception):
    """The action is not allowed. `code` lets the interface respond helpfully."""

    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


@dataclass(frozen=True)
class Rule:
    sources: tuple[WorkItemStatus, ...]
    target: WorkItemStatus | None  # None: stays where it is, or goes back to where it was
    needs_reason: bool = False


RULES = {
    "edit": Rule((S.PENDING_REVIEW, S.CLARIFICATION, S.ESCALATED), None),
    "approve": Rule((S.PENDING_REVIEW, S.ESCALATED), S.APPROVED),
    "reject": Rule((S.PENDING_REVIEW, S.CLARIFICATION, S.ESCALATED), S.REJECTED, needs_reason=True),
    "ask": Rule((S.PENDING_REVIEW,), S.CLARIFICATION, needs_reason=True),
    "answer": Rule((S.CLARIFICATION,), S.PENDING_REVIEW, needs_reason=True),
    "escalate": Rule((S.PENDING_REVIEW, S.CLARIFICATION), S.ESCALATED, needs_reason=True),
    "reopen": Rule((S.APPROVED, S.REJECTED), None, needs_reason=True),
}


def blocking(problems: list[dict[str, str]]) -> list[dict[str, str]]:
    return [problem for problem in problems if problem["code"] not in WARNINGS]


def needs_confirmation(item: WorkItem) -> bool:
    return bool(item.context.get("confirm_with_client") or item.context.get("needs_confirmation"))


def allowed_actions(item: WorkItem, user: User) -> list[str]:
    if user.role == Role.VIEWER:
        return []
    actions = [name for name, rule in RULES.items() if item.status in rule.sources]
    if item.status == S.ESCALATED and user.role != Role.ADMIN:
        actions = [name for name in actions if name not in ("approve", "reject")]
    return actions + (["publish"] if item.status == S.APPROVED else [])


def lock_item(session: Session, item_id: uuid.UUID) -> WorkItem | None:
    return session.scalars(select(WorkItem).where(WorkItem.id == item_id).with_for_update()).one_or_none()


def act(
    session: Session,
    item: WorkItem,
    user: User,
    action: str,
    version_no: int,
    reason: str | None = None,
    payload: dict[str, Any] | None = None,
) -> None:
    """Applies one action to a locked item, or raises Refused and changes nothing."""
    _check_allowed(item, user, action)
    _check_version(item, version_no)
    rule, reason = RULES[action], (reason or "").strip() or None
    if rule.needs_reason and not reason:
        raise Refused("reason_required", "Please give a reason")

    before, version_before = item.status, item.current_version
    if action == "edit":
        _save_edit(session, item, user, payload)
    elif action == "approve":
        _check_can_approve(item, current_version(session, item), reason)
        item.status = S.APPROVED
    elif action == "reopen":
        item.status = _status_before_decision(session, item)
    else:
        item.status = rule.target
    _record(session, item, user, action, before, version_before, reason)


def approve_many(
    session: Session, chosen: list[tuple[uuid.UUID, int]], user: User, may_see: Callable[[str], bool]
) -> list[dict[str, Any]]:
    """Bulk approval is only for proposals with nothing left to judge."""
    results = []
    for item_id, version_no in chosen:
        item = lock_item(session, item_id)
        if item is None or not may_see(item.client_id):
            results.append({"id": item_id, "approved": False, "message": "Not found"})
            continue
        try:
            if reason := why_not_bulk(item, current_version(session, item)):
                raise Refused("not_eligible", reason)
            act(session, item, user, "approve", version_no)
            results.append({"id": item_id, "approved": True, "message": None})
        except Refused as refused:
            results.append({"id": item_id, "approved": False, "message": str(refused)})
    return results


def why_not_bulk(item: WorkItem, version: WorkItemVersion) -> str | None:
    if item.status != S.PENDING_REVIEW:
        return "It is not waiting for a simple approval"
    if version.problems:
        return "It did not pass every check"
    if needs_confirmation(item):
        return "It needs confirming with the client"
    if item.type == "review_reply" and item.lane != Decision.AUTO_APPROVE:
        return "This review needs individual attention"
    if item.type == "listing_fix":
        return "Listing changes are approved one at a time"
    return None


def publish(session: Session, item: WorkItem, user: User, version_no: int) -> PublishJob:
    """Records the request Google would get. Nothing is sent: there is no Google client in this code."""
    _check_allowed(item, user, "publish")
    _check_version(item, version_no)
    version = current_version(session, item)
    job = PublishJob(
        work_item_id=item.id, version_no=version.version_no, request=build_request(item, version), created_by=user.id
    )
    session.add(job)
    before = item.status
    item.status = S.PUBLISHED_SIMULATED
    _record(session, item, user, "publish", before, item.current_version, None)
    return job


def _check_allowed(item: WorkItem, user: User, action: str) -> None:
    if action in allowed_actions(item, user):
        return
    if user.role == Role.VIEWER:
        raise Refused("forbidden", "Viewers can read but not change anything")
    if item.status == S.ESCALATED and action in ("approve", "reject"):
        raise Refused("forbidden", "This is escalated, so only an admin can approve or reject it")
    status = item.status.replace("_", " ").lower()
    raise Refused("wrong_status", f"This item is {status}, so you cannot {action} it")


def _check_version(item: WorkItem, version_no: int) -> None:
    if version_no != item.current_version:
        raise Refused(
            "conflict",
            "Someone changed this item after you opened it. Check the latest version",
            current_version=item.current_version,
        )


def _check_can_approve(item: WorkItem, version: WorkItemVersion, reason: str | None) -> None:
    if problems := blocking(version.problems):
        raise Refused("has_problems", "Fix the listed problems before approving", problems=problems)
    if needs_confirmation(item) and not reason:
        raise Refused("confirmation_required", "Confirm this with the client first, then note who confirmed it")


def _save_edit(session: Session, item: WorkItem, user: User, payload: dict[str, Any] | None) -> None:
    if payload is None:
        raise Refused("payload_required", "There is nothing to save")
    checked, problems = validate_payload(session, item, payload)
    item.current_version += 1
    session.add(
        WorkItemVersion(
            work_item_id=item.id,
            version_no=item.current_version,
            payload=checked,
            problems=[problem.as_dict() for problem in problems],
            created_by=user.id,
        )
    )


def _status_before_decision(session: Session, item: WorkItem) -> str:
    """Goes back to where the decision was made, so reopening cannot be used to skip an escalation."""
    status = session.scalar(
        select(WorkItemEvent.from_status)
        .where(WorkItemEvent.work_item_id == item.id, WorkItemEvent.action.in_(["approve", "reject"]))
        .order_by(WorkItemEvent.id.desc())
        .limit(1)
    )
    return status or S.PENDING_REVIEW


def _record(
    session: Session, item: WorkItem, user: User, action: str, before: str, version_before: int, reason: str | None
) -> None:
    session.add(
        WorkItemEvent(
            work_item_id=item.id,
            action=action,
            from_status=before,
            to_status=item.status,
            from_version=version_before,
            to_version=item.current_version,
            user_id=user.id,
            reason=reason,
            run_id=item.run_id,
        )
    )
    session.flush()
