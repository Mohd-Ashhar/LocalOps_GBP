"""Every decision on a screen can be traced back to what it was based on."""

import pytest
from sqlalchemy import select, update

from localops.db.models import ReviewAnalysis, ReviewRow, WorkItemVersion
from tests.people import act, item_id, rewriting_history, sign_in
from tests.test_runs import go

pytestmark = pytest.mark.db
OURS = {"text": "Thank you, this made our whole week."}


def test_a_review_shows_everything_behind_its_decision(world):
    page = sign_in("csm").get("/api/v1/reviews/r-nail").json()
    assert (page["decision"], page["risk_level"]) == ("escalate_now", "high")
    assert page["signals"][0]["matched"] in page["text"]
    assert all(quote["quote"] in page["text"] for quote in page["evidence"])
    readings = page["trace"]["readings"]
    assert readings and readings[0]["task"] == "classify_review"
    assert readings[-1]["model"] == page["model"]
    assert page["prompt_version"]
    assert (page["reply"]["check"], page["work_item_status"]) == ("passed", "ESCALATED")


def test_a_review_that_already_has_a_reply_can_be_opened_too(world):
    page = sign_in("csm").get("/api/v1/reviews/r-done").json()
    assert page["replied"] is True
    assert page["reply"] is None
    assert page["reason"]


def test_a_reading_from_before_traces_were_kept_says_so_by_being_empty(world):
    with world() as session:
        session.execute(update(ReviewAnalysis).values(trace={}, risk_level=None))
    page = sign_in("csm").get("/api/v1/reviews/r-nail").json()
    assert page["trace"] == {"readings": [], "doubts": [], "conflict": None}
    assert page["risk_level"] is None


def test_an_unknown_review_and_one_of_another_client_look_the_same(world):
    csm = sign_in("csm")
    answers = [csm.get(f"/api/v1/reviews/{key}") for key in ("r-other", "nothing")]
    assert [answer.status_code for answer in answers] == [404, 404]
    assert answers[0].json()["message"] == answers[1].json()["message"]


def test_findings_come_with_what_was_compared(world):
    listings = sign_in("csm").get("/api/v1/listings").json()["listings"]
    finding = next(f for row in listings for f in row["findings"] if f["issue_type"] == "phone_mismatch")
    assert finding["evidence"] == {"verdict": "different", "reason": "different number"}
    phones = [line for row in listings for line in row["comparison"] if line["field"] == "phone"]
    # The form that was really compared: digits only, without the country code.
    assert all(line["listing_plain"].isdigit() and len(line["listing_plain"]) == 10 for line in phones)
    assert {line["verdict"] for line in phones if line["listing_plain"] != line["official_plain"]} == {"different"}


def test_the_ai_text_stays_beside_the_edited_one(world):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=OURS)
    versions = client.get(f"/api/v1/work-items/{item}").json()["versions"]
    assert [(v["version_no"], v["by_person"]) for v in versions] == [(2, True), (1, False)]
    assert versions[0]["payload"] != versions[1]["payload"]


def test_only_people_who_can_act_see_who_owns_an_escalation(world):
    path = f"/api/v1/work-items/{item_id(world, 'r-nail')}"
    assert sign_in("csm").get(path).json()["escalation_owner"]
    assert sign_in("viewer").get(path).json()["escalation_owner"] is None
    calm = f"/api/v1/work-items/{item_id(world, 'r-praise-1')}"
    assert sign_in("csm").get(calm).json()["escalation_owner"] is None


def test_today_shows_decisions_open_faults_and_unchecked_texts(world):
    client = sign_in("csm")
    before = client.get("/api/v1/overview").json()
    assert before["decisions"] == []
    row = before["clients"][0]
    fixes = client.get("/api/v1/work-items?type=listing_fix").json()["items"]
    assert row["open_fixes"] == len(fixes)
    assert row["serious_fixes"] == sum(item["lane"] == "high" for item in fixes)

    item = item_id(world, "r-praise-1")
    act(client, item, "reject", reason="Too general")
    unread = select(WorkItemVersion.id).where(WorkItemVersion.work_item_id == item_id(world, "r-praise-2"))
    with rewriting_history(world) as session:
        problem = [{"code": "not_checked", "message": "The AI check did not run"}]
        session.execute(
            update(WorkItemVersion)
            .where(WorkItemVersion.id.in_(unread))
            .values(validation="not_checked", problems=problem)
        )
    after = client.get("/api/v1/overview").json()
    assert after["clients"][0]["not_checked"] == row["not_checked"] + 1
    assert after["clients"][0]["with_problems"] == row["with_problems"]
    assert [(d["action"], d["user"], d["reason"]) for d in after["decisions"]] == [("reject", "Csm", "Too general")]


def test_today_says_why_a_run_is_only_partly_finished(world):
    from decimal import Decimal

    with world() as session:
        session.execute(update(ReviewRow).where(ReviewRow.review_id == "r-nail").values(text="Glass in my bun."))
    go(world, parts=["reviews"], budget_usd=Decimal("0.0000001"))
    run = sign_in("csm").get("/api/v1/overview").json()["clients"][0]["last_run"]
    assert run["status"] == "partial"
    assert "budget" in run["error"]
