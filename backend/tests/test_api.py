import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from localops.api.app import app
from localops.db.models import (
    AuditEvent,
    EvalResult,
    EvalRun,
    LlmCall,
    PublishJob,
    WorkflowRun,
    WorkflowStep,
    WorkItem,
    WorkItemVersion,
)
from localops.domain.enums import WorkItemStatus as S
from localops.settings import ROOT, load_config
from tests.people import act, item_id, rewriting_history, sign_in
from tests.world import EDITED_SALE

pytestmark = pytest.mark.db


def test_the_front_end_types_match_the_api():
    """Fails when the API changes without its front end types. Fix it with: sh scripts/types.sh"""
    assert json.loads((ROOT / "frontend" / "openapi.json").read_text(encoding="utf-8")) == app.openapi()


# --- Signing in -----------------------------------------------------------------------------------


def test_nothing_is_readable_without_signing_in(world):
    client = TestClient(app, base_url="http://localhost")
    for path in ("me", "overview", "work-items", "listings", "reviews", "content", "runs", "usage", "settings"):
        answer = client.get(f"/api/v1/{path}")
        assert answer.status_code == 401
        assert answer.json()["code"] == "not_signed_in"
        assert answer.json()["request_id"]


def test_another_website_cannot_use_the_session(world):
    client = sign_in("csm")
    answer = act(client, item_id(world, "r-praise-1"), "approve")
    assert answer.status_code == 200
    client.headers["Origin"] = "https://evil.example"
    assert act(client, item_id(world, "r-praise-2"), "approve").json()["code"] == "wrong_origin"


# --- One client must never see another ------------------------------------------------------------


def test_lists_only_show_permitted_clients(world):
    client = sign_in("csm")
    assert [c["client_id"] for c in client.get("/api/v1/me").json()["clients"]] == ["T1"]
    assert [c["client_id"] for c in client.get("/api/v1/overview").json()["clients"]] == ["T1"]
    lists = {"work-items": "items", "listings": "listings", "reviews": "reviews", "content": "posts"}
    for path, key in lists.items():
        rows = client.get(f"/api/v1/{path}").json()[key]
        assert rows and {row["client_id"] for row in rows} == {"T1"}
    assert {run["client_id"] for run in client.get("/api/v1/runs").json()} == {"T1"}
    assert [row["key"] for row in client.get("/api/v1/usage?group_by=client").json()["rows"]] == ["T1"]
    assert "r-other" not in client.get("/api/v1/exports/review_decisions_all.csv").text


def test_every_route_refuses_the_wrong_client(world):
    """Walks the real route table, so a new route is covered as soon as it exists."""
    csm, admin = sign_in("csm"), sign_in("admin")
    other_item = item_id(world, "r-other")
    other_run = admin.get("/api/v1/runs?client_id=T2").json()[0]["id"]
    ids = {"item_id": other_item, "run_id": other_run, "client_id": "T2", "filename": "listing_audit.csv"}
    ids |= {"review_id": "r-other", "google_id": uuid.uuid4()}
    ids |= {"token_id": uuid.uuid4(), "confirmation_id": uuid.uuid4()}
    bodies = {
        "/work-items/{item_id}/actions": {"action": "approve", "version_no": 1},
        "/work-items/{item_id}/check": {"payload": {"text": "Hi"}},
        "/work-items/{item_id}/publish": {"version_no": 1},
        "/runs": {"client_id": "T2", "as_of": "2026-12-24", "parts": ["listings"]},
        "/clients/{client_id}/google/publishing": {"agreed": True, "note": "x"},
        "/clients/{client_id}/google/locations/{google_id}": {"mapping": "ignored"},
        "/confirmations/{confirmation_id}/confirm": {},
    }
    # These only ever concern the person who is signed in. test_confirmations.py has other people try the last ones.
    own = {"/auth/login", "/auth/logout", "/auth/logout-all", "/auth/password", "/me"}
    own |= {"/usage/assistants", "/access-tokens", "/confirmations"}
    same_for_everyone = {"/health", "/system", "/review-policy"}
    skip = own | same_for_everyone | {"/overview", "/work-items/bulk-approve"}
    admin_only = {"/settings", "/evaluations", "/evaluations/{evaluation_id}", "/users/{user_id}/revoke-sessions"}
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        route = path.removeprefix("/api/v1")
        if route in skip:
            continue
        for method in methods:
            url = path.format(**ids, evaluation_id=uuid.uuid4(), user_id=uuid.uuid4())
            if method == "get" and "{" not in route or "{filename}" in route:
                url += "?client_id=T2"
            answer = csm.request(method, url, json=bodies.get(route))
            refused = 403 if route in admin_only or ("/google" in route and method != "get") else 404
            assert answer.status_code == refused, f"{method} {route}: {answer.text}"
            checked += 1
    assert checked >= 18
    bulk = csm.post("/api/v1/work-items/bulk-approve", json={"items": [{"id": other_item, "version_no": 1}]})
    assert bulk.json() == [{"id": other_item, "approved": False, "message": "Not found"}]


