"""How LocalOps talks to Google: what it sends, when it tries again, and what it makes of a refusal."""

import json
import logging
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from localops.google.client import METRICS, Google, GoogleError, Trouble, safe
from tests.google_world import RIVERSIDE, hilltop, mock_google, web

DEFINITIONS = json.loads((Path(__file__).parent / "google_definitions.json").read_text())
PARENT = f"accounts/1/{RIVERSIDE}"


@pytest.fixture
def world(google_is_mocked):
    google, place = mock_google()
    refresh = "mock-refresh"
    google.refresh_tokens.add(refresh)
    asked = []

    def token(refused: str | None) -> str:
        asked.append(refused)
        if refused or not google.access_tokens:
            return google._access(refresh)["access_token"]
        return next(iter(google.access_tokens))

    calls = []
    api = Google(token, web(google), calls.append)
    api.asked, api.calls = asked, calls
    return google, place, api


def trouble(action) -> Trouble:
    with pytest.raises(GoogleError) as caught:
        action()
    return caught.value.trouble


# --- The published definitions --------------------------------------------------------------------


def _check(value, kind: dict, schemas: dict, where: str) -> None:
    """The answer uses only fields, types and words that Google's definition has."""
    if "$ref" in kind:
        fields = schemas[kind["$ref"]]
        assert isinstance(value, dict), where
        assert value.keys() <= fields.keys(), f"{where}: {value.keys() - fields.keys()}"
        for key, one in value.items():
            _check(one, fields[key], schemas, f"{where}.{key}")
    elif kind["type"] == "array":
        for one in value:
            _check(one, kind["items"], schemas, where)
    else:
        python = {"string": str, "integer": int, "boolean": bool, "number": float}[kind["type"]]
        assert isinstance(value, python), where
        assert value in kind.get("enum", [value]), f"{where}: {value}"


def _definition(host: str, path: str) -> dict:
    parts = path.strip("/").split("/")
    for method in DEFINITIONS[host]["methods"].values():
        pattern = method["path"].split("/")
        if len(pattern) == len(parts) and all(
            p == q or (p.startswith("{") and p.partition("}")[2] == q[q.find(":") :] * (":" in q))
            for p, q in zip(pattern, parts, strict=True)
        ):
            return method
    raise AssertionError(f"Google's definition has no {path}")


def test_requests_and_mock_answers_follow_googles_published_definitions(world):
    google, place, api = world
    place.google_updates = {"title": "Changed by Google"}
    place.metrics = {"CALL_CLICKS": {"2026-12-01": 3, "2026-12-02": 0}}
    list(api.accounts())
    list(api.locations("accounts/1"))
    api.location(RIVERSIDE)
    api.seen_by_customers(RIVERSIDE)
    api.metrics(RIVERSIDE, date(2026, 12, 1), date(2026, 12, 7))
    requests = list(google.requests)
    assert len(requests) == 5
    for request in requests:
        host, _, path = request.url.path.lstrip("/").partition("/")
        method = _definition(host, path)
        assert request.method == method["method"]
        given = parse_qs(request.url.query.decode())
        assert given.keys() <= method["parameters"].keys()
        for key, values in given.items():
            rule = method["parameters"][key]
            assert len(values) == 1 or rule.get("repeated")
            assert all(value in rule.get("enum", [value]) for value in values)
        if mask := given.get("readMask"):
            assert set(mask[0].split(",")) <= DEFINITIONS[host]["schemas"]["Location"].keys()
        answer = google.handle(request).json()
        _check(answer, {"$ref": method["response"]}, DEFINITIONS[host]["schemas"], path)


def test_all_metrics_exist():
    fetch = DEFINITIONS["businessprofileperformance.googleapis.com"]["methods"]
    known = fetch["locations.fetchMultiDailyMetricsTimeSeries"]["parameters"]["dailyMetrics"]["enum"]
    assert set(METRICS) <= set(known)


