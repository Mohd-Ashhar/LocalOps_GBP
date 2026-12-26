"""Connecting a client to Google Business Profile. Only an admin may change anything here."""

import uuid
from datetime import UTC, datetime
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.api.access import Access, Admin, Db
from localops.api.accounts import SESSION_COOKIE, digest, who_is
from localops.api.audit import record
from localops.api.errors import ApiError, not_found
from localops.api.schemas import (
    GoogleAddress,
    GoogleEnded,
    GoogleLocationOut,
    GoogleOut,
    LocationFigures,
    MappingIn,
    PerformanceOut,
    PublishingIn,
)
from localops.db.models import ClientRow, GoogleConnection, GoogleLocation, LocationRow, User
from localops.db.session import session_scope
from localops.domain.enums import DataSource, Mapping, Role
from localops.google import expiry, figures, oauth
from localops.google.client import GoogleError
from localops.settings import get_settings
from localops.workflows.runner import stop_runs

router = APIRouter(tags=["google"])


def _connection(session: Session, client_id: str) -> GoogleOut:
    row = session.get(GoogleConnection, client_id)
    here = {
        "mode": get_settings().google_mode,
        "ready": oauth.is_configured(),
        "data_source": session.get_one(ClientRow, client_id).data_source,
    }
    if row is None:
        return GoogleOut(**here)

    def name(user_id) -> str | None:
        return session.get_one(User, user_id).name if user_id else None

    places = session.scalars(
        select(GoogleLocation).where(GoogleLocation.client_id == client_id).order_by(GoogleLocation.title)
    )
    return GoogleOut(
        **here,
        locations=[GoogleLocationOut.model_validate(place) for place in places],
        connected_to=row.mode,
        state=row.state,
        problem=row.problem,
        connected_by=name(row.connected_by),
        connected_at=row.connected_at,
        publishing=row.publishing_agreed_at is not None,
        publishing_agreed_by=name(row.publishing_agreed_by),
        publishing_agreed_at=row.publishing_agreed_at,
        publishing_note=row.publishing_note,
    )


@router.get("/clients/{client_id}/google")
def read_connection(session: Db, access: Access, client_id: str) -> GoogleOut:
    access.require(client_id, "This client")
    return _connection(session, client_id)


@router.get("/performance")
def read_performance(session: Db, access: Access, client_id: str) -> PerformanceOut:
    """How the client's profiles did on Google in the last four weeks that Google has reported."""
    access.require(client_id, "This client")
    found = figures.performance(session, client_id)
    places = select(LocationRow.location_id, LocationRow.name).where(LocationRow.client_id == client_id)
    names = {key: name for key, name in session.execute(places)}
    return PerformanceOut(
        days=figures.DAYS,
        until=found.until,
        locations=[
            LocationFigures(location_id=key, name=names[key], figures=row) for key, row in found.locations.items()
        ],
    )


@router.post("/clients/{client_id}/google")
def connect(session: Db, access: Admin, request: Request, client_id: str) -> GoogleAddress:
    """Where the admin gives permission. The answer comes back to `finish`, in the same browser session."""
    access.require(client_id, "This client")
    if not oauth.is_configured():
        raise ApiError(409, "google_not_configured", "Google is not set up on this server yet")
    row = session.get(GoogleConnection, client_id)
    if row and row.mode != get_settings().google_mode:
        raise ApiError(409, "google_other_mode", "Disconnect the old connection first: it belongs to another mode")
    record(session, request, "google_connect_started", access.user, client_id)
    return GoogleAddress(address=oauth.start(session, client_id, digest(request.cookies[SESSION_COOKIE])))


