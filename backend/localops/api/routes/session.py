import uuid

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from localops.api.access import Access, Admin, Db
from localops.api.accounts import (
    DEVICE_COOKIE,
    DEVICE_LIFE,
    SESSION_COOKIE,
    change_password,
    end_sessions,
    sign_in,
    sign_out,
)
from localops.api.audit import record
from localops.api.errors import not_found
from localops.api.schemas import ClientRef, Me, NewPassword, SessionsEnded, SignIn
from localops.db.models import ClientRow, User
from localops.settings import get_settings

router = APIRouter(tags=["session"])


@router.post("/auth/login", status_code=204)
def login(body: SignIn, request: Request, response: Response) -> None:
    token, device = sign_in(request, body.email, body.password)
    settings = get_settings()
    safe = {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax"}
    response.set_cookie(SESSION_COOKIE, token, max_age=settings.session_hours * 3600, path="/", **safe)
    # Opens nothing. It only tells a returning browser from a stranger who guesses passwords.
    response.set_cookie(DEVICE_COOKIE, device, max_age=int(DEVICE_LIFE.total_seconds()), path="/api/v1/auth", **safe)


@router.post("/auth/logout", status_code=204)
def logout(session: Db, request: Request, response: Response) -> None:
    sign_out(session, request)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/auth/logout-all")
def logout_all(session: Db, access: Access, request: Request, response: Response) -> SessionsEnded:
    """Signs the person out in every browser, this one included."""
    ended = end_sessions(session, access.user.id)
    record(session, request, "signed_out_everywhere", access.user, sessions_ended=ended)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return SessionsEnded(ended=ended)


@router.post("/auth/password", status_code=204)
def new_password(body: NewPassword, access: Access, request: Request) -> None:
    """Signs the person out in every other browser."""
    change_password(request, access.user, body.current, body.new)


@router.post("/users/{user_id}/revoke-sessions")
def revoke_sessions(session: Db, access: Admin, request: Request, user_id: uuid.UUID) -> SessionsEnded:
    user = session.get(User, user_id)
    if user is None:
        raise not_found("This person")
    ended = end_sessions(session, user.id)
    record(session, request, "sessions_revoked", access.user, person=str(user.id), sessions_ended=ended)
    return SessionsEnded(ended=ended)


@router.get("/me")
def me(session: Db, access: Access) -> Me:
    rows = session.scalars(
        select(ClientRow).where(ClientRow.client_id.in_(access.client_ids)).order_by(ClientRow.client_name)
    )
    clients = [ClientRef.model_validate(row) for row in rows]
    return Me(name=access.user.name, email=access.user.email, role=access.user.role, clients=clients)
