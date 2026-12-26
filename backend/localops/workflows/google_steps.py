"""The steps of a sync with Google. They use no AI, and they change nothing on Google."""

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.db.models import GoogleLocation
from localops.db.session import session_scope
from localops.domain.enums import Mapping
from localops.google import figures, sync
from localops.google.client import EXPLAINED, Google, GoogleError, Trouble
from localops.google.oauth import google_for
from localops.workflows.context import RunContext
from localops.workflows.steps import NewStep, RetryLater, Save, add_steps

# Every other request would fail in the same way, so the run stops and says what a person has to do.
STOPS_THE_RUN = {Trouble.RECONNECT, Trouble.NOT_ENABLED, Trouble.NOT_APPROVED}


def _google(ctx: RunContext) -> Google:
    return google_for(ctx.client.client_id, ctx.run_id)


def _confirmed(client_id: str) -> Any:
    return select(GoogleLocation).where(
        GoogleLocation.client_id == client_id,
        GoogleLocation.mapping == Mapping.CONFIRMED,
        GoogleLocation.gone_at.is_(None),
    )


def locations_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    with _google(ctx) as api:
        found = sync.find_locations(api)

    def save(session: Session) -> dict[str, Any]:
        client_id = ctx.client.client_id
        counts = sync.save_locations(session, client_id, found, list(ctx.locations.values()))
        rows = session.scalars(_confirmed(client_id).order_by(GoogleLocation.name)).all()
        # A review belongs to a listing, so the listings come first.
        kinds = {"google_listing": 2, "google_reviews": 3, "google_figures": 3}
        for kind, stage in kinds.items():
            add_steps(session, ctx, [NewStep(f"{kind}:{row.name}", kind, stage, {"id": str(row.id)}) for row in rows])
        return counts | {"confirmed": len(rows)}

    return save


def _for_one_location(
    ctx: RunContext,
    subject: dict[str, Any],
    last_try: bool,
    read: Callable[[Google, GoogleLocation], Any],
    keep: Callable[[Session, GoogleLocation, Any], dict[str, Any]],
) -> Save:
    """Reads something about one location. If that fails, the location says why, and the others go on."""
    with session_scope() as session:
        row = session.get_one(GoogleLocation, uuid.UUID(subject["id"]))
    try:
        with _google(ctx) as api:
            found, failure = read(api, row), None
    except GoogleError as error:
        if error.trouble in STOPS_THE_RUN:
            raise
        if error.trouble is Trouble.BUSY and not last_try:
            raise RetryLater(error.trouble) from error
        found, failure = None, error.trouble

    def save(session: Session) -> dict[str, Any]:
        row = session.get_one(GoogleLocation, uuid.UUID(subject["id"]), with_for_update=True)
        if failure:
            row.problem = EXPLAINED[failure]
            return {"failure": failure}
        if row.mapping != Mapping.CONFIRMED:
            return {"skipped": "no longer confirmed"}  # an admin changed it while Google was answering
        return keep(session, row, found)

    return save


def listing_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    def keep(session: Session, row: GoogleLocation, found: tuple[dict[str, Any], dict[str, Any]]) -> dict[str, Any]:
        sync.save_listing(session, row, *found)
        return {"changed_by_google": found[1]["changed_by_google"]}

    return _for_one_location(
        ctx, subject, last_try, lambda api, row: sync.read_listing(api, row.account, row.name), keep
    )


def reviews_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    def keep(session: Session, row: GoogleLocation, found: tuple[list[dict[str, Any]], bool]) -> dict[str, Any]:
        if row.synced_at is None:
            return {"skipped": "its listing could not be read"}
        return sync.save_reviews(session, row, *found)

    return _for_one_location(ctx, subject, last_try, sync.read_reviews, keep)


def figures_step(ctx: RunContext, subject: dict[str, Any], last_try: bool) -> Save:
    return _for_one_location(ctx, subject, last_try, figures.read_figures, figures.save_figures)


HANDLERS: dict[str, Callable[[RunContext, dict[str, Any], bool], Save]] = {
    "google_locations": locations_step,
    "google_listing": listing_step,
    "google_reviews": reviews_step,
    "google_figures": figures_step,
}
