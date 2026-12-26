"""Access tokens: how an AI assistant works for a person, with no more rights than the person has.

The web API reads no token from a request. The MCP server checks the token, then calls these same routes inside its
own process and says for whom. So a token is worth nothing outside the MCP server.
"""

import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from localops import clock
from localops.api.accounts import digest
from localops.api.errors import ApiError
from localops.db.models import AccessToken, User
from localops.db.session import session_scope
from localops.domain.enums import Permission

PREFIX = "localops_"  # so that a tool that looks for leaked secrets can recognise one
CALLS_A_MINUTE = 60
ON_BEHALF = "localops.access_token"  # in the ASGI scope, where nothing from outside can write

READ, DRAFT, DECIDE = Permission
# Everything an assistant can reach. Any other route refuses it, so a new route is closed until it is added here.
ROUTES = {
    "GET /me": READ,
    "GET /overview": READ,
    "GET /clients/{client_id}": READ,
    "GET /clients/{client_id}/google": READ,
    "GET /performance": READ,
    "GET /listings": READ,
    "GET /reviews": READ,
    "GET /reviews/{review_id}": READ,
    "GET /review-policy": READ,
    "GET /content": READ,
    "GET /work-items": READ,
    "GET /work-items/{item_id}": READ,
    "GET /runs/{run_id}": READ,
    "GET /usage": READ,
    "GET /feedback": READ,
    "GET /confirmations/{confirmation_id}": READ,
    "POST /runs": DRAFT,
    "POST /work-items/{item_id}/check": DRAFT,
    "POST /work-items/{item_id}/actions": DRAFT,  # only to change or check a text: see ONLY_A_PERSON
    "POST /confirmations": DECIDE,
}
ONLY_A_PERSON = "Only a person who is signed in to LocalOps can do this"


def _open(now: datetime) -> tuple:
    is_active = AccessToken.user_id.in_(select(User.id).where(User.active))
    return AccessToken.revoked_at.is_(None), AccessToken.expires_at > now, is_active


def issue(
    session: Session, user: User, name: str, client_ids: list[str], permissions: set[Permission], days: int
) -> tuple[AccessToken, str]:
    """The token itself is returned once and never stored."""
    secret = PREFIX + secrets.token_urlsafe(32)
    row = AccessToken(
        user_id=user.id,
        name=name,
        token_hash=digest(secret),
        client_ids=client_ids,
        permissions=[permission for permission in Permission if permission in permissions],
        expires_at=clock.now() + timedelta(days=days),
    )
    session.add(row)
    session.flush()
    return row, secret


def open_tokens(session: Session, user_id: uuid.UUID) -> list[AccessToken]:
    mine = select(AccessToken).where(AccessToken.user_id == user_id, *_open(clock.now()))
    return list(session.scalars(mine.order_by(AccessToken.created_at)))


def count_open(session: Session) -> dict[uuid.UUID, int]:
    rows = select(AccessToken.user_id, func.count()).where(*_open(clock.now())).group_by(AccessToken.user_id)
    return {user_id: count for user_id, count in session.execute(rows)}


def end(row: AccessToken) -> bool:
    if row.revoked_at is not None:
        return False
    row.revoked_at = clock.now()
    return True


def find(session: Session, secret: str) -> AccessToken | None:
    """The token that a request to the MCP server came with, unless it has expired or was ended."""
    return session.scalars(
        select(AccessToken).where(AccessToken.token_hash == digest(secret), *_open(clock.now()))
    ).one_or_none()


def count_call(session: Session, token_id: uuid.UUID) -> None:
    """One statement, so that calls at the same moment are counted one after the other."""
    now = clock.now()
    new_minute = AccessToken.minute_from <= now - timedelta(minutes=1)
    calls = session.scalar(
        update(AccessToken)
        .where(AccessToken.id == token_id, *_open(now))
        .values(
            minute_from=case((new_minute, now), else_=AccessToken.minute_from),
            calls=case((new_minute, 1), else_=AccessToken.calls + 1),
            last_used_at=now,
        )
        .returning(AccessToken.calls)
    )
    if calls is None:
        raise _ended()
    if calls > CALLS_A_MINUTE:
        message = f"This token has made {CALLS_A_MINUTE} calls in a minute. Wait a minute, then go on"
        raise ApiError(429, "too_many_calls", message, retry_after=60)


def _ended() -> ApiError:
    return ApiError(401, "token_ended", "This access token has expired or was ended. Create a new one in LocalOps")


def behind(request: Request) -> tuple[AccessToken, User] | None:
    """The token that the MCP server speaks for, read again for every request, and its person."""
    token_id = request.scope.get(ON_BEHALF)
    if token_id is None:
        return None
    with session_scope() as session:
        token = session.scalars(
            select(AccessToken).where(AccessToken.id == token_id, *_open(clock.now()))
        ).one_or_none()
        if token is None:
            raise _ended()
        return token, session.get_one(User, token.user_id)


def check_route(request: Request, token: AccessToken) -> None:
    route: Any = request.scope["route"]
    needed = ROUTES.get(f"{request.method} {route.path.removeprefix('/api/v1')}")
    if needed is None:
        raise needs_a_person()
    if needed not in token.permissions:
        raise ApiError(403, "not_permitted", f"This access token does not have the permission '{needed}'")


def needs_a_person() -> ApiError:
    return ApiError(403, "needs_a_person", ONLY_A_PERSON)
