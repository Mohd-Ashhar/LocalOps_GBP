"""Emails the team when something serious waits for a person.

An alert is saved together with the escalation, and the worker sends it. An email holds the client, the location, the
kind of problem and a link. The review and the reviewer's name stay in LocalOps, behind the sign-in.
"""

import logging
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from localops import clock, logs
from localops.db.models import ClientRow, EscalationAlert, WorkflowRun, WorkItem, WorkItemEvent
from localops.db.session import session_scope
from localops.domain.enums import AlertState, WorkItemStatus
from localops.settings import get_settings

URL = "https://api.resend.com/emails"
# After each failed try. All of them fit in the 24 hours in which Resend recognises a repeated request.
WAITS = [timedelta(minutes=m) for m in (1, 5, 15, 60, 240, 480)]
TIMEOUT = 15
SHOWN = 20  # links in one email


class NotSent(Exception):
    """Resend did not take the email. The message is for an admin."""


@dataclass(frozen=True)
class Email:
    subject: str
    text: str


def recipients() -> list[str]:
    """Nobody means that alerts are off."""
    return [address.strip() for address in get_settings().alert_to.split(",") if address.strip()]


# --- When something is escalated ------------------------------------------------------------------


def about(session: Session, client_id: str, items: Iterable[uuid.UUID], run_id: uuid.UUID | None = None) -> None:
    """Saves an alert in the transaction that escalates, so neither exists without the other."""
    ids = [str(item) for item in items]
    if ids and recipients():
        session.add(EscalationAlert(client_id=client_id, run_id=run_id, item_ids=ids, next_try_at=clock.now()))


def after_run(session: Session, run: WorkflowRun) -> None:
    """One alert for everything that this run escalated. What was escalated before is not reported again."""
    newly = or_(
        WorkItemEvent.from_status.is_(None),
        WorkItemEvent.from_status != WorkItemStatus.ESCALATED,
        WorkItemEvent.reason.is_not(None),  # the reviewer has changed the review
    )
    escalated = session.scalars(
        select(WorkItemEvent.work_item_id)
        .where(
            WorkItemEvent.run_id == run.id,
            WorkItemEvent.action.in_(["created", "regenerated"]),
            WorkItemEvent.to_status == WorkItemStatus.ESCALATED,
            newly,
        )
        .order_by(WorkItemEvent.id)
    ).all()
    # A run that was resumed ends twice.
    earlier = session.scalars(select(EscalationAlert.item_ids).where(EscalationAlert.run_id == run.id)).all()
    told = {item for ids in earlier for item in ids}
    about(session, run.client_id, dict.fromkeys(item for item in escalated if str(item) not in told), run.id)


# --- Sending --------------------------------------------------------------------------------------


def send_next(http: httpx.Client) -> bool:
    """Sends the alert that is due the longest. Returns False if there is none."""
    with session_scope() as session:
        alert = session.scalars(
            select(EscalationAlert)
            .where(EscalationAlert.state == AlertState.WAITING, EscalationAlert.next_try_at <= clock.now())
            .order_by(EscalationAlert.next_try_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).one_or_none()
        if alert is None:
            return False
        alert_id, client_id = alert.id, alert.client_id
        email = write(session, alert)
        alert.tries += 1
        tries, last_try = alert.tries, alert.tries > len(WAITS)
        # Set before sending. If the worker stops now, another try follows, and Resend sends the email only once.
        alert.next_try_at = clock.now() + WAITS[min(tries, len(WAITS)) - 1]
        if email is None:
            alert.state, alert.next_try_at = AlertState.NOT_NEEDED, None
    if email is None:
        return True
    problem = None
    try:
        send(http, email, recipients(), key=str(alert_id))
    except NotSent as error:
        problem = str(error)
    with session_scope() as session:
        alert = session.get_one(EscalationAlert, alert_id, with_for_update=True)
        alert.problem = problem
        if problem is None:
            alert.state, alert.sent_at, alert.next_try_at = AlertState.SENT, clock.now(), None
        elif last_try:
            alert.state, alert.next_try_at = AlertState.FAILED, None
        level = logging.INFO if problem is None else logging.WARNING
        logs.once_saved(session, "alert", level, client_id=client_id, state=alert.state, attempt=tries)
    return True


def write(session: Session, alert: EscalationAlert) -> Email | None:
    """Only what still waits for a decision. None if somebody was faster."""
    ids = [uuid.UUID(item) for item in alert.item_ids]
    waiting = select(WorkItem).where(WorkItem.id.in_(ids), WorkItem.status == WorkItemStatus.ESCALATED)
    items = session.scalars(waiting.order_by(WorkItem.created_at, WorkItem.id)).all()
    if not items:
        return None
    client = session.get_one(ClientRow, alert.client_id).client_name
    count = f"{len(items)} {'item needs' if len(items) == 1 else 'items need'}"
    lines = [f"{count} a decision by a person at {client}. Nothing is sent to a customer until then.", ""]
    for item in items[:SHOWN]:
        kinds = ", ".join(kind.replace("_", " ") for kind in item.context.get("intents", []))
        lines += [
            f"- {item.title}{f' ({kinds})' if kinds else ''}",
            f"  {get_settings().web_url}/approvals?view=all&item={item.id}",
        ]
    if len(items) > SHOWN:
        lines.append(f"- and {len(items) - SHOWN} more: {get_settings().web_url}/approvals?view=escalated")
    lines += ["", "The reviews themselves are only shown in LocalOps, after signing in."]
    return Email(" ".join(f"Urgent: {count} a decision at {client}".split()), "\n".join(lines))


def send(http: httpx.Client, email: Email, to: list[str], key: str) -> None:
    """`key` names this email, so Resend sends it once however often we ask."""
    secret = get_settings().resend_api_key
    if not to:
        raise NotSent("ALERT_TO is empty")
    if not secret or not secret.get_secret_value():
        raise NotSent("RESEND_API_KEY is empty")
    body = {"from": get_settings().alert_from, "to": to, "subject": email.subject, "text": email.text}
    headers = {"Authorization": f"Bearer {secret.get_secret_value()}", "Idempotency-Key": key}
    try:
        answer = http.post(URL, json=body, headers=headers)
    except httpx.HTTPError as error:
        raise NotSent(f"Resend gave no answer ({type(error).__name__})") from None
    if answer.is_success:
        return
    try:
        said = answer.json()
        name, message = str(said.get("name")), str(said.get("message"))
    except (ValueError, AttributeError):
        name, message = "unknown", "no explanation"
    if name == "invalid_idempotent_request":
        return  # it was sent before, and an item has been decided since then
    raise NotSent(f"Resend refused it ({answer.status_code}): {message}"[:300])


def send_test() -> list[str]:
    """Tries the settings with one harmless email. Returns who gets it, or raises NotSent."""
    to = recipients()
    text = "Email alerts from LocalOps work. You will get one when a review or a text needs an urgent decision."
    with httpx.Client(timeout=TIMEOUT) as http:
        send(http, Email("LocalOps test alert", text), to, key=str(uuid.uuid4()))
    return to


def work_forever(idle_seconds: float = 5.0) -> None:
    """Runs next to the worker, so an alert does not have to wait for a long run."""
    with httpx.Client(timeout=TIMEOUT) as http:
        while True:
            try:
                if send_next(http):
                    continue
            except Exception as error:  # the next alert must not wait for a person to restart this
                logs.unexpected("alert_error", error)
            time.sleep(idle_seconds)
