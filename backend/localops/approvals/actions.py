"""What a person may do with a proposal. Every change is checked, versioned and recorded."""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from localops import logs
from localops.approvals.checks import check_in_full, check_with_code, clean_payload, is_outdated
from localops.approvals.publisher import build_request
from localops.approvals.queue import current_version
from localops.db.models import PublishJob, User, WorkItem, WorkItemEvent, WorkItemVersion
from localops.db.session import session_scope
from localops.domain.enums import CheckState, Decision, Role, WorkItemStatus
from localops.llm.gateway import Gateway
from localops.validation.meaning import state_of

S = WorkItemStatus
CHECKED = ("edit", "recheck")  # these end with the AI reading the text
ADMIN_ONLY = {"accept_unchecked"}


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


@dataclass(frozen=True)
class Readiness:
    """Whether the current text may be approved. Anything that is not a clear yes is a no."""

    state: CheckState
    outdated: bool  # the rules or facts have changed since it was checked
    accepted: bool  # an admin took responsibility for this very version, because the AI could not read it

    @property
    def ready(self) -> bool:
        return not self.outdated and (self.state == CheckState.PASSED or self.accepted)

    @property
    def can_recheck(self) -> bool:
        unread = self.state in (CheckState.PENDING, CheckState.NOT_CHECKED) and not self.accepted
        return self.outdated or unread

    @property
    def can_accept(self) -> bool:
        return self.state == CheckState.NOT_CHECKED and not self.outdated and not self.accepted


def readiness(session: Session, item: WorkItem, version: WorkItemVersion) -> Readiness:
    accepted = select(WorkItemEvent.id).where(
        WorkItemEvent.work_item_id == item.id,
        WorkItemEvent.action == "accept_unchecked",
        WorkItemEvent.to_version == version.version_no,
    )
    return Readiness(
        CheckState(version.validation),
        is_outdated(session, item, version),
        version.validation == CheckState.NOT_CHECKED and session.scalar(accepted.limit(1)) is not None,
    )


def needs_confirmation(item: WorkItem) -> bool:
    return bool(item.context.get("confirm_with_client") or item.context.get("needs_confirmation"))


def allowed_actions(item: WorkItem, user: User, check: Readiness) -> list[str]:
    if user.role == Role.VIEWER:
        return []
    actions = {name for name, rule in RULES.items() if item.status in rule.sources}
    if user.role != Role.ADMIN:
        actions -= ADMIN_ONLY | ({"approve", "reject"} if item.status == S.ESCALATED else set())
    if not check.can_recheck:
        actions -= {"recheck"}
    if not check.can_accept:
        actions -= {"accept_unchecked"}
    return [name for name in RULES if name in actions] + (["publish"] if item.status == S.APPROVED else [])


def lock_item(session: Session, item_id: uuid.UUID) -> WorkItem | None:
    """Reads the item again even if this session already has it, because someone may have changed it since."""
    query = select(WorkItem).where(WorkItem.id == item_id).with_for_update()
    return session.scalars(query.execution_options(populate_existing=True)).one_or_none()


def edit_and_check(
    item_id: uuid.UUID,
    user: User,
    action: str,
    version_no: int,
    payload: dict[str, Any] | None,
    gateway: Gateway | None,
) -> None:
    """Saves an edit, then checks it, or checks a text again.

    The words are saved first, as pending: an interrupted check loses nothing and approves nothing. No lock is held
    while Claude reads, so the result goes to the version it was made for, even if there is a newer one by then.
    """
    with session_scope() as session:
        item = session.get_one(WorkItem, item_id, with_for_update=True)
        version = _save_pending(session, item, user, action, version_no, payload)
    started = time.monotonic()
    with session_scope() as session:
        checked = check_in_full(session, session.get_one(WorkItem, item_id), version.payload, gateway)
    state = state_of(checked.problems)
    with session_scope() as session:
        logs.once_saved(
            session,
            "text_checked",
            client_id=item.client_id,
            work_item=item_id,
            version=version.version_no,
            state=state,
            problems=[problem["code"] for problem in checked.problems],
            ms=logs.since(started),
        )
        session.execute(
            update(WorkItemVersion)
            .where(WorkItemVersion.id == version.id, WorkItemVersion.validation == CheckState.PENDING)
            .values(validation=state, problems=checked.problems, checked_with=checked.checked_with)
        )


