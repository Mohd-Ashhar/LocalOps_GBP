"""The web API. Start it with `uv run uvicorn localops.api.app:app`."""

import uuid
from urllib.parse import unquote_plus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from localops.api import errors
from localops.api.access import Db
from localops.api.routes import ROUTERS
from localops.domain.plain_text import has_control_characters
from localops.settings import get_settings

_docs = get_settings().api_docs  # off unless someone asks, so a public server does not describe itself
app = FastAPI(
    title="Passionfruit LocalOps",
    version="1.0.0",
    openapi_url="/api/v1/openapi.json" if _docs else None,
    docs_url="/api/v1/docs",
    redoc_url=None,
)
errors.install(app)
for router in ROUTERS:
    app.include_router(router, prefix="/api/v1")


MAX_BODY_BYTES = 1_000_000  # the longest reply, post or fix is a few thousand characters


def _refuse_early(request: Request) -> JSONResponse | None:
    """What no route should have to think about."""
    headers = request.headers
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        # Stops another website from acting with a signed-in person's cookie.
        if "origin" in headers and headers["origin"] not in get_settings().allowed_origins:
            return errors.answer(request, 403, "wrong_origin", "This request came from another website")
        if "transfer-encoding" in headers:
            return errors.answer(request, 411, "length_required", "Say how long the request is")
        if int(headers.get("content-length", 0)) > MAX_BODY_BYTES:
            return errors.answer(request, 413, "too_large", "This is too much text for one request")
    if has_control_characters(request.scope["path"] + unquote_plus(request.url.query)):
        return errors.answer(request, 422, "invalid_input", "The address contains a hidden control character")
    return None


@app.middleware("http")
async def protect(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    response = _refuse_early(request) or await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/v1/health", tags=["operations"])
def health(session: Db) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
