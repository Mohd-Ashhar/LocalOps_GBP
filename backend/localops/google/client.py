"""The only code that may call Google.

Reads are tried again when Google is busy. A change is sent once: if the answer is lost, nobody knows whether Google
made the change, so the caller gets UNCLEAR and has to look before it does anything else.

Reference: https://developers.google.com/my-business/reference/rest, read in December 2026.
"""

import logging
import random
import re
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from enum import StrEnum
from time import monotonic, sleep
from typing import Any, Self

import httpx

from localops import logs
from localops.settings import get_settings, load_config

HOSTS = {
    "consent": "https://accounts.google.com/o/oauth2/v2/auth",
    "oauth": "https://oauth2.googleapis.com",
    "accounts": "https://mybusinessaccountmanagement.googleapis.com/v1",
    "information": "https://mybusinessbusinessinformation.googleapis.com/v1",
    "performance": "https://businessprofileperformance.googleapis.com/v1",
    "profile": "https://mybusiness.googleapis.com/v4",  # reviews, replies, posts and photos exist only here
}
SCOPE = "https://www.googleapis.com/auth/business.manage"
LOCATION_FIELDS = (
    "name,title,storefrontAddress,serviceArea,phoneNumbers,websiteUri,categories,regularHours,specialHours,"
    "openInfo,metadata"
)
METRICS = (
    "BUSINESS_IMPRESSIONS_DESKTOP_MAPS",
    "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH",
    "BUSINESS_IMPRESSIONS_MOBILE_MAPS",
    "BUSINESS_IMPRESSIONS_MOBILE_SEARCH",
    "WEBSITE_CLICKS",
    "CALL_CLICKS",
    "BUSINESS_DIRECTION_REQUESTS",
    "BUSINESS_CONVERSATIONS",
    "BUSINESS_BOOKINGS",
)
SAFE_NAME = re.compile(r"[a-zA-Z]+(/[\w.~=+-]+)+")
MOST_PAGES = 1000


class Trouble(StrEnum):
    """What went wrong, sorted by what has to happen next."""

    RECONNECT = "google_reconnect"
    FORBIDDEN = "google_forbidden"
    NOT_ENABLED = "google_not_enabled"
    NOT_APPROVED = "google_not_approved"
    BUSY = "google_busy"
    REFUSED = "google_refused"
    NOT_FOUND = "google_not_found"
    UNCLEAR = "google_unclear"
    BAD_ANSWER = "google_bad_answer"


EXPLAINED = {
    Trouble.RECONNECT: "Google no longer accepts this connection. An admin has to connect it again",
    Trouble.FORBIDDEN: "The connected Google account may not do this for this location",
    Trouble.NOT_ENABLED: "This API is switched off in the Google Cloud project",
    Trouble.NOT_APPROVED: "Google has not approved this Google Cloud project for the Business Profile APIs yet",
    Trouble.BUSY: "Google did not answer in time or is busy. Try again later",
    Trouble.REFUSED: "Google refused the request",
    Trouble.NOT_FOUND: "This no longer exists on Google",
    Trouble.UNCLEAR: "The answer from Google was lost, so it is not known whether the change was made",
    Trouble.BAD_ANSWER: "Google sent an answer that LocalOps does not understand",
}


class GoogleError(Exception):
    """`reason` is Google's own short code, such as INVALID_ARGUMENT. Google's sentences are never kept: they can
    repeat what we sent."""

    def __init__(self, trouble: Trouble, status: int | None = None, reason: str | None = None) -> None:
        super().__init__(EXPLAINED[trouble])
        self.trouble, self.status, self.reason = trouble, status, reason


@dataclass(frozen=True)
class Call:
    """One request to Google, for the logs and the figures. It holds no names, texts or tokens."""

    operation: str
    attempt: int
    ms: int
    status: int | None
    trouble: Trouble | None


class Pace:
    """Spreads requests evenly over time, as Google asks. Shared by all threads of a process."""

    def __init__(self) -> None:
        self._lock, self._next = threading.Lock(), 0.0

    def wait(self, per_second: float) -> None:
        with self._lock:
            now = monotonic()
            turn = max(self._next, now)
            self._next = turn + 1 / per_second
        sleep(max(0.0, turn - now))


_pace = Pace()


def address(service: str, path: str = "") -> str:
    """Google's address, or the same address on the mock server."""
    url = HOSTS[service] + path
    settings = get_settings()
    if settings.google_mode == "live":
        return url
    if settings.google_mode == "mock":
        base = settings.google_mock_browser_url if service == "consent" else settings.google_mock_url
        return f"{base}/{url.removeprefix('https://')}"
    raise RuntimeError("GOOGLE_MODE is off, so nothing may call Google")


