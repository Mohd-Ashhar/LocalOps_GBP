"""Every important event is reported, can be followed by its ID, and never repeats what people wrote."""

import io
import json
import logging

import pytest
from sqlalchemy import select

from localops import logs
from localops.api.access import current_user
from localops.api.app import app
from localops.db.models import ReviewRow, WorkItemVersion
from localops.domain.enums import RunStatus
from tests.people import PASSWORD, act, add_people, attempt, browser, item_id, sign_in
from tests.test_runs import go
from tests.world import SensibleModel, load_world


class Lines(io.StringIO):
    def events(self, name: str | None = None) -> list[dict]:
        found = [json.loads(line) for line in self.getvalue().splitlines()]
        return [event for event in found if name in (None, event["event"])]


@pytest.fixture
def lines(monkeypatch):
    """Collects what a running program prints, set up as the web server and the worker do it."""
    root, written = logging.getLogger(), Lines()
    before = root.handlers[:], root.level
    root.handlers = []
    monkeypatch.setattr("sys.stderr", written)
    logs.configure()
    yield written
    root.handlers, root.level = before


# --- The form of a line ---------------------------------------------------------------------------


def test_only_listed_fields_are_written(lines):
    logs.event("test", run_id="r1", text="A customer's words", author="Asha", ms=None)
    (event,) = lines.events()
    assert (event["run_id"], event["left_out"], "ms" in event) == ("r1", ["author", "text"], False)
    assert "Asha" not in lines.getvalue()


def test_an_error_is_named_without_its_message(lines):
    for report in (
        lambda error: logs.unexpected("broken", error),
        lambda error: logging.getLogger("uvicorn.error").error("Exception in %s", "app", exc_info=error),
    ):
        try:
            raise ValueError("DETAIL: Asha said her crown broke")
        except ValueError as error:
            report(error)
    for event in lines.events():
        assert event["error"] == "ValueError" and event["where"].startswith("test_logs.py:")
    assert len(lines.events()) == 2 and "Asha" not in lines.getvalue()


def test_a_line_cannot_be_forged(lines):
    logging.getLogger("library").warning('one\n{"event": "decision", "action": "approve"}')
    assert [event["event"] for event in lines.events()] == ["library"]


# --- Runs -----------------------------------------------------------------------------------------


@pytest.mark.db
def test_a_run_can_be_followed_by_its_id(db, lines):
    load_world(db)
    status, run_id, model = go(db, SensibleModel({"classify": ["bad_output", "rate_limited"]}))
    assert status == RunStatus.SUCCEEDED
    (copied,) = lines.events("ingested")
    assert (copied["rows_read"]["reviews"], copied["rows_changed"]["reviews"]) == (6, 6)
    ours = [event for event in lines.events() if event.get("run_id") == str(run_id)]
    names = [event["event"] for event in ours]
    assert names[:2] == ["run_requested", "run_started"] and names[-1] == "run_ended"
    assert ours[-1]["status"] == "succeeded" and ours[-1]["ms"] >= 0 and ours[-1]["cost_usd"] > 0

    calls = lines.events("ai_call")
    assert len(calls) == len(model.calls) and all(call["run_id"] == str(run_id) for call in calls)
    assert {call["error"] for call in calls if "error" in call} == {"bad_output", "rate_limited"}
    assert {"task", "model", "prompt", "ms", "attempt", "input_tokens", "output_tokens", "cost_usd"} <= calls[
        0
    ].keys()

    ended = {event["step_id"]: event for event in lines.events("step_ended")}
    assert ended.keys() == {event["step_id"] for event in lines.events("step_started")}
    assert {"kind", "attempt", "ms", "status"} <= next(iter(ended.values())).keys()
    (again,) = lines.events("step_retry")
    assert again["error"] == "rate_limited" and again["level"] == "warning"


