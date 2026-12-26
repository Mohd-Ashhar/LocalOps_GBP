"""What the system is doing: one JSON line for each event, on the standard error output.

An event may only carry the fields listed here: IDs, counts, states and times. Nobody can add a name, a review or a
draft to the logs by accident. The words themselves stay in the database, where access is controlled.
"""

import json
import logging
import sys
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import event as database_event
from sqlalchemy.orm import Session

FIELDS = {
    # what it belongs to
    *("request_id", "user_id", "token_id", "client_id", "run_id", "step_id", "work_item", "version"),
    # what happened
    *(
        "method",
        "route",
        "tool",
        "status",
        "action",
        "from_status",
        "to_status",
        "kind",
        "parts",
        "state",
        "problems",
    ),
    *("task", "model", "prompt", "error", "where"),
    # how much and how long
    *("ms", "attempt", "retries", "input_tokens", "output_tokens", "cost_usd", "rows_read", "rows_changed"),
}
LONGEST = 200
_log = logging.getLogger("localops")
_about: ContextVar[dict[str, Any] | None] = ContextVar("about", default=None)


def event(name: str, level: int = logging.INFO, **fields: Any) -> None:
    """Reports that something happened. Empty fields are left out, and unlisted ones are only named."""
    known = {key: value for key, value in ((_about.get() or {}) | fields).items() if value is not None}
    if unlisted := known.keys() - FIELDS:
        known = {key: value for key, value in known.items() if key in FIELDS} | {"left_out": sorted(unlisted)}
    _log.log(level, name, extra={"fields": known})


def unexpected(name: str, error: BaseException, **fields: Any) -> None:
    """Reports an error by its type and place. Its message could repeat a review or a name."""
    event(name, logging.ERROR, error=type(error).__name__, where=_where(error), **fields)


def once_saved(session: Session, name: str, level: int = logging.INFO, **fields: Any) -> None:
    """Reports an event when the transaction is committed, and never if it is rolled back."""
    known = (_about.get() or {}) | fields
    database_event.listen(session, "after_commit", lambda _: event(name, level, **known), once=True)


def since(started: float) -> int:
    """Milliseconds since this reading of `time.monotonic()`."""
    return round(1000 * (time.monotonic() - started))


@contextmanager
def about(**fields: Any) -> Iterator[None]:
    """Adds these fields to every event inside the block."""
    token = _about.set((_about.get() or {}) | fields)
    try:
        yield
    finally:
        _about.reset(token)


def _where(error: BaseException) -> str:
    """The last few calls, as file:line."""
    calls = traceback.extract_tb(error.__traceback__)[-4:]
    return " > ".join(f"{call.filename.rsplit('/', 1)[-1]}:{call.lineno}" for call in calls)


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
        }
        if (fields := getattr(record, "fields", None)) is not None:
            line |= {"event": record.getMessage()} | {key: _plain(value) for key, value in fields.items()}
        else:
            line |= {"event": "library", "logger": record.name}
            error = record.exc_info[1] if record.exc_info else None
            line |= {"error": type(error).__name__, "where": _where(error)} if error else {"message": _said(record)}
        return json.dumps(line, ensure_ascii=False)


def _said(record: logging.LogRecord) -> str:
    return record.getMessage()[:LONGEST]


def _plain(value: Any) -> Any:
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, list | tuple | set):
        return [_plain(one) for one in value]
    if isinstance(value, dict):
        return {str(key): _plain(one) for key, one in value.items()}
    return str(value)[:LONGEST]


def configure(level: int = logging.INFO) -> None:
    """For the start of a program. The web server's own lines get the same form."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLines())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
    # An address can hold what someone searched for, and our own "request" event says the rest.
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("httpx", "httpx2", "alembic", "mcp"):  # a line for every request would drown the others
        logging.getLogger(name).setLevel(logging.WARNING)
