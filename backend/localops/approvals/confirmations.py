"""What an AI assistant asks its person to decide. The person sees the exact text, and only their click counts."""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from localops import clock
from localops.approvals.actions import Refused, act, check_possible, publish
from localops.db.models import AccessToken, Confirmation, PublishJob, User, WorkItem
from localops.domain.enums import ConfirmationState

LIFE = timedelta(minutes=30)
WHY_CLOSED = {
    "expired": f"This request is older than {LIFE.seconds // 60} minutes. Ask the assistant again, or open the item",
    "outdated": "The text has changed since this was asked. Open the item to see the latest version",
    "confirmed": "You have already confirmed this",
    "declined": "You have already declined this",
}


def ask(
    session: Session, item: WorkItem, token: AccessToken, user: User, action: str, version_no: int, reason: str | None
) -> Confirmation:
    """Saves the request for a locked item. What would be refused anyway is refused now, so that nobody is asked in
    vain. Asking twice gives the same request."""
    check_possible(session, item, user, action, version_no)
    if action == "reject" and not (reason or "").strip():
        raise Refused("reason_required", "Please give a reason")
    same = {"user_id": user.id, "work_item_id": item.id, "action": action, "version_no": version_no}
    waiting = select(Confirmation).filter_by(**same, state=ConfirmationState.WAITING)
    if row := session.scalars(waiting.where(Confirmation.expires_at > clock.now()).limit(1)).one_or_none():
        return row
    row = Confirmation(**same, token_id=token.id, reason=reason, expires_at=clock.now() + LIFE)
    session.add(row)
    session.flush()
    session.refresh(row)
    return row


def state_now(row: Confirmation, item: WorkItem) -> str:
    """Its saved state, or why it can no longer be confirmed."""
    if row.state != ConfirmationState.WAITING:
        return row.state
    if row.expires_at <= clock.now():
        return "expired"
    return "outdated" if row.version_no != item.current_version else row.state


def waiting_for(session: Session, user_id: uuid.UUID) -> list[tuple[Confirmation, WorkItem]]:
    rows = session.execute(
        select(Confirmation, WorkItem)
        .join(WorkItem, WorkItem.id == Confirmation.work_item_id)
        .where(
            Confirmation.user_id == user_id,
            Confirmation.state == ConfirmationState.WAITING,
            Confirmation.expires_at > clock.now(),
            Confirmation.version_no == WorkItem.current_version,
        )
        .order_by(Confirmation.created_at)
    )
    return [(row, item) for row, item in rows]


def confirm(session: Session, row: Confirmation, item: WorkItem, user: User, note: str | None) -> PublishJob | None:
    """Does what was asked, through the same code and checks as in the web app. If they refuse, it stays open.

    The note is what the person wrote. The assistant's own reason is only a suggestion, so it is never used here.
    """
    _check_waiting(row, item)
    job = None
    if row.action == "publish":
        job = publish(session, item, user, row.version_no)
    else:
        act(session, item, user, row.action, row.version_no, note)
    row.state, row.decided_at = ConfirmationState.CONFIRMED, clock.now()
    return job


def decline(row: Confirmation, item: WorkItem) -> None:
    _check_waiting(row, item)
    row.state, row.decided_at = ConfirmationState.DECLINED, clock.now()


def _check_waiting(row: Confirmation, item: WorkItem) -> None:
    state = state_now(row, item)
    if state != ConfirmationState.WAITING:
        raise Refused("not_waiting", WHY_CLOSED[state])