# --- Pages ----------------------------------------------------------------------------------------


def test_every_page_is_read(world):
    google, place, api = world
    for number in range(7):
        google.add_review(place, f"r{number}", 5, at=google.clock() - timedelta(days=number))
    google.page_size = 3
    names = [review["reviewId"] for review in api.reviews(PARENT)]
    assert names == [f"r{number}" for number in range(7)]
    assert google.calls("GET", "/reviews") == 3


def test_a_reader_can_stop_early(world):
    google, place, api = world
    for number in range(7):
        google.add_review(place, f"r{number}", 5)
    google.page_size = 2
    next(api.reviews(PARENT))
    assert google.calls("GET", "/reviews") == 1


def test_an_empty_list_is_not_an_error(world):
    _, _, api = world
    assert list(api.reviews(PARENT)) == []  # Google leaves empty fields out altogether


def test_pages_that_go_round_in_circles_are_an_error(google_is_mocked):
    answer = httpx.MockTransport(lambda _: httpx.Response(200, json={"accounts": [], "nextPageToken": "same"}))
    api = Google(lambda _: "t", httpx.Client(transport=answer))
    assert trouble(lambda: list(api.accounts())) is Trouble.BAD_ANSWER


@pytest.mark.parametrize("body", [b"<html>", b"[]", b'{"accounts": {}}', b'{"accounts": ["x"]}'])
def test_an_answer_that_makes_no_sense_is_an_error(google_is_mocked, body):
    api = Google(
        lambda _: "t", httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=body)))
    )
    assert trouble(lambda: list(api.accounts())) is Trouble.BAD_ANSWER


# --- Trying again ---------------------------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 500, 503, None])
def test_a_busy_google_is_asked_again(world, google_is_mocked, status):
    google, _, api = world
    google.fail("/accounts", status, times=2)
    assert len(list(api.accounts())) == 1
    assert [call.attempt for call in api.calls] == [1, 2, 3]
    first, second = google_is_mocked
    assert 1 <= first < 2 <= second < 3  # each wait is longer than the last


def test_it_gives_up_after_four_attempts(world):
    google, _, api = world
    google.fail("/accounts", 503, times=99)
    assert trouble(lambda: list(api.accounts())) is Trouble.BUSY
    assert len(google.requests) == 4


@pytest.mark.parametrize("asked", ["7", "in 7 seconds"])
def test_it_waits_as_long_as_google_asks(world, google_is_mocked, asked):
    google, _, api = world
    if asked != "7":
        asked = format_datetime(datetime.now(UTC) + timedelta(seconds=8), usegmt=True)
    google.fail("/accounts", 429, headers={"Retry-After": asked})
    list(api.accounts())
    assert 6 <= google_is_mocked[0] <= 8


@pytest.mark.parametrize(
    ("status", "code", "expected"),
    [
        (400, "INVALID_ARGUMENT", Trouble.REFUSED),
        (403, "PERMISSION_DENIED", Trouble.FORBIDDEN),
        (404, "NOT_FOUND", Trouble.NOT_FOUND),
        (409, "ABORTED", Trouble.REFUSED),
    ],
)
def test_a_refusal_is_not_repeated(world, status, code, expected):
    google, _, api = world
    google.fail("/accounts", status, times=9, code=code)
    assert trouble(lambda: list(api.accounts())) is expected
    assert len(google.requests) == 1


def test_a_project_without_approval_is_not_mistaken_for_a_busy_one(world):
    google, _, api = world
    detail = {"reason": "RATE_LIMIT_EXCEEDED", "metadata": {"quota_limit_value": "0"}}
    google.fail("/accounts", 429, times=9, code="RESOURCE_EXHAUSTED", details=[detail])
    assert trouble(lambda: list(api.accounts())) is Trouble.NOT_APPROVED
    assert len(google.requests) == 1