def test_viewers_cannot_change_anything(world):
    client = sign_in("viewer")
    item = item_id(world, "r-praise-1")
    assert client.get(f"/api/v1/work-items/{item}").json()["allowed_actions"] == []
    assert act(client, item, "approve").status_code == 403
    assert client.post(f"/api/v1/work-items/{item}/publish", json={"version_no": 1}).status_code == 403
    run = {"client_id": "T1", "as_of": "2026-12-24", "parts": ["listings"]}
    assert client.post("/api/v1/runs", json=run).status_code == 403
    assert client.get("/api/v1/clients/T1").json()["escalation_contact"] is None


# --- Approving ------------------------------------------------------------------------------------


def test_approve_then_publish_are_two_steps_and_nothing_is_sent(world):
    client = sign_in("csm")
    item = item_id(world, "r-praise-1")
    assert client.post(f"/api/v1/work-items/{item}/publish", json={"version_no": 1}).json()["code"] == "wrong_status"
    approved = act(client, item, "approve").json()
    assert approved["item"]["status"] == S.APPROVED
    assert approved["published_at"] is None
    done = client.post(f"/api/v1/work-items/{item}/publish", json={"version_no": 1}).json()
    assert done["item"]["status"] == S.PUBLISHED_SIMULATED
    assert done["request"]["method"] == "PUT"
    assert done["request"]["url"].endswith("/reviews/{reviewId}/reply")
    assert [event["action"] for event in done["events"]] == ["publish", "approve", "created"]
    assert done["events"][1]["user"] == "Csm"
    with world() as session:
        assert session.scalars(select(PublishJob.status)).all() == ["simulated"]
    assert act(client, item, "reopen", reason="Oops").status_code == 409


def test_only_an_admin_can_approve_an_escalated_review(world):
    csm, admin = sign_in("csm"), sign_in("admin")
    item = item_id(world, "r-nail")
    detail = csm.get(f"/api/v1/work-items/{item}").json()
    assert detail["item"]["status"] == S.ESCALATED
    assert detail["allowed_actions"] == ["edit"]
    assert act(csm, item, "approve").status_code == 403
    assert act(csm, item, "reject", reason="No").status_code == 403
    assert act(admin, item, "approve").json()["item"]["status"] == S.APPROVED


def test_reopening_cannot_be_used_to_skip_an_escalation(world):
    csm, admin = sign_in("csm"), sign_in("admin")
    item = item_id(world, "r-praise-1")
    act(csm, item, "escalate", reason="Not sure")
    act(admin, item, "reject", reason="No reply needed")
    reopened = act(csm, item, "reopen", reason="Try again").json()
    assert reopened["item"]["status"] == S.ESCALATED
    assert act(csm, item, "approve").status_code == 403


def test_an_edit_makes_a_new_version_and_is_checked_again(world):
    client = sign_in("csm")
    item = item_id(world, "r-praise-1")
    bad = act(client, item, "edit", payload={"text": "Thanks! We guarantee you will love it."}).json()
    assert bad["item"]["current_version"] == 2
    assert bad["blocked"] and bad["problems"][0]["code"] == "never_say"
    assert act(client, item, "approve", version=2).json()["code"] == "has_problems"
    good = act(client, item, "edit", version=2, payload={"text": "Thank you, this made our whole week."}).json()
    assert good["problems"] == []
    assert act(client, item, "approve", version=3).status_code == 200
    assert [v["version_no"] for v in good["versions"]] == [3, 2, 1]
    assert good["versions"][-1]["created_by"] == "LocalOps"


def test_two_people_cannot_overwrite_each_other(world):
    first, second = sign_in("csm"), sign_in("admin")
    item = item_id(world, "r-praise-1")
    act(first, item, "edit", payload={"text": "Thank you, this made our whole week."})
    answer = act(second, item, "edit", payload={"text": "Thank you."})
    assert answer.status_code == 409
    assert answer.json()["details"] == {"current_version": 2}


def test_editing_a_post_checks_the_offer_and_the_date(world):
    client = sign_in("csm")
    items = client.get("/api/v1/work-items?type=post").json()["items"]
    item = items[0]["id"]

    def check(text=EDITED_SALE, day="2026-12-29"):
        body = {"payload": {"text": text, "cta": "Shop", "post_date": day}}
        return [p["code"] for p in client.post(f"/api/v1/work-items/{item}/check", json=body).json()["problems"]]

    assert check() == []
    assert check(EDITED_SALE.replace("Up to ", "")) == ["offer_terms", "number"]
    assert check(day="2027-01-20") == ["post_date"]
    assert client.get(f"/api/v1/work-items/{item}").json()["item"]["current_version"] == 1  # checking saves nothing


