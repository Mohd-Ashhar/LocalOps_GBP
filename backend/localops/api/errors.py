"""One error shape for the whole API: {code, message, details, request_id}."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from localops.approvals.actions import Refused
from localops.workflows.runner import RunRefused

log = logging.getLogger("localops.api")

REFUSED_STATUS = {"forbidden": 403, "conflict": 409, "wrong_status": 409}
HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details


def not_found(what: str = "This") -> ApiError:
    """Also used for another client's data, so an ID cannot be probed."""
    return ApiError(404, "not_found", f"{what} does not exist, or you do not have access to it")


def _answer(request: Request, status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body = {
        "code": code,
        "message": message,
        "details": details or {},
        "request_id": getattr(request.state, "request_id", None),
    }
    return JSONResponse(body, status_code=status)


def _field_errors(errors: list[Any]) -> dict[str, Any]:
    # The rejected input is left out, because it can hold a password or review text.
    return {"fields": [{"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in errors]}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def api_error(request: Request, error: ApiError):
        return _answer(request, error.status, error.code, error.message, error.details)

    @app.exception_handler(Refused)
    def refused(request: Request, error: Refused):
        return _answer(request, REFUSED_STATUS.get(error.code, 422), error.code, str(error), error.details)

    @app.exception_handler(RunRefused)
    def run_refused(request: Request, error: RunRefused):
        return _answer(request, 409, "run_refused", str(error))

    @app.exception_handler(RequestValidationError)
    def bad_request(request: Request, error: RequestValidationError):
        return _answer(request, 422, "invalid_input", "Some fields are not valid", _field_errors(error.errors()))

    @app.exception_handler(ValidationError)
    def bad_payload(request: Request, error: ValidationError):
        return _answer(request, 422, "invalid_input", "Some fields are not valid", _field_errors(error.errors()))

    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException):
        code = HTTP_CODES.get(error.status_code, "http_error")
        return _answer(request, error.status_code, code, str(error.detail))

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception):
        log.error("Unexpected error on %s", request.url.path, exc_info=error)
        return _answer(request, 500, "server_error", "Something went wrong. Please try again")