def test_an_api_that_is_switched_off_has_its_own_message(world):
    google, _, api = world
    google.fail("/accounts", 403, code="PERMISSION_DENIED", details=[{"reason": "SERVICE_DISABLED"}])
    assert trouble(lambda: list(api.accounts())) is Trouble.NOT_ENABLED


def test_a_refused_token_is_renewed_once(world):
    google, _, api = world
    list(api.accounts())
    google.access_tokens = {token: (google.clock(), refresh) for token, (_, refresh) in google.access_tokens.items()}
    assert len(list(api.accounts())) == 1
    google.fail("/accounts", 401, times=9, code="UNAUTHENTICATED")
    assert trouble(lambda: list(api.accounts())) is Trouble.RECONNECT
    assert api.asked[-2] is None and api.asked[-1].startswith("mock-access")


# --- Changes are never repeated blindly -----------------------------------------------------------


@pytest.mark.parametrize("status", [500, 503, None])
@pytest.mark.parametrize("after", [False, True])
def test_a_change_with_a_lost_answer_is_sent_once(world, status, after):
    google, place, api = world
    google.fail("/localPosts", status, times=9, method="POST", after=after)
    post = {"topicType": "STANDARD", "summary": "Hello"}
    assert trouble(lambda: api.create_post(PARENT, post)) is Trouble.UNCLEAR
    assert google.calls("POST", "/localPosts") == 1
    assert len(place.posts) == int(after)


def test_a_change_that_google_turned_away_for_being_busy_is_sent_again(world):
    google, place, api = world
    google.fail("/localPosts", 429, times=2, method="POST")
    api.create_post(PARENT, {"topicType": "STANDARD", "summary": "Hello"})
    assert len(place.posts) == 1


def test_a_change_that_never_left_is_sent_again(google_is_mocked):
    attempts = []

    def handle(request):
        attempts.append(request)
        if len(attempts) < 3:
            raise httpx.ConnectError("no network")
        return httpx.Response(200, json={"name": "x"})

    api = Google(lambda _: "t", httpx.Client(transport=httpx.MockTransport(handle)))
    assert api.create_post(PARENT, {}) == {"name": "x"}


def test_a_change_with_an_unreadable_answer_is_unclear(google_is_mocked):
    api = Google(lambda _: "t", httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text="?"))))
    assert trouble(lambda: api.reply(f"{PARENT}/reviews/r1", "Thank you")) is Trouble.UNCLEAR


# --- Safety ---------------------------------------------------------------------------------------


def test_nothing_is_sent_while_google_is_off(world, monkeypatch):
    from localops.settings import get_settings

    google, _, api = world
    monkeypatch.setattr(get_settings(), "google_mode", "off")
    with pytest.raises(RuntimeError, match="off"):
        list(api.accounts())
    assert google.requests == []


@pytest.mark.parametrize(
    "name", ["../x", "accounts/../x", "accounts/1?x=1", "accounts/1#", "https://evil.example", "", None, "a/."]
)
def test_a_strange_resource_name_never_becomes_an_address(name):
    assert trouble(lambda: safe(name)) is Trouble.BAD_ANSWER


def test_logs_and_errors_hold_no_token_and_no_text(world, caplog):
    google, place, api = world
    google.add_review(place, "r1", 5, "A very private review")
    google.fail("/reply", 400, code="INVALID_ARGUMENT")
    with caplog.at_level(logging.INFO):
        list(api.reviews(PARENT))
        with pytest.raises(GoogleError) as caught:
            api.reply(f"{PARENT}/reviews/r1", "A very private reply")
    said = " ".join(f"{r.getMessage()} {r.__dict__.get('fields')}" for r in caplog.records) + repr(caught.value)
    assert "google_request" in said
    assert "private" not in said and "mock-access" not in said and "On purpose" not in said


def test_hilltop_is_another_place(world):
    google, _, api = world
    google.add_place("locations/102", **hilltop())
    assert [place["name"] for place in api.locations("accounts/1")] == ["locations/101", "locations/102"]