def new_http() -> httpx.Client:
    seconds = load_config("google")["timeout_seconds"]
    return httpx.Client(timeout=httpx.Timeout(seconds, connect=10), follow_redirects=False)


def send(
    http: httpx.Client,
    operation: str,
    method: str,
    url: str,
    *,
    changes: bool,
    note: Callable[[Call], None] | None = None,
    **request: Any,
) -> dict[str, Any]:
    """One request, with its retries. `changes` marks a request that must not be repeated blindly."""
    config = load_config("google")
    for attempt in range(1, config["read_attempts"] + 1):
        if get_settings().google_mode == "live":
            _pace.wait(config["requests_per_second"])
        started = monotonic()
        response, error = None, None
        try:
            response = http.request(method, url, **request)
            error = _error(response, changes)
            answer = {} if error else _object(response)
        except GoogleError as bad_answer:
            error = GoogleError(Trouble.UNCLEAR) if changes else bad_answer
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            error = GoogleError(Trouble.BUSY)  # nothing was sent
        except httpx.HTTPError:
            error = GoogleError(Trouble.UNCLEAR if changes else Trouble.BUSY)
        status = response.status_code if response is not None else None
        _report(Call(operation, attempt, logs.since(started), status, error.trouble if error else None), error, note)
        if error is None:
            return answer
        if error.trouble is not Trouble.BUSY or attempt == config["read_attempts"]:
            raise error
        sleep(_pause(response, attempt, config["longest_wait_seconds"]))
    raise AssertionError("unreachable")


def _report(call: Call, error: GoogleError | None, note: Callable[[Call], None] | None) -> None:
    level = logging.WARNING if error else logging.INFO
    fields = {"kind": call.operation, "status": call.status, "ms": call.ms, "attempt": call.attempt}
    logs.event("google_request", level, error=call.trouble, state=error.reason if error else None, **fields)
    if note:
        note(call)


def _pause(response: httpx.Response | None, attempt: int, longest: float) -> float:
    """What Google asks for, or 1, 2, 4... seconds and a random part, so that many clients do not return at once."""
    asked = response.headers.get("retry-after", "") if response is not None else ""
    if asked.isdigit():
        return min(float(asked), longest)
    if asked:
        try:
            return min(max(0.0, (parsedate_to_datetime(asked) - datetime.now(UTC)).total_seconds()), longest)
        except (TypeError, ValueError):
            pass
    return min(2.0 ** (attempt - 1) + random.random(), longest)  # noqa: S311  (not a secret)


def _object(response: httpx.Response) -> dict[str, Any]:
    if not response.content:
        return {}
    try:
        answer = response.json()
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise GoogleError(Trouble.BAD_ANSWER, response.status_code)
    return answer


def _error(response: httpx.Response, changes: bool) -> GoogleError | None:
    status = response.status_code
    if status < 300:
        return None
    reason, details = _reason(response)
    if status == 401 or reason == "invalid_grant":
        trouble = Trouble.RECONNECT
    elif status == 429:
        # A project that Google has not approved has a quota of zero, so waiting would never help.
        limits = [str(detail.get("metadata", {}).get("quota_limit_value")) for detail in details]
        trouble = Trouble.NOT_APPROVED if "0" in limits else Trouble.BUSY
    elif status >= 500:
        trouble = Trouble.UNCLEAR if changes else Trouble.BUSY
    elif status == 403:
        off = any(detail.get("reason") == "SERVICE_DISABLED" for detail in details)
        trouble = Trouble.NOT_ENABLED if off else Trouble.FORBIDDEN
    elif status == 404:
        trouble = Trouble.NOT_FOUND
    else:
        trouble = Trouble.REFUSED
    return GoogleError(trouble, status, reason)


def _reason(response: httpx.Response) -> tuple[str | None, list[dict[str, Any]]]:
    """Google's code for the error. OAuth answers {"error": "code"}, the APIs {"error": {"status": "CODE"}}."""
    try:
        error = response.json()["error"]
    except (ValueError, KeyError, TypeError):
        return None, []
    code = error.get("status") if isinstance(error, dict) else error
    details = error.get("details") if isinstance(error, dict) else None
    details = [one for one in details if isinstance(one, dict)] if isinstance(details, list) else []
    known = isinstance(code, str) and re.fullmatch(r"\w{1,60}", code)
    return (code if known else None), details


