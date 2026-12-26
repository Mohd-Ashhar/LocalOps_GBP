"""AI assistants: the tokens they work with, and what they ask a person to confirm."""

import uuid

from fastapi import APIRouter, Request
from sqlalchemy.orm import Session

from localops.api import tokens
from localops.api.access import Access, Db, Editor, Scope
from localops.api.accounts import check_password
from localops.api.audit import record
from localops.api.errors import ApiError, not_found, not_yours
from localops.api.routes.work_items import get_item, record_publishing
from localops.api.schemas import ConfirmationIn, ConfirmationOut, ConfirmIn, NewToken, TokenIn, TokenOut
from localops.approvals import confirmations
from localops.db.models import AccessToken, Confirmation, WorkItem
from localops.domain.enums import Permission, Role
from localops.settings import get_settings

router = APIRouter(tags=["assistants"])


@router.get("/access-tokens")
def list_tokens(session: Db, access: Access) -> list[TokenOut]:
    return [TokenOut.model_validate(row) for row in tokens.open_tokens(session, access.user.id)]


@router.post("/access-tokens", status_code=201)
def create_token(session: Db, access: Access, request: Request, body: TokenIn) -> NewToken:
    if check_password(request, access.user.email, body.password) is None:
        raise ApiError(422, "wrong_password", "The password is not right")
    for client_id in body.client_ids:
        access.require(client_id, "This client")
    if access.user.role == Role.VIEWER and body.permissions - {Permission.READ}:
        raise ApiError(403, "forbidden", "Viewers can only let an assistant read")
    allowed = body.permissions | {Permission.READ}  # the others make no sense without it
    row, secret = tokens.issue(
        session, access.user, body.name.strip(), sorted(set(body.client_ids)), allowed, body.days
    )
    what = {"access_token": str(row.id), "permissions": row.permissions, "clients": row.client_ids}
    record(session, request, "access_token_created", access.user, **what)
    session.refresh(row)
    return NewToken(**TokenOut.model_validate(row).model_dump(), token=secret, connect_to=get_settings().mcp_url)


@router.delete("/access-tokens/{token_id}", status_code=204)
def end_token(session: Db, access: Access, request: Request, token_id: uuid.UUID) -> None:
    """Takes effect at once: the token is read again for every call."""
    row = session.get(AccessToken, token_id)
    if row is None or row.user_id != access.user.id:
        raise not_found("This access token")
    if tokens.end(row):
        record(session, request, "access_token_ended", access.user, access_token=str(row.id))


# --- Confirmations --------------------------------------------------------------------------------


def _out(session: Session, row: Confirmation, item: WorkItem) -> ConfirmationOut:
    columns = ("id", "work_item_id", "version_no", "action", "reason", "created_at", "expires_at", "decided_at")
    return ConfirmationOut(
        **{column: getattr(row, column) for column in columns},
        client_id=item.client_id,
        title=item.title,
        item_status=item.status,
        asked_by=session.get_one(AccessToken, row.token_id).name,
        state=confirmations.state_now(row, item),
        link=f"{get_settings().web_url}/confirm?request={row.id}",
    )


@router.post("/confirmations", status_code=201)
def ask_to_confirm(session: Db, access: Editor, request: Request, body: ConfirmationIn) -> ConfirmationOut:
    """Only for an AI assistant. A signed-in person approves, rejects and publishes directly."""
    if access.token is None:
        raise ApiError(409, "not_an_assistant", "You are signed in, so you can do this yourself on the item's page")
    item = get_item(session, access, body.work_item_id, lock=True)
    row = confirmations.ask(session, item, access.token, access.user, body.action, body.version_no, body.reason)
    what = {"confirmation": str(row.id), "work_item": str(item.id), "version": row.version_no, "what": row.action}
    record(session, request, "confirmation_asked", access.user, item.client_id, **what)
    return _out(session, row, item)


@router.get("/confirmations")
def list_confirmations(session: Db, access: Access) -> list[ConfirmationOut]:
    """What is waiting for this person."""
    waiting = confirmations.waiting_for(session, access.user.id)
    return [_out(session, row, item) for row, item in waiting if access.sees(item.client_id)]


@router.get("/confirmations/{confirmation_id}")
def read_confirmation(session: Db, access: Access, confirmation_id: uuid.UUID) -> ConfirmationOut:
    row, item = _get(session, access, confirmation_id)
    return _out(session, row, item)


@router.post("/confirmations/{confirmation_id}/confirm")
def confirm(
    session: Db, access: Editor, request: Request, confirmation_id: uuid.UUID, body: ConfirmIn
) -> ConfirmationOut:
    row, item = _get(session, access, confirmation_id, lock=True)
    job = confirmations.confirm(session, row, item, access.user, body.note)
    record(session, request, "confirmation_given", access.user, item.client_id, confirmation=str(row.id))
    if job:
        record_publishing(session, request, access.user, item, job)
    return _out(session, row, item)


@router.post("/confirmations/{confirmation_id}/decline")
def decline(session: Db, access: Editor, request: Request, confirmation_id: uuid.UUID) -> ConfirmationOut:
    row, item = _get(session, access, confirmation_id, lock=True)
    confirmations.decline(row, item)
    record(session, request, "confirmation_declined", access.user, item.client_id, confirmation=str(row.id))
    return _out(session, row, item)


def _get(
    session: Session, access: Scope, confirmation_id: uuid.UUID, lock: bool = False
) -> tuple[Confirmation, WorkItem]:
    """Only for the person who was asked, and only while they still have access to the client."""
    row = session.get(Confirmation, confirmation_id)
    if row is None:
        raise not_found("This request")
    if row.user_id != access.user.id:
        raise not_yours("This request", session.get_one(WorkItem, row.work_item_id).client_id)
    item = get_item(session, access, row.work_item_id, lock)
    session.refresh(row)  # someone may have answered it while we waited for the item
    return row, item
