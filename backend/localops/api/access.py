"""Who is asking, and which clients they may see. Every route goes through here."""

import hashlib
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Cookie, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from localops.api.errors import ApiError, not_found
from localops.db.models import AuditEvent, ClientRow, User, UserClient, UserSession
from localops.db.session import session_scope
from localops.domain.enums import Role
from localops.settings import get_settings

COOKIE = "localops_session"
MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)
hasher = PasswordHasher()
# Checked when an email is unknown, so the answer takes as long as it does for a real user.
_NOBODY = hasher.hash(secrets.token_hex(16))


def db() -> Iterator[Session]:
    with session_scope() as session:
        yield session


# "function" scope commits before the response goes out, so the next request sees the change.
Db = Annotated[Session, Depends(db, scope="function")]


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
            detail=detail,
        )
    )


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(request: Request, email: str, password: str) -> tuple[str, User]:
    """Returns a session token. Only its hash is stored, so a copy of the database cannot be used to sign in."""
    email = email.strip().casefold()
    with session_scope() as session:
        failures = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.action == "sign_in_failed",
                AuditEvent.entity_id == _digest(email),
                AuditEvent.created_at > datetime.now(UTC) - FAILURE_WINDOW,
            )
        )
        if failures >= MAX_FAILURES:
            raise ApiError(429, "too_many_attempts", "Too many failed sign-ins. Try again in 15 minutes")
        user = session.scalars(select(User).where(User.email == email, User.active)).one_or_none()
        try:
            hasher.verify(user.password_hash if user else _NOBODY, password)
            valid = user is not None
        except (VerificationError, InvalidHashError):
            valid = False
        if valid:
            token = secrets.token_urlsafe(32)
            expires = datetime.now(UTC) + timedelta(hours=get_settings().session_hours)
            session.add(UserSession(token_hash=_digest(token), user_id=user.id, expires_at=expires))
            record(session, request, "sign_in", user)
            return token, user
        session.add(
            AuditEvent(action="sign_in_failed", entity_id=_digest(email), request_id=request.state.request_id)
        )
    raise ApiError(401, "wrong_credentials", "The email or password is not right")


def sign_out(session: Session, token: str | None) -> None:
    if token and (row := session.get(UserSession, _digest(token))):
        session.delete(row)


def current_user(session: Db, localops_session: Annotated[str | None, Cookie()] = None) -> User:
    if localops_session:
        found = session.scalars(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == _digest(localops_session),
                UserSession.expires_at > datetime.now(UTC),
                User.active,
            )
        ).one_or_none()
        if found:
            return found
    raise ApiError(401, "not_signed_in", "Please sign in")


@dataclass(frozen=True)
class Scope:
    """The signed-in user and the clients they may work with."""

    user: User
    client_ids: tuple[str, ...]

    def sees(self, client_id: str | None) -> bool:
        return client_id in self.client_ids

    def narrow(self, client_id: str | None) -> list[str]:
        """All permitted clients, or the one asked for."""
        if client_id is None:
            return list(self.client_ids)
        if not self.sees(client_id):
            raise not_found("This client")
        return [client_id]


def scope(session: Db, user: Annotated[User, Depends(current_user)]) -> Scope:
    if user.role == Role.ADMIN:
        ids = session.scalars(select(ClientRow.client_id).order_by(ClientRow.client_id))
    else:
        ids = session.scalars(
            select(UserClient.client_id).where(UserClient.user_id == user.id).order_by(UserClient.client_id)
        )
    return Scope(user, tuple(ids))


Access = Annotated[Scope, Depends(scope)]


def editor(access: Access) -> Scope:
    if access.user.role == Role.VIEWER:
        raise ApiError(403, "forbidden", "Viewers can read but not change anything")
    return access


def admin(access: Access) -> Scope:
    if access.user.role != Role.ADMIN:
        raise ApiError(403, "forbidden", "Only an admin can see this")
    return access


Editor = Annotated[Scope, Depends(editor)]
Admin = Annotated[Scope, Depends(admin)]
