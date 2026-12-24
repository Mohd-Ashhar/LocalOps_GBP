"""Who is asking, and which clients they may see. Every route goes through here."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.api.accounts import who_is
from localops.api.errors import ApiError, not_yours
from localops.db.models import ClientRow, User, UserClient
from localops.db.session import session_scope
from localops.domain.enums import Role


def db() -> Iterator[Session]:
    with session_scope() as session:
        yield session


# "function" scope commits before the response goes out, so the next request sees the change.
Db = Annotated[Session, Depends(db, scope="function")]


def current_user(request: Request) -> User:
    user = who_is(request)
    if user is None:
        raise ApiError(401, "not_signed_in", "Please sign in")
    request.state.user_id = user.id
    return user


@dataclass(frozen=True)
class Scope:
    """The signed-in user and the clients they may work with."""

    user: User
    client_ids: tuple[str, ...]

    def sees(self, client_id: str | None) -> bool:
        return client_id in self.client_ids

    def require(self, client_id: str, what: str) -> None:
        """Refuses another client's data. The attempt goes into the audit trail."""
        if not self.sees(client_id):
            raise not_yours(what, client_id)

    def narrow(self, client_id: str | None) -> list[str]:
        """All permitted clients, or the one asked for."""
        if client_id is None:
            return list(self.client_ids)
        self.require(client_id, "This client")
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