def test_rejecting_needs_a_reason(world):
    client = sign_in("csm")
    item = item_id(world, "ggl-7f3a:phone_mismatch:phone")
    assert act(client, item, "reject").json()["code"] == "reason_required"
    assert act(client, item, "reject", reason="Client uses this line").json()["item"]["status"] == S.REJECTED


def test_a_phone_fix_becomes_the_right_google_request(world):
    client = sign_in("csm")
    item = item_id(world, "ggl-7f3a:phone_mismatch:phone")
    payload = {"correct_value": "12", "suggested_fix": "Fix it"}
    assert act(client, item, "edit", payload=payload).json()["blocked"]
    detail = act(client, item, "edit", 2, payload=payload | {"correct_value": "+91 80 5550 0001"}).json()
    request = detail["request"]
    assert request["method"] == "PATCH" and request["url"].endswith("?updateMask=phoneNumbers")
    assert request["body"]["phoneNumbers"]["primaryPhone"] == "+91 80 5550 0001"


def test_questions_can_be_asked_and_answered(world):
    client = sign_in("csm")
    item = item_id(world, "r-praise-1")
    assert act(client, item, "ask", reason="Is this a regular?").json()["item"]["status"] == S.CLARIFICATION
    assert act(client, item, "approve").status_code == 409
    assert act(client, item, "answer", reason="Yes").json()["item"]["status"] == S.PENDING_REVIEW


def test_bulk_approval_only_takes_simple_items(world):
    client = sign_in("admin")
    keys = ["r-praise-1", "r-nail", "ggl-7f3a:phone_mismatch:phone"]
    ids = [item_id(world, key) for key in keys]
    body = {"items": [{"id": i, "version_no": 1} for i in ids]}
    results = client.post("/api/v1/work-items/bulk-approve", json=body).json()
    assert [r["approved"] for r in results] == [True, False, False]


def test_an_item_to_confirm_needs_a_note(world):
    with world() as session:
        item = session.scalars(select(WorkItem).filter_by(subject_key="r-praise-1")).one()
        item.context = item.context | {"needs_confirmation": "Ask the client."}
    client = sign_in("csm")
    item = item_id(world, "r-praise-1")
    assert act(client, item, "approve").json()["code"] == "confirmation_required"
    assert act(client, item, "approve", reason="Confirmed by phone").status_code == 200


def test_bad_input_is_explained_without_repeating_it(world):
    client = sign_in("csm")
    answer = act(client, item_id(world, "r-praise-1"), "edit", payload={"text": "ok", "secret-field": "s3cret"})
    assert answer.status_code == 422
    assert answer.json()["code"] == "invalid_input"
    assert "s3cret" not in answer.text


# --- Operations -----------------------------------------------------------------------------------


def test_runs_can_be_started_cancelled_and_resumed(world):
    client = sign_in("csm")
    body = {"client_id": "T1", "as_of": "2026-12-24", "parts": ["listings"]}
    run = client.post("/api/v1/runs", json=body).json()
    assert (run["status"], run["requested_by"]) == ("queued", "Csm")
    assert client.post("/api/v1/runs", json=body).json()["code"] == "run_refused"
    assert client.post(f"/api/v1/runs/{run['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/v1/runs/{run['id']}/resume").json()["status"] == "queued"


def test_durations_come_from_the_recorded_times(world):
    client = sign_in("csm")
    run_id = client.get("/api/v1/runs").json()[0]["id"]
    noon = datetime(2026, 12, 24, 12, tzinfo=UTC)
    with world() as session:
        run = session.get_one(WorkflowRun, uuid.UUID(run_id))
        run.started_at, run.finished_at = noon, noon + timedelta(seconds=90)
        steps = session.scalars(select(WorkflowStep).filter_by(run_id=run.id, kind="classify")).all()
        for number, step in enumerate(steps, start=1):
            step.started_at, step.finished_at = noon, noon + timedelta(seconds=number)
        for number, call in enumerate(session.scalars(select(LlmCall).filter_by(client_id="T1"))):
            call.latency_ms = 9000 if number == 0 else 1000
    detail = client.get(f"/api/v1/runs/{run_id}").json()
    assert detail["run"]["seconds"] == 90
    (reading,) = [row for row in detail["times"] if row["kind"] == "classify"]
    assert (reading["average_seconds"], reading["slowest_seconds"]) == ((len(steps) + 1) / 2, len(steps))
    total = client.get("/api/v1/usage").json()["total"]
    assert 1000 < total["average_ms"] < total["slow_ms"] <= 9000


