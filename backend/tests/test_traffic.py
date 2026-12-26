"""The figures on requests to Google and from AI assistants, compared with what really happened."""

import pytest
from sqlalchemy import func, select

from localops.db.models import Confirmation, GoogleCall, LlmCall, WorkItem
from localops.domain.enums import RunStatus
from localops.settings import get_settings
from tests.assistants import answer, issue, older, refusal
from tests.google_world import RIVERSIDE, agree, ask_to_publish, decide, deliver, read_from_google
from tests.people import act, item_id, sign_in
from tests.test_runs import go

pytestmark = pytest.mark.db


def google_usage(role: str = "csm", **asked) -> dict:
    answered = sign_in(role).get("/api/v1/usage/google", params=asked)
    assert answered.status_code == 200, answered.text
    return answered.json()


def assistant_usage(role: str = "csm") -> dict:
    return sign_in(role).get("/api/v1/usage/assistants").json()


def by_key(rows: list[dict]) -> dict[str, dict]:
    return {row["key"]: row for row in rows}


# --- Google ---------------------------------------------------------------------------------------


def test_requests_and_errors_add_up_to_the_table(connected, google, later):
    google.fail("/locations", times=2)  # busy twice, so the third attempt works
    assert read_from_google(connected)[0] is RunStatus.SUCCEEDED
    google.revoke_everything()
    assert read_from_google(connected)[0] is not RunStatus.SUCCEEDED
    page = google_usage()
    with connected() as session:
        mine = GoogleCall.client_id == "T1"
        calls, failed = session.execute(
            select(func.count(), func.count().filter(GoogleCall.trouble.is_not(None))).where(mine)
        ).one()
    assert page["mode"] == "mock"
    assert page["total"]["calls"] == sum(row["calls"] for row in page["rows"]) == calls
    assert page["total"]["failed"]["count"] == sum(one["count"] for one in page["errors"]) == failed
    listed = by_key(page["rows"])["locations.list"]
    assert (listed["failed"]["count"], listed["retried"]["count"]) == (2, 2)
    errors = {one["key"]: one for one in page["errors"]}
    assert errors["google_busy"]["count"] == 2
    assert "connect it again" in errors["google_reconnect"]["label"]
    assert page["syncs"]["succeeded"] == 1 and sum(page["syncs"].values()) == 2
    assert page["last_sync_at"] and page["average_sync_seconds"] is not None


def test_errors_of_google_are_not_errors_of_the_ai(connected, google, later):
    google.fail("/locations", times=1)
    read_from_google(connected)
    csm = sign_in("csm")
    assert csm.get("/api/v1/usage").json()["total"]["calls"] == 0
    with connected() as session:
        call = dict(task="classify_review", provider="fake", model="m", prompt_version="1", estimated_cost_usd=0)
        session.add(LlmCall(client_id="T1", latency_ms=5, success=False, error_type="timeout", **call))
    assert csm.get("/api/v1/usage").json()["total"]["failed"]["count"] == 1
    assert [one["key"] for one in google_usage()["errors"]] == ["google_busy"]


def test_publishing_is_counted_until_google_shows_it(connected, google, later):
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    google.add_review(google.places["accounts/1"][RIVERSIDE], "r1", 5, "Great bread.")
    read_from_google(connected)
    go(connected, parts=["reviews"])
    agree()
    with connected() as session:
        item = str(session.scalars(select(WorkItem.id).filter_by(type="review_reply")).one())
    act(sign_in("csm"), item, "approve")
    ask_to_publish(sign_in("csm"), item)
    assert google_usage()["publishing"] == {"waiting": 1}
    deliver(connected)
    assert google_usage()["publishing"] == {"sent": 1}
    assert google_usage()["average_seconds_to_live"] is None
    for minutes in (1, 5):
        later.forward(minutes=minutes)
        deliver(connected)
    page = google_usage()
    assert page["publishing"] == {"live": 1}
    assert page["average_seconds_to_live"] == 360


def test_figures_of_the_mock_never_look_like_the_real_ones(connected, google, later, monkeypatch):
    read_from_google(connected)
    assert google_usage()["total"]["calls"] > 0
    for mode in ("live", "off"):
        monkeypatch.setattr(get_settings(), "google_mode", mode)
        page = google_usage()
        assert (page["mode"], page["total"]["calls"], page["rows"], page["errors"]) == (mode, 0, [], [])


# --- AI assistants --------------------------------------------------------------------------------


def test_calls_and_decisions_of_assistants_are_counted(world):
    token_id, _ = issue(world, "csm")
    item = item_id(world, "r-praise-1")
    answer(token_id, "list_clients")
    answer(token_id, "list_clients")
    refusal(token_id, "get_reviews", client_id="T2")
    first = answer(token_id, "approve_work_item", work_item_id=item, version_no=1)["confirmation_id"]
    assert sign_in("csm").post(f"/api/v1/confirmations/{first}/confirm", json={}).status_code == 200
    second = answer(token_id, "publish_approved_content", work_item_id=item, version_no=1)["confirmation_id"]
    older(world, Confirmation, second, hours=1)

    page = assistant_usage()
    assert {key: row["calls"] for key, row in by_key(page["rows"]).items()} == {
        "list_clients": 2,
        "get_reviews": 1,
        "approve_work_item": 1,
        "publish_approved_content": 1,
    }
    assert (page["total"]["calls"], page["total"]["failed"]["count"]) == (5, 1)
    assert page["problems"] == [{"key": "not_found", "label": "Not found", "count": 1}]
    assert page["confirmations"] == {"confirmed": 1, "expired": 1}


def test_only_an_admin_sees_the_assistants_of_others(world):
    answer(issue(world, "csm")[0], "list_clients")
    answer(issue(world, "viewer", permissions=["read"])[0], "list_clients")
    assert assistant_usage("viewer")["total"]["calls"] == 1
    assert assistant_usage("csm")["total"]["calls"] == 1
    assert assistant_usage("admin")["total"]["calls"] == 2


def test_nothing_happened_yet(world):
    page = assistant_usage()
    assert (page["rows"], page["problems"], page["confirmations"]) == ([], [], {})
    assert page["total"]["failed"] == {"count": 0, "of": 0, "rate": None}
