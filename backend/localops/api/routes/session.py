from typing import Annotated

from fastapi import APIRouter, Cookie, Request, Response
from sqlalchemy import select

from localops.api.access import COOKIE, Access, Db, sign_in, sign_out
from localops.api.schemas import ClientRef, Me, SignIn
from localops.db.models import ClientRow
from localops.settings import get_settings

router = APIRouter(tags=["session"])


@router.post("/auth/login", status_code=204)
def login(body: SignIn, request: Request, response: Response) -> None:
    token, _ = sign_in(request, body.email, body.password)
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/auth/logout", status_code=204)
def logout(session: Db, response: Response, localops_session: Annotated[str | None, Cookie()] = None) -> None:
    sign_out(session, localops_session)
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(session: Db, access: Access) -> Me:
    rows = session.scalars(
        select(ClientRow).where(ClientRow.client_id.in_(access.client_ids)).order_by(ClientRow.client_name)
    )
    clients = [ClientRef.model_validate(row) for row in rows]
    return Me(name=access.user.name, email=access.user.email, role=access.user.role, clients=clients)