def test_ai_parts_are_refused_without_a_key(world):
    body = {"client_id": "T1", "as_of": "2026-12-24", "parts": ["reviews"]}
    assert sign_in("csm").post("/api/v1/runs", json=body).json()["code"] == "ai_not_configured"
    assert sign_in("csm").get("/api/v1/system").json()["ai_configured"] is False


def test_cost_totals_match_the_ledger(world):
    client = sign_in("admin")
    for group in ("client", "model", "task", "day"):
        page = client.get(f"/api/v1/usage?group_by={group}").json()
        assert page["total"]["cost_usd"] == pytest.approx(sum(row["cost_usd"] for row in page["rows"]))
    assert "invoice" in page["note"]


def test_exports_cannot_run_formulas_in_excel(world):
    with rewriting_history(world) as session:
        version = session.scalars(
            select(WorkItemVersion)
            .join(WorkItem, WorkItem.id == WorkItemVersion.work_item_id)
            .where(WorkItem.subject_key == "r-praise-1")
        ).one()
        version.payload = {"text": "=HYPERLINK(1)"}
    client = sign_in("csm")
    assert "'=HYPERLINK(1)" in client.get("/api/v1/exports/review_replies.csv").text
    assert "'+91" not in client.get("/api/v1/exports/listing_audit.csv").text


def test_evaluations_are_for_admins(world):
    with world() as session:
        session.add(
            EvalRun(suite="x", dataset_version="v", models={}, prompt_versions={}, metrics={}, gates=[], passed=True)
        )
    rows = sign_in("admin").get("/api/v1/evaluations").json()
    assert rows[0]["suite"] == "x"
    assert sign_in("admin").get(f"/api/v1/evaluations/{rows[0]['id']}").json()["results"] == []


def test_an_evaluation_shows_what_changed_since_the_one_before(world):
    with world() as session:
        for day, actual in ((1, "needs_human"), (2, "auto_approve")):
            run = EvalRun(
                created_at=datetime(2026, 12, day, tzinfo=UTC),
                suite="challenge",
                stage="regression",
                dataset_version="v",
                label_version=f"labels-{day}",
                models={},
                prompt_versions={},
                metrics={},
                gates=[],
                passed=True,
            )
            session.add(run)
            session.flush()
            for item, decision in (("C-1", actual), ("C-2", "flag_fake")):
                session.add(EvalResult(eval_run_id=run.id, item_id=item, actual=decision, detail={}))
    admin = sign_in("admin")
    newest, oldest = admin.get("/api/v1/evaluations").json()
    page = admin.get(f"/api/v1/evaluations/{newest['id']}").json()
    assert (page["evaluation"]["stage"], page["previous"]["label_version"]) == ("regression", "labels-1")
    assert page["changes"] == [{"item_id": "C-1", "expected": None, "before": "needs_human", "after": "auto_approve"}]
    first = admin.get(f"/api/v1/evaluations/{oldest['id']}").json()
    assert (first["previous"], first["changes"]) == (None, [])


def test_an_old_evaluation_shows_the_newer_figures_from_its_own_predictions(world):
    saved = {"confusion": {}, "notes": ["Kept"]}
    with world() as session:
        run = EvalRun(suite="challenge", dataset_version="v", models={}, prompt_versions={}, gates=[], passed=False)
        run.metrics = saved
        session.add(run)
        session.flush()
        for item, actual in (("C-1", "auto_approve"), ("C-2", "needs_human")):
            session.add(
                EvalResult(eval_run_id=run.id, item_id=item, expected="needs_human", actual=actual, detail={})
            )
        run_id = run.id
    metrics = sign_in("admin").get(f"/api/v1/evaluations/{run_id}").json()["evaluation"]["metrics"]
    assert metrics["false_safe"] == {"count": 1, "of": 2, "rate": 0.5, "items": ["C-1"]}
    assert (metrics["texts_right"], metrics["notes"]) == (1, ["Kept"])
    with world() as session:
        assert session.get(EvalRun, run_id).metrics == saved


def test_settings_show_rules_but_no_secrets(world):
    answer = sign_in("admin").get("/api/v1/settings")
    assert answer.json()["config"]["models"]["total_budget_usd"] == load_config("models")["total_budget_usd"]
    assert "password" not in answer.text.casefold() and "api_key" not in answer.text.casefold()


def test_important_events_leave_a_trail(world):
    client = sign_in("csm")
    client.get("/api/v1/exports/listing_audit.csv")
    with world() as session:
        assert {"sign_in", "export"} <= set(session.scalars(select(AuditEvent.action)))
