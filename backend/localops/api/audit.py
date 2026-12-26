"""The security and administration trail. Rows are added and never changed; the database refuses it."""

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from localops.db.models import AuditEvent, User
from localops.db.session import session_scope

LONGEST = 200


def _through(request: Request) -> dict[str, str]:
    """The access token, when an AI assistant did it for the person."""
    token = getattr(request.state, "token", None)
    return {"token": str(token.id)} if token else {}


def record(
    session: Session,
    request: Request,
    action: str,
    user: User | None = None,
    client_id: str | None = None,
    **detail: Any,
) -> None:
    session.add(
        AuditEvent(
            user_id=user.id if user else None,
            client_id=client_id,
            action=action,
            request_id=request.state.request_id,
            detail=detail | _through(request),
        )
    )


def record_refusal(request: Request, client_id: str | None = None) -> None:
    """A signed-in person asked for something they may not have.

    The request itself has failed and is rolled back, so this is saved in a transaction of its own.
    """
    user_id = getattr(request.state, "user_id", None)
    if user_id is None:
        return
    with session_scope() as session:
        session.add(
            AuditEvent(
                user_id=user_id,
                client_id=client_id[:LONGEST] if client_id else None,
                action="access_refused",
                request_id=request.state.request_id,
                detail={"method": request.method, "path": request.url.path[:LONGEST]} | _through(request),
            )
        )