@router.get("/google/callback", include_in_schema=False)
def finish(request: Request, state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    """The browser arrives here from Google, so every outcome is a page and not a JSON answer."""
    user = who_is(request)
    if user is None:
        return RedirectResponse("/login", 303)
    client_id, outcome = None, "connected"
    try:
        with session_scope() as session:
            waiting = oauth.take_sign_in(session, state, digest(request.cookies[SESSION_COOKIE]))
        client_id = waiting.client_id
        if user.role != Role.ADMIN:
            raise oauth.SignInFailed("not_allowed")
        if error or not code:
            raise oauth.SignInFailed("denied")
        answer = oauth.trade_code(waiting, code)
        with session_scope() as session:
            oauth.save_connection(session, waiting, answer, user.id)
            record(session, request, "google_connected", user, client_id, mode=waiting.mode)
    except oauth.SignInFailed as failed:
        outcome = failed.code
    except GoogleError:
        outcome = "failed"
    if outcome != "connected":
        with session_scope() as session:
            record(session, request, "google_connect_failed", user, client_id, reason=outcome)
    where = {"client": client_id} if client_id else {}
    return RedirectResponse(f"/clients?{urlencode(where | {'google': outcome})}", 303)


@router.delete("/clients/{client_id}/google")
def disconnect(session: Db, access: Admin, request: Request, client_id: str) -> GoogleEnded:
    access.require(client_id, "This client")
    stop_runs(session, client_id)  # none can start or save anything until this request has ended
    confirmed = oauth.disconnect(client_id)
    record(session, request, "google_disconnected", access.user, client_id, confirmed_by_google=confirmed)
    return GoogleEnded(confirmed_by_google=confirmed)


@router.put("/clients/{client_id}/google/publishing")
def allow_publishing(session: Db, access: Admin, request: Request, client_id: str, body: PublishingIn) -> GoogleOut:
    """Google asks for the client's own agreement before replies go out in its name."""
    access.require(client_id, "This client")
    row = session.get(GoogleConnection, client_id, with_for_update=True)
    if row is None or row.mode != get_settings().google_mode:
        raise ApiError(409, "google_not_connected", "Connect this client to Google first")
    if body.agreed and not body.note.strip():
        raise ApiError(422, "note_needed", "Write down who agreed for the client, and when")
    row.publishing_agreed_at = datetime.now(UTC) if body.agreed else None
    row.publishing_agreed_by = access.user.id if body.agreed else None
    row.publishing_note = body.note.strip() if body.agreed else None
    record(session, request, "publishing_allowed" if body.agreed else "publishing_stopped", access.user, client_id)
    session.flush()
    return _connection(session, client_id)


@router.put("/clients/{client_id}/google/locations/{google_id}")
def decide_mapping(
    session: Db, access: Admin, request: Request, client_id: str, google_id: uuid.UUID, body: MappingIn
) -> GoogleOut:
    """Says which official location a Google profile belongs to. Its content is read by the next sync."""
    access.require(client_id, "This client")
    row = session.get(GoogleLocation, google_id, with_for_update=True)
    if row is None or row.client_id != client_id:
        raise not_found("This Google location")
    if row.mapping == Mapping.CONFIRMED and (row.mapping, row.location_id) != (body.mapping, body.location_id):
        # What was read about it, and decided from it, was about the wrong location.
        stop_runs(session, client_id)
        expiry.forget_places(session, [row])
    if body.mapping == Mapping.CONFIRMED:
        _refuse_wrong_mapping(session, row, body.location_id)
        # From now on this client's listings and reviews come from Google and no longer from the import.
        session.get_one(ClientRow, client_id).data_source = DataSource.GOOGLE
        row.location_id = body.location_id
    row.mapping = body.mapping
    row.decided_by, row.decided_at = access.user.id, datetime.now(UTC)
    chosen = {"google_location": row.name, "mapping": body.mapping, "location": row.location_id}
    record(session, request, "google_location_decided", access.user, client_id, **chosen)
    session.flush()
    return _connection(session, client_id)


def _refuse_wrong_mapping(session: Session, row: GoogleLocation, location_id: str | None) -> None:
    official = session.get(LocationRow, location_id) if location_id else None
    if official is None or official.client_id != row.client_id:
        raise ApiError(422, "unknown_location", "Choose one of this client's locations")
    taken = select(GoogleLocation.client_id).where(
        GoogleLocation.name == row.name,
        GoogleLocation.mapping == Mapping.CONFIRMED,
        GoogleLocation.client_id != row.client_id,
    )
    if session.scalar(taken):
        raise ApiError(409, "google_location_taken", "This Google profile already belongs to another client")