class Google:
    """The Business Profile APIs, for one connection.

    `token` returns an access token. When Google does not accept it, `token` is called once more with the refused one.
    """

    def __init__(
        self,
        token: Callable[[str | None], str],
        http: httpx.Client | None = None,
        note: Callable[[Call], None] | None = None,
    ) -> None:
        self._token, self._http, self._note = token, http or new_http(), note

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def _call(
        self,
        operation: str,
        method: str,
        service: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        refused: str | None = None
        while True:
            token = self._token(refused)
            try:
                return send(
                    self._http,
                    operation,
                    method,
                    address(service, path),
                    changes=method != "GET",
                    note=self._note,
                    params=params,
                    json=json,
                    headers={"Authorization": f"Bearer {token}"},
                )
            except GoogleError as error:
                # Google did nothing with a request whose token it refused, so this one is safe to send again.
                if error.trouble is not Trouble.RECONNECT or refused:
                    raise
                refused = token

    def _pages(
        self, operation: str, service: str, path: str, key: str, params: dict[str, Any]
    ) -> Iterator[dict[str, Any]]:
        seen: set[str] = set()
        page: dict[str, Any] = {}
        for _ in range(MOST_PAGES):
            answer = self._call(operation, "GET", service, path, params | page)
            rows = answer.get(key, [])
            if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise GoogleError(Trouble.BAD_ANSWER)
            yield from rows
            token = answer.get("nextPageToken")
            if not token:
                return
            if token in seen:
                break  # it would go round for ever
            seen.add(token)
            page = {"pageToken": token}
        raise GoogleError(Trouble.BAD_ANSWER)

    # --- Reading ---

    def accounts(self) -> Iterator[dict[str, Any]]:
        return self._pages("accounts.list", "accounts", "/accounts", "accounts", {"pageSize": 20})

    def locations(self, account: str) -> Iterator[dict[str, Any]]:
        params = {"readMask": LOCATION_FIELDS, "pageSize": 100}
        return self._pages("locations.list", "information", f"/{safe(account)}/locations", "locations", params)

    def location(self, name: str) -> dict[str, Any]:
        params = {"readMask": LOCATION_FIELDS}
        return self._call("locations.get", "GET", "information", f"/{safe(name)}", params)

    def seen_by_customers(self, name: str) -> dict[str, Any]:
        """The location with Google's own changes, as Search and Maps show it."""
        params = {"readMask": LOCATION_FIELDS}
        path = f"/{safe(name)}:getGoogleUpdated"
        return self._call("locations.getGoogleUpdated", "GET", "information", path, params)

    def photos(self, parent: str) -> Iterator[dict[str, Any]]:
        return self._pages("media.list", "profile", f"/{safe(parent)}/media", "mediaItems", {"pageSize": 2500})

    def reviews(self, parent: str) -> Iterator[dict[str, Any]]:
        """Newest change first, so that a reader can stop at the first review it already knows."""
        params = {"pageSize": 50, "orderBy": "updateTime desc"}
        return self._pages("reviews.list", "profile", f"/{safe(parent)}/reviews", "reviews", params)

    def review(self, name: str) -> dict[str, Any]:
        return self._call("reviews.get", "GET", "profile", f"/{safe(name)}")

    def posts(self, parent: str) -> Iterator[dict[str, Any]]:
        return self._pages(
            "localPosts.list", "profile", f"/{safe(parent)}/localPosts", "localPosts", {"pageSize": 100}
        )

    def post(self, name: str) -> dict[str, Any]:
        return self._call("localPosts.get", "GET", "profile", f"/{safe(name)}")

    def metrics(self, name: str, first: date, last: date) -> dict[str, Any]:
        """One figure for each day and metric. A day with no figure and a metric with no days are left out."""
        params: dict[str, Any] = {"dailyMetrics": list(METRICS)}
        for key, day in (("startDate", first), ("endDate", last)):
            params |= {f"dailyRange.{key}.{part}": getattr(day, part) for part in ("year", "month", "day")}
        path = f"/{safe(name)}:fetchMultiDailyMetricsTimeSeries"
        return self._call("performance.fetch", "GET", "performance", path, params)

    # --- Changing: only the publisher uses these ---

    def reply(self, review: str, text: str) -> dict[str, Any]:
        """Creates the reply, or replaces the one that is there."""
        return self._call("reviews.updateReply", "PUT", "profile", f"/{safe(review)}/reply", json={"comment": text})

    def create_post(self, parent: str, post: dict[str, Any]) -> dict[str, Any]:
        """Google has no protection against creating the same post twice."""
        return self._call("localPosts.create", "POST", "profile", f"/{safe(parent)}/localPosts", json=post)


def safe(name: str) -> str:
    """A resource name such as accounts/1/locations/2. Anything else could change the address we call."""
    if not isinstance(name, str) or not SAFE_NAME.fullmatch(name) or {".", ".."} & set(name.split("/")):
        raise GoogleError(Trouble.BAD_ANSWER)
    return name
