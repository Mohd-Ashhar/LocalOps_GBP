"""One error shape for the whole API: {code, message, details, request_id}."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from localops.api.audit import record_refusal
from localops.approvals.actions import Refused
from localops.workflows.runner import RunRefused

log = logging.getLogger("localops.api")

REFUSED_STATUS = {"forbidden": 403, "conflict": 409, "wrong_status": 409}
HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details
        self.not_their_client: str | None = None


def not_found(what: str = "This") -> ApiError:
    return ApiError(404, "not_found", f"{what} does not exist, or you do not have access to it")


def not_yours(what: str, client_id: str) -> ApiError:
    """Another client's data. The answer is the same as for something that does not exist, so an ID cannot be
    probed. Only the audit trail knows the difference."""
    error = not_found(what)
    error.not_their_client = client_id
    return error


def answer(request: Request, status: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body = {
        "code": code,
        "message": message,
        "details": details or {},
        "request_id": getattr(request.state, "request_id", None),
    }
    headers = {"Retry-After": str(details["retry_after"])} if details and "retry_after" in details else None
    return JSONResponse(body, status_code=status, headers=headers)


def _field_errors(errors: list[Any]) -> dict[str, Any]:
    # The rejected input is left out, because it can hold a password or review text.
    # A field can have any name the sender likes, so its name is written in plain ASCII.
    return {"fields": [{"field": ascii(".".join(map(str, e["loc"])))[1:-1], "message": e["msg"]} for e in errors]}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def api_error(request: Request, error: ApiError):
        if error.status == 403 or error.not_their_client:
            record_refusal(request, error.not_their_client)
        return answer(request, error.status, error.code, error.message, error.details)

    @app.exception_handler(Refused)
    def refused(request: Request, error: Refused):
        if error.code == "forbidden":
            record_refusal(request)
        return answer(request, REFUSED_STATUS.get(error.code, 422), error.code, str(error), error.details)

    @app.exception_handler(RunRefused)
    def run_refused(request: Request, error: RunRefused):
        return answer(request, 409, "run_refused", str(error))

    @app.exception_handler(RequestValidationError)
    def bad_request(request: Request, error: RequestValidationError):
        return answer(request, 422, "invalid_input", "Some fields are not valid", _field_errors(error.errors()))

    @app.exception_handler(ValidationError)
    def bad_payload(request: Request, error: ValidationError):
        return answer(request, 422, "invalid_input", "Some fields are not valid", _field_errors(error.errors()))

    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException):
        code = HTTP_CODES.get(error.status_code, "http_error")
        return answer(request, error.status_code, code, str(error.detail))

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception):
        log.error("Unexpected error on %s", request.url.path, exc_info=error)
        return answer(request, 500, "server_error", "Something went wrong. Please try again")
