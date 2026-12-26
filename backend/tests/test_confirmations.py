"""An AI assistant asks, and only the person it works for decides."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, update

from localops.db.models import AuditEvent, Confirmation, PublishJob, WorkItem, WorkItemEvent
from localops.domain.enums import Permission
from localops.domain.enums import WorkItemStatus as S
from tests.assistants import answer, issue, older, refusal
from tests.people import act, item_id, sign_in

pytestmark = pytest.mark.db


def status(db, item: str) -> str:
    with db() as session:
        return session.get_one(WorkItem, uuid.UUID(item)).status


def ask(db, tool: str, item: str, role: str = "csm", version: int = 1, **more) -> dict:
    return answer(issue(db, role)[0], tool, work_item_id=item, version_no=version, **more)


def confirm(client, asked: dict, note: str | None = None):
    return client.post(f"/api/v1/confirmations/{asked['confirmation_id']}/confirm", json={"note": note})


def test_an_approval_waits_for_the_person(world):
    item, (token_id, _) = item_id(world, "r-praise-1"), issue(world)
    asked = answer(token_id, "approve_work_item", work_item_id=item, version_no=1)
    assert asked["state"] == "waiting" and "Nothing has been decided yet" in asked["next"]
    assert asked["link"] == f"http://localhost:3000/confirm?request={asked['confirmation_id']}"
    assert status(world, item) == S.PENDING_REVIEW

    csm = sign_in("csm")
    waiting = csm.get("/api/v1/confirmations").json()
    assert [(row["id"], row["action"], row["asked_by"]) for row in waiting] == [
        (asked["confirmation_id"], "approve", "csm's Claude")
    ]
    assert confirm(csm, asked).json()["state"] == "confirmed"
    assert status(world, item) == S.APPROVED
    assert csm.get("/api/v1/confirmations").json() == []
    told = answer(token_id, "get_confirmation_status", confirmation_id=asked["confirmation_id"])
    assert (told["state"], told["item_status"]) == ("confirmed", "APPROVED")
    with world() as session:
        event = session.scalars(select(WorkItemEvent).filter_by(action="approve")).one()
        assert event.user_id and event.token_id is None  # the person did it
        trail = session.scalars(select(AuditEvent.action).where(AuditEvent.action.startswith("confirmation")))
        assert list(trail) == ["confirmation_asked", "confirmation_given"]


def test_a_rejection_uses_the_words_of_the_person(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    asked = ask(world, "reject_work_item", item, reason="The assistant finds it dull")
    assert csm.get(f"/api/v1/confirmations/{asked['confirmation_id']}").json()["reason"].startswith("The assistant")
    assert confirm(csm, asked).json()["code"] == "reason_required"
    assert status(world, item) == S.PENDING_REVIEW
    assert confirm(csm, asked, "Too short for this review").json()["state"] == "confirmed"
    with world() as session:
        event = session.scalars(select(WorkItemEvent).filter_by(action="reject")).one()
        assert event.reason == "Too short for this review"


def test_publishing_needs_two_separate_confirmations(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    token_id, _ = issue(world)
    this = {"work_item_id": item, "version_no": 1}
    assert "[wrong_status]" in refusal(token_id, "publish_approved_content", **this)  # not approved yet
    confirm(csm, answer(token_id, "approve_work_item", **this))
    asked = answer(token_id, "publish_approved_content", **this)
    with world() as session:
        assert not session.scalars(select(PublishJob)).all()
    assert confirm(csm, asked).status_code == 200
    assert status(world, item) == S.PUBLISHED_SIMULATED
    with world() as session:
        job = session.scalars(select(PublishJob)).one()
        assert (job.mode, job.version_no) == ("simulated", 1)
        assert session.scalars(select(AuditEvent).filter_by(action="publish_requested")).one()


def test_a_declined_request_stays_declined(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    asked = ask(world, "approve_work_item", item)
    assert csm.post(f"/api/v1/confirmations/{asked['confirmation_id']}/decline").json()["state"] == "declined"
    assert confirm(csm, asked).json()["code"] == "not_waiting"
    assert status(world, item) == S.PENDING_REVIEW


def test_only_the_person_behind_the_token_can_confirm(world):
    item = item_id(world, "r-praise-1")
    asked = ask(world, "approve_work_item", item)
    path = f"/api/v1/confirmations/{asked['confirmation_id']}"
    for other in ("admin", "viewer"):
        client = sign_in(other)
        assert client.get(path).status_code == 404
        assert confirm(client, asked).status_code == (404 if other == "admin" else 403)
        assert client.post(f"{path}/decline").status_code == (404 if other == "admin" else 403)
        assert client.get("/api/v1/confirmations").json() == []
    assert "[not_found]" in refusal(
        issue(world, "admin")[0], "get_confirmation_status", confirmation_id=asked["confirmation_id"]
    )
    assert status(world, item) == S.PENDING_REVIEW


def test_a_request_ends_after_half_an_hour(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    asked = ask(world, "approve_work_item", item)
    older(world, Confirmation, uuid.UUID(asked["confirmation_id"]), minutes=31)
    late = confirm(csm, asked).json()
    assert late["code"] == "not_waiting" and "30 minutes" in late["message"]
    assert csm.get("/api/v1/confirmations").json() == []
    assert status(world, item) == S.PENDING_REVIEW
    assert ask(world, "approve_work_item", item)["confirmation_id"] != asked["confirmation_id"]


def test_a_request_counts_for_one_version_only(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    asked = ask(world, "approve_work_item", item)
    assert act(csm, item, "edit", payload={"text": "Thank you for stopping by."}).status_code == 200
    late = confirm(csm, asked).json()
    assert late["code"] == "not_waiting" and "text has changed" in late["message"]
    told = csm.get(f"/api/v1/confirmations/{asked['confirmation_id']}").json()
    assert told["state"] == "outdated" and csm.get("/api/v1/confirmations").json() == []
    assert status(world, item) == S.PENDING_REVIEW


def test_asking_twice_is_one_request_and_two_clicks_are_one_approval(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    token_id, _ = issue(world)
    first, second = (answer(token_id, "approve_work_item", work_item_id=item, version_no=1) for _ in range(2))
    assert first["confirmation_id"] == second["confirmation_id"]
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda _: confirm(csm, first).status_code, range(4)))
    assert codes == [200, 422, 422, 422]
    with world() as session:
        assert len(session.scalars(select(WorkItemEvent).filter_by(action="approve")).all()) == 1


def test_what_would_be_refused_is_refused_when_it_is_asked(world):
    token_id, _ = issue(world)
    item = {"work_item_id": item_id(world, "r-praise-1")}
    assert "[conflict]" in refusal(token_id, "approve_work_item", **item, version_no=2)
    escalated = item_id(world, "r-nail")
    with world() as session:
        session.execute(update(WorkItem).where(WorkItem.subject_key == "r-nail").values(status=S.ESCALATED))
    refused = refusal(token_id, "approve_work_item", work_item_id=escalated, version_no=1)
    assert "[forbidden]" in refused and "only an admin" in refused
    with world() as session:
        assert not session.scalars(select(Confirmation)).all()


def test_the_checks_run_again_when_the_person_confirms(world):
    """Between the question and the click, somebody else has rejected it."""
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    asked = ask(world, "approve_work_item", item)
    assert act(sign_in("admin"), item, "reject", reason="Not this one").status_code == 200
    assert confirm(csm, asked).json()["code"] == "wrong_status"
    assert status(world, item) == S.REJECTED


def test_what_the_client_must_confirm_needs_a_note_from_the_person(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    with world() as session:
        row = session.get_one(WorkItem, uuid.UUID(item))
        row.context = row.context | {"needs_confirmation": "Ask the client whether this is right"}
    asked = ask(world, "approve_work_item", item)
    assert confirm(csm, asked).json()["code"] == "confirmation_required"
    assert confirm(csm, asked, "Confirmed by the client on the phone").status_code == 200


def test_a_signed_in_person_has_no_use_for_a_request(world):
    body = {"work_item_id": item_id(world, "r-praise-1"), "action": "approve", "version_no": 1}
    assert sign_in("csm").post("/api/v1/confirmations", json=body).json()["code"] == "not_an_assistant"


def test_an_ended_token_can_ask_nothing_but_the_person_may_still_answer(world):
    item, csm = item_id(world, "r-praise-1"), sign_in("csm")
    token_id, _ = issue(world, permissions=(Permission.READ, Permission.DECIDE))
    asked = answer(token_id, "approve_work_item", work_item_id=item, version_no=1)
    csm.delete(f"/api/v1/access-tokens/{token_id}")
    assert "was ended" in refusal(token_id, "approve_work_item", work_item_id=item, version_no=1)
    assert confirm(csm, asked).status_code == 200
