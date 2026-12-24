"""What a person may do with a proposal. Every change is checked, versioned and recorded."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.approvals.checks import Checked, check_in_full, check_with_code
from localops.approvals.publisher import build_request
from localops.approvals.queue import current_version
from localops.db.models import PublishJob, User, WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import Decision, Role, WorkItemStatus
from localops.llm.gateway import Gateway
from localops.settings import load_config
from localops.validation.meaning import NOT_CHECKED
from localops.validation.text import brand_rules

S = WorkItemStatus
Problems = list[dict[str, str]]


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
    "recheck": Rule((S.PENDING_REVIEW, S.CLARIFICATION, S.ESCALATED), None),
    "accept_unchecked": Rule((S.PENDING_REVIEW, S.CLARIFICATION, S.ESCALATED), None, needs_reason=True),
    "approve": Rule((S.PENDING_REVIEW, S.ESCALATED), S.APPROVED),
    "reject": Rule((S.PENDING_REVIEW, S.CLARIFICATION, S.ESCALATED), S.REJECTED, needs_reason=True),
    "ask": Rule((S.PENDING_REVIEW,), S.CLARIFICATION, needs_reason=True),
    "answer": Rule((S.CLARIFICATION,), S.PENDING_REVIEW, needs_reason=True),
    "escalate": Rule((S.PENDING_REVIEW, S.CLARIFICATION), S.ESCALATED, needs_reason=True),
    "reopen": Rule((S.APPROVED, S.REJECTED), None, needs_reason=True),
}


def open_problems(session: Session, item: WorkItem, version: WorkItemVersion) -> Problems:
    """What still stops approval. "Not checked" stops counting once someone has accepted this very version."""
    if any(problem["code"] == NOT_CHECKED for problem in version.problems):
        accepted = select(WorkItemEvent.id).where(
            WorkItemEvent.work_item_id == item.id,
            WorkItemEvent.action == "accept_unchecked",
            WorkItemEvent.to_version == version.version_no,
        )
        if session.scalar(accepted.limit(1)):
            return [problem for problem in version.problems if problem["code"] != NOT_CHECKED]
    return version.problems


def only_unchecked(problems: Problems) -> bool:
    return {problem["code"] for problem in problems} == {NOT_CHECKED}


def who_may_accept(item: WorkItem) -> Role:
    """The role that may take responsibility for a text the AI check could not read."""
    policy = load_config("approvals")["accept_unchecked"]
    if item.status == S.ESCALATED:
        return Role(policy["escalated"])
    return Role(policy["healthcare" if brand_rules(item.client_id)["healthcare"] else "default"])


def needs_confirmation(item: WorkItem) -> bool:
    return bool(item.context.get("confirm_with_client") or item.context.get("needs_confirmation"))


def allowed_actions(item: WorkItem, user: User, problems: Problems) -> list[str]:
    """`problems` are the ones still open."""
    if user.role == Role.VIEWER:
        return []
    actions = {name for name, rule in RULES.items() if item.status in rule.sources}
    if item.status == S.ESCALATED and user.role != Role.ADMIN:
        actions -= {"approve", "reject"}
    if not only_unchecked(problems):
        actions -= {"recheck", "accept_unchecked"}
    elif user.role != Role.ADMIN and who_may_accept(item) == Role.ADMIN:
        actions -= {"accept_unchecked"}
    return [name for name in RULES if name in actions] + (["publish"] if item.status == S.APPROVED else [])


def lock_item(session: Session, item_id: uuid.UUID) -> WorkItem | None:
    """Reads the item again even if this session already has it, because someone may have changed it since."""
    query = select(WorkItem).where(WorkItem.id == item_id).with_for_update()
    return session.scalars(query.execution_options(populate_existing=True)).one_or_none()


def check_before_locking(
    session: Session,
    item: WorkItem,
    user: User,
    action: str,
    version_no: int,
    payload: dict[str, Any] | None,
    gateway: Gateway | None,
) -> Checked | None:
    """The slow part of an edit. `act` compares the version again once the item is locked."""
    if action not in ("edit", "recheck"):
        return None
    version = current_version(session, item)
    _check_allowed(session, item, user, action)
    _check_version(item, version_no)
    raw = payload if action == "edit" else version.payload
    if raw is None:
        raise Refused("payload_required", "There is nothing to save")
    return check_in_full(session, item, raw, gateway)


def act(
    session: Session,
    item: WorkItem,
    user: User,
    action: str,
    version_no: int,
    reason: str | None = None,
    checked: Checked | None = None,
) -> None:
    """Applies one action to a locked item, or raises Refused and changes nothing."""
    _check_allowed(session, item, user, action)
    _check_version(item, version_no)
    rule, reason = RULES[action], (reason or "").strip() or None
    if rule.needs_reason and not reason:
        raise Refused("reason_required", "Please give a reason")

    before, version_before = item.status, item.current_version
    if action in ("edit", "recheck"):
        assert checked is not None, "check_before_locking comes first"
        _save_version(session, item, user, action, checked)
    elif action == "approve":
        _check_can_approve(session, item, current_version(session, item), reason)
        item.status = S.APPROVED
    elif action == "reopen":
        item.status = _status_before_decision(session, item)
    elif rule.target:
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
    _check_allowed(session, item, user, "publish")
    _check_version(item, version_no)
    version = current_version(session, item)
    _check_facts(session, item, version)
    job = PublishJob(
        work_item_id=item.id, version_no=version.version_no, request=build_request(item, version), created_by=user.id
    )
    session.add(job)
    before = item.status
    item.status = S.PUBLISHED_SIMULATED
    _record(session, item, user, "publish", before, item.current_version, None)
    return job


def _check_allowed(session: Session, item: WorkItem, user: User, action: str) -> None:
    problems = open_problems(session, item, current_version(session, item))
    if action in allowed_actions(item, user, problems):
        return
    if user.role == Role.VIEWER:
        raise Refused("forbidden", "Viewers can read but not change anything")
    if item.status == S.ESCALATED and action in ("approve", "reject"):
        raise Refused("forbidden", "This is escalated, so only an admin can approve or reject it")
    if action in ("recheck", "accept_unchecked") and item.status in RULES[action].sources:
        if only_unchecked(problems):
            raise Refused("forbidden", "Only an admin can accept this text without the AI check")
        raise Refused("wrong_status", "Only a text whose single problem is the missing AI check can use this")
    status = item.status.replace("_", " ").lower()
    raise Refused("wrong_status", f"This item is {status}, so you cannot {action} it")


def _check_version(item: WorkItem, version_no: int) -> None:
    if version_no != item.current_version:
        raise Refused(
            "conflict",
            "Someone changed this item after you opened it. Check the latest version",
            current_version=item.current_version,
        )


def _check_can_approve(session: Session, item: WorkItem, version: WorkItemVersion, reason: str | None) -> None:
    if problems := open_problems(session, item, version):
        if only_unchecked(problems):
            message = "The AI check has not read this text. Check it again, or have someone accept it with a reason"
            raise Refused("not_checked", message, problems=problems)
        raise Refused("has_problems", "Fix the listed problems before approving", problems=problems)
    _check_facts(session, item, version)
    if needs_confirmation(item) and not reason:
        raise Refused("confirmation_required", "Confirm this with the client first, then note who confirmed it")


def _check_facts(session: Session, item: WorkItem, version: WorkItemVersion) -> None:
    """An offer, a location or a brand rule can change after the draft, and again after the approval."""
    _, changed = check_with_code(session, item, version.payload, repeats=False)
    if changed:
        found = "; ".join(problem.message for problem in changed)
        details = [problem.as_dict() for problem in changed]
        raise Refused("has_problems", f"The facts have changed since this was written. {found}", problems=details)


def _save_version(session: Session, item: WorkItem, user: User, action: str, checked: Checked) -> None:
    now = current_version(session, item)
    author = user.id
    if action == "recheck":
        if checked.problems == now.problems:
            return  # the attempt is still recorded as an event
        author = now.created_by  # the words are still those of whoever wrote them
    item.current_version += 1
    session.add(
        WorkItemVersion(
            work_item_id=item.id,
            version_no=item.current_version,
            payload=checked.payload,
            problems=checked.problems,
            created_by=author,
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