@pytest.mark.db
def test_an_unexpected_error_in_a_step_is_reported(db, lines, monkeypatch):
    from localops.workflows import steps

    def broken(ctx, subject, last_try):
        raise KeyError("Asha One")

    load_world(db)
    monkeypatch.setitem(steps.HANDLERS, "audit", broken)
    go(db, parts=["listings"])
    assert {event["error"] for event in lines.events("step_error")} == {"KeyError"}
    assert [event["attempt"] for event in lines.events("step_error")] == [1, 2, 3]
    assert lines.events("run_ended")[0]["level"] == "warning"


# --- People ---------------------------------------------------------------------------------------


@pytest.mark.db
def test_a_decision_can_be_followed_from_the_request(world, claude, lines):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload={"text": "Thank you, dear friend."})
    act(client, item, "approve", version=2)
    client.post(f"/api/v1/work-items/{item}/publish", json={"version_no": 2})
    decisions = lines.events("decision")
    assert [event["action"] for event in decisions] == ["edit", "approve", "publish"]
    assert (decisions[1]["version"], decisions[1]["to_status"]) == (2, "APPROVED")
    (checked,) = lines.events("text_checked")
    assert (checked["work_item"], checked["version"], checked["state"]) == (item, 2, "passed")
    (call,) = lines.events("ai_call")
    requests = {event["request_id"]: event for event in lines.events("request")}
    for event in (*decisions, checked, call):
        assert requests[event["request_id"]]["status"] == 200
    assert requests[checked["request_id"]]["route"] == "/work-items/{item_id}/actions"


@pytest.mark.db
def test_an_override_and_a_failed_check_are_reported(world, claude, lines):
    claude.failures["check"] = ["timeout"]
    item = item_id(world, "r-praise-1")
    act(sign_in("csm"), item, "edit", payload={"text": "Thank you, dear friend."})
    act(sign_in("admin"), item, "accept_unchecked", version=2, reason="I read it")
    assert (lines.events("text_checked")[0]["state"], lines.events("ai_call")[0]["error"]) == (
        "not_checked",
        "timeout",
    )
    assert lines.events("decision")[-1]["action"] == "accept_unchecked"


@pytest.mark.db
def test_a_decision_that_was_rolled_back_is_not_reported(world, lines):
    act(sign_in("csm"), item_id(world, "r-praise-1"), "approve", version=7)
    assert lines.events("decision") == []
    assert lines.events("request")[-1]["status"] == 409


@pytest.mark.db
def test_a_server_error_is_reported_with_its_request(world, lines):
    def broken():
        raise RuntimeError("Asha One")

    app.dependency_overrides[current_user] = broken
    client = browser()
    client._transport.raise_server_exceptions = False
    answer = client.get("/api/v1/overview")
    (event,) = lines.events("request_failed")
    assert (event["error"], event["request_id"]) == ("RuntimeError", answer.json()["request_id"])


@pytest.mark.db
def test_nothing_that_people_wrote_or_typed_is_in_the_logs(db, claude, lines):
    load_world(db)
    go(db, SensibleModel({"classify": ["timeout"] * 3}))
    with db() as session:
        add_people(session)
        said = [review.text for review in session.scalars(select(ReviewRow)) if review.text]
        said += [review.author for review in session.scalars(select(ReviewRow))]
    csm, admin = sign_in("csm"), sign_in("admin")
    attempt(browser(), "stranger@example.test", "hunter2hunter2")
    csm.get("/api/v1/work-items?search=Asha")
    item, danger = item_id(db, "r-praise-1"), item_id(db, "r-nail")
    act(csm, item, "edit", payload={"text": "A private little text."})
    act(admin, danger, "reject", reason="Spoke to Asha by phone")
    with db() as session:
        said += [
            version.payload["text"]
            for version in session.scalars(select(WorkItemVersion))
            if "text" in version.payload
        ]
    said += ["Asha", "phone", "stranger", "hunter2", PASSWORD, "example.test", "private little"]
    written = lines.getvalue()
    assert len(lines.events()) > 40
    assert [words for words in said if words and words in written] == []