def _save_pending(
    session: Session, item: WorkItem, user: User, action: str, version_no: int, raw: dict[str, Any] | None
) -> WorkItemVersion:
    _check_allowed(session, item, user, action)
    _check_version(item, version_no)
    now = current_version(session, item)
    if action == "edit":
        if raw is None:
            raise Refused("payload_required", "There is nothing to save")
        payload, author = clean_payload(item, raw), user.id
    else:
        payload, author = now.payload, now.created_by  # the words are still those of whoever wrote them
    if action == "recheck" and now.validation == CheckState.PENDING:
        version = now  # its check was interrupted, so it can still receive its result
    else:
        item.current_version += 1
        version = WorkItemVersion(
            work_item_id=item.id, version_no=item.current_version, payload=payload, created_by=author
        )
        session.add(version)
    _record(session, item, user, action, item.status, now.version_no, None)
    return version


def act(
    session: Session,
    item: WorkItem,
    user: User,
    action: str,
    version_no: int,
    reason: str | None = None,
) -> None:
    """Applies one action to a locked item, or raises Refused and changes nothing. Edits go to `edit_and_check`."""
    assert action not in CHECKED, "an edit has to be checked"
    _check_allowed(session, item, user, action)
    _check_version(item, version_no)
    rule, reason = RULES[action], (reason or "").strip() or None
    if rule.needs_reason and not reason:
        raise Refused("reason_required", "Please give a reason")

    before, version_before = item.status, item.current_version
    if action == "approve":
        _check_ready(session, item, current_version(session, item))
        if needs_confirmation(item) and not reason:
            raise Refused("confirmation_required", "Confirm this with the client first, then note who confirmed it")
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
    if version.validation != CheckState.PASSED:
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
    _check_ready(session, item, version)
    job = PublishJob(
        work_item_id=item.id, version_no=version.version_no, request=build_request(item, version), created_by=user.id
    )
    session.add(job)
    before = item.status
    item.status = S.PUBLISHED_SIMULATED
    _record(session, item, user, "publish", before, item.current_version, None)
    return job


def _check_allowed(session: Session, item: WorkItem, user: User, action: str) -> None:
    check = readiness(session, item, current_version(session, item))
    if action in allowed_actions(item, user, check):
        return
    if user.role == Role.VIEWER:
        raise Refused("forbidden", "Viewers can read but not change anything")
    if user.role != Role.ADMIN and action in ADMIN_ONLY:
        raise Refused("forbidden", "Only an admin can accept a text that the AI check has not read")
    if item.status == S.ESCALATED and action in ("approve", "reject"):
        raise Refused("forbidden", "This is escalated, so only an admin can approve or reject it")
    if action in ("recheck", "accept_unchecked") and item.status in RULES[action].sources:
        raise Refused(
            "wrong_status", f"The check of this text is {check.state.replace('_', ' ')}, so there is no need"
        )
    status = item.status.replace("_", " ").lower()
    raise Refused("wrong_status", f"This item is {status}, so you cannot {action} it")


def _check_version(item: WorkItem, version_no: int) -> None:
    if version_no != item.current_version:
        raise Refused(
            "conflict",
            "Someone changed this item after you opened it. Check the latest version",
            current_version=item.current_version,
        )


def _check_ready(session: Session, item: WorkItem, version: WorkItemVersion) -> None:
    """The gate before approval, and again before publishing."""
    check = readiness(session, item, version)
    if check.state == CheckState.PENDING:
        raise Refused("pending", "This text is still being checked. If that takes more than a minute, check it again")
    if check.state == CheckState.FAILED:
        raise Refused("has_problems", "Fix the listed problems before approving", problems=version.problems)
    if check.state == CheckState.NOT_CHECKED and not check.accepted:
        message = "The AI check has not read this text. Check it again, or ask an admin to accept it with a reason"
        raise Refused("not_checked", message, problems=version.problems)
    _check_facts(session, item, version)
    if check.outdated:
        first = "Reopen it and check it again" if item.status == S.APPROVED else "Check it again"
        raise Refused("outdated", f"The rules have changed since this text was checked. {first}")


def _check_facts(session: Session, item: WorkItem, version: WorkItemVersion) -> None:
    """An offer, a location or a brand rule can change after the draft, and again after the approval."""
    _, changed = check_with_code(session, item, version.payload, repeats=False)
    if changed:
        found = "; ".join(problem.message for problem in changed)
        details = [problem.as_dict() for problem in changed]
        raise Refused("has_problems", f"The facts have changed since this was written. {found}", problems=details)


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
    logs.once_saved(
        session,
        "decision",
        client_id=item.client_id,
        work_item=item.id,
        version=item.current_version,
        action=action,
        from_status=before,
        to_status=item.status,
        user_id=user.id,
    )
