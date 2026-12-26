"""The figures on the cost and feedback screens, compared with the rows they come from."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from localops.db.models import LlmCall, WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import Decision, WorkItemStatus
from localops.evaluation.suites import Example, reviews_suite
from localops.llm.gateway import Budget
from localops.workflows.context import record_call
from tests.people import act, item_id, rewriting_history, sign_in
from tests.test_runs import go
from tests.world import SensibleModel, load_world

pytestmark = pytest.mark.db


def usage(client, query="") -> dict:
    return client.get(f"/api/v1/usage?{query}").json()


def by_key(page) -> dict[str, dict]:
    return {row["key"]: row for row in page["rows"]}


def evaluate_one(model=None) -> None:
    example = Example("x1", "default", 5, "Lovely", Decision.AUTO_APPROVE)
    names, budget = {"default": "Crumb"}, Budget(Decimal(1))
    reviews_suite("practice", [example], model or SensibleModel(), {}, names=names, budget=budget, record=record_call)


# --- Cost -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("group", ["client", "model", "task", "workflow", "day"])
def test_every_view_adds_up_to_the_table(world, group):
    evaluate_one()
    page = usage(sign_in("admin"), f"group_by={group}")
    with world() as session:
        calls, cost = session.execute(select(func.count(), func.sum(LlmCall.estimated_cost_usd))).one()
    assert page["total"]["calls"] == sum(row["calls"] for row in page["rows"]) == calls
    assert page["total"]["cost_usd"] == pytest.approx(float(cost))
    assert sum(row["cost_usd"] for row in page["rows"]) == pytest.approx(float(cost))
    assert sum(row["cost_share"] for row in page["rows"]) == pytest.approx(1, abs=0.001)


def test_spending_is_split_by_workflow(world):
    rows = by_key(usage(sign_in("csm"), "group_by=workflow"))
    assert set(rows) == {"reviews", "replies", "posts"}
    tasks = by_key(usage(sign_in("csm"), "group_by=task"))
    assert rows["reviews"]["calls"] == tasks["classify_review"]["calls"]


def test_only_an_admin_sees_what_evaluation_costs(world):
    evaluate_one()
    assert by_key(usage(sign_in("admin"), "group_by=workflow"))["evaluation"]["calls"] == 1
    assert by_key(usage(sign_in("admin"), "group_by=client"))["evaluation"]["calls"] == 1
    assert "evaluation" not in by_key(usage(sign_in("csm"), "group_by=workflow"))
    assert "evaluation" not in by_key(usage(sign_in("admin"), "group_by=workflow&client_id=T1"))


def test_the_price_of_a_reply_includes_checks_and_rewrites(world):
    page = usage(sign_in("csm"))
    workflows = by_key(usage(sign_in("csm"), "group_by=workflow"))
    reply, post = page["unit_costs"]
    assert (reply["what"], reply["written"], post["what"], post["written"]) == ("reply", 4, "post", 3)
    assert reply["cost_usd"] == pytest.approx(workflows["replies"]["cost_usd"])
    assert reply["each_usd"] == pytest.approx(reply["cost_usd"] / 4, abs=1e-6)


def test_rates_come_with_their_counts(world):
    with world() as session:
        calls = session.scalars(select(LlmCall).filter_by(client_id="T1").order_by(LlmCall.created_at)).all()
        writing = [call for call in calls if call.task in ("draft_reply", "write_posts")]
        calls[0].sdk_retries = 2
        calls[1].attempt = 2
        calls[2].success = False
        calls[3].sdk_retries = None  # from before retries were recorded, so it says nothing either way
        writing[-1].is_rewrite = True
        count, unknown = len(calls), calls[3]
        writers = len([call for call in writing if call is not unknown])
    total = usage(sign_in("csm"))["total"]
    assert total["failed"] == {"count": 1, "of": count, "rate": round(1 / count, 4)}
    assert total["retried"] == {"count": 2, "of": count - 1, "rate": round(2 / (count - 1), 4)}
    assert total["rewritten"] == {"count": 1, "of": writers, "rate": round(1 / writers, 4)}


def test_a_rewrite_is_recorded_as_one(db):
    load_world(db)
    model = SensibleModel()
    model.objections = {"Thank you": "promise"}  # every first draft is sent back
    go(db, model, parts=["reviews"])
    with db() as session:
        kinds = session.execute(
            select(LlmCall.is_rewrite, func.count()).filter_by(task="draft_reply").group_by("is_rewrite")
        )
        assert dict(kinds.all())[True] > 0


def test_an_outage_shows_up_as_failed_calls(db):
    load_world(db)
    go(db, SensibleModel({"classify": ["http_529"] * 20}), parts=["reviews"])
    with db() as session:
        failed = session.scalars(select(LlmCall).filter_by(success=False)).all()
    assert failed and {call.workflow for call in failed} == {"reviews"}
    assert {call.estimated_cost_usd for call in failed} == {0}


# --- What people did with the drafts --------------------------------------------------------------

OURS = {"text": "Thank you, this made our whole week."}
THEIRS = {"text": "Thank you, that is lovely to read."}


@pytest.fixture
def decided(world):
    """Three replies decided in three ways, one still open, and one post that needed a question first."""
    client = sign_in("csm")
    act(client, item_id(world, "r-praise-1"), "approve")
    twice = item_id(world, "r-praise-2")
    act(client, twice, "edit", payload=OURS)
    act(client, twice, "edit", version=2, payload=THEIRS)
    act(client, twice, "approve", version=3)
    act(client, item_id(world, "r-empty"), "reject", reason="Too general")
    post = client.get("/api/v1/work-items?type=post").json()["items"][0]["id"]
    act(client, post, "ask", reason="Does it cover rolls?")
    act(client, post, "answer", reason="Yes")
    act(client, post, "approve")
    with rewriting_history(world) as session:
        # Pretend that the drafts had been waiting for two and for four hours.
        for key, hours in (("r-praise-1", 2), ("r-praise-2", 4)):
            item = session.scalar(select(WorkItem.id).filter_by(subject_key=key))
            mine = select(WorkItemEvent.created_at).filter_by(work_item_id=item, action="approve").scalar_subquery()
            session.execute(
                update(WorkItemEvent)
                .where(WorkItemEvent.work_item_id == item, WorkItemEvent.action == "created")
                .values(created_at=mine - timedelta(hours=hours))
            )
    return client


def test_feedback_matches_a_count_made_by_hand(decided):
    page = decided.get("/api/v1/feedback").json()
    replies = by_key(page)["review_reply"]
    assert replies["decided"] == 3
    assert replies["approved"] == {"count": 2, "of": 3, "rate": 0.6667}
    assert replies["rejected"] == {"count": 1, "of": 3, "rate": 0.3333}
    assert replies["edited"] == {"count": 1, "of": 3, "rate": 0.3333}
    assert replies["intervened"] == {"count": 2, "of": 3, "rate": 0.6667}  # the edit and the rejection
    assert replies["average_edits"] == 0.67
    assert replies["average_hours_to_approval"] == 3.0
    post = by_key(page)["post"]
    assert (post["decided"], post["edited"]["count"], post["intervened"]["count"]) == (1, 0, 1)  # it was a question
    assert (page["total"]["decided"], page["total"]["approved"]["count"]) == (4, 3)


def test_the_whole_way_of_the_drafts_matches_a_count_made_by_hand(decided):
    page = decided.get("/api/v1/feedback").json()
    # Four replies and three posts were written. Three replies and one post are decided.
    assert (page["written"], page["waiting"], page["accepted_unchecked"]) == (7, 3, 0)
    assert page["total"]["unchanged"] == {"count": 2, "of": 3, "rate": 0.6667}


def test_common_check_failures_count_each_text_once(world, claude):
    client, item, post = sign_in("csm"), item_id(world, "r-praise-1"), item_id(world, "r-praise-2")
    claude.objections = {"dentist": "medical"}
    for version, text in enumerate(["Call 98765 43210.", "Call 98765 43211.", "Call me, I am a dentist."], start=1):
        act(client, item, "edit", version=version, payload={"text": text})
    act(client, post, "edit", payload={"text": "Write to us at shop@example.test"})
    with world() as session:  # and one draft of the AI that arrived with a problem
        version = {"version_no": 2, "problems": [{"code": "medical", "message": "No"}], "validation": "failed"}
        draft = session.scalars(select(WorkItem).filter_by(subject_key="r-empty")).one()
        session.add(WorkItemVersion(work_item_id=draft.id, payload={"text": "Hm"}, **version))
    failures = client.get("/api/v1/feedback").json()["failures"]
    counted = [(row["code"], row["drafts"], row["edits"]) for row in failures]
    assert counted[0] == ("contact_details", 0, 2)  # two texts, although one of them had it twice
    assert ("medical", 1, 1) in counted
    assert "not_checked" not in {code for code, *_ in counted}  # the AI had no reason to read these yet


def test_a_check_that_did_not_run_is_a_failure_of_its_own(world, claude):
    claude.failures["check"] = ["timeout"]
    item = item_id(world, "r-praise-1")
    act(sign_in("csm"), item, "edit", payload=OURS)
    admin = sign_in("admin")
    act(admin, item, "accept_unchecked", version=2, reason="I read it")
    page = admin.get("/api/v1/feedback").json()
    assert page["failures"] == [{"code": "not_checked", "drafts": 0, "edits": 1}]
    assert page["accepted_unchecked"] == 1


def test_escalations_say_how_they_ended(world):
    csm, admin = sign_in("csm"), sign_in("admin")
    opened = {"opened": 1, "waiting": 1, "approved": 0, "rejected": 0, "closed": 0, "average_hours": None}
    assert csm.get("/api/v1/feedback").json()["escalations"] == opened  # the nail in the roll
    for key in ("r-praise-1", "r-praise-2", "r-empty"):
        act(csm, item_id(world, key), "escalate", reason="Please look")
    act(admin, item_id(world, "r-nail"), "approve")
    act(admin, item_id(world, "r-praise-1"), "reject", reason="Call them instead")
    with rewriting_history(world) as session:
        for key, hours in (("r-nail", 1), ("r-praise-1", 4)):
            item = session.scalar(select(WorkItem.id).filter_by(subject_key=key))
            ended = select(func.max(WorkItemEvent.created_at)).filter_by(work_item_id=item).scalar_subquery()
            session.execute(
                update(WorkItemEvent)
                .where(WorkItemEvent.work_item_id == item, WorkItemEvent.action.in_(["created", "escalate"]))
                .values(created_at=ended - timedelta(hours=hours))
            )
        session.execute(
            update(WorkItem).where(WorkItem.subject_key == "r-empty").values(status=WorkItemStatus.SUPERSEDED)
        )
    ended = csm.get("/api/v1/feedback").json()["escalations"]
    assert ended == {"opened": 4, "waiting": 1, "approved": 1, "rejected": 1, "closed": 1, "average_hours": 2.5}


def test_feedback_keeps_the_ai_text_beside_the_approved_one(decided, world):
    page = decided.get("/api/v1/feedback").json()
    (edit,) = page["edits"]
    assert edit["final_text"] == THEIRS["text"] and edit["edits"] == 2
    assert edit["ai_text"] not in (OURS["text"], THEIRS["text"]) and "Thank you." in edit["ai_text"]
    (rejection,) = page["rejections"]
    assert (rejection["reason"], rejection["ai_text"] != "") == ("Too general", True)


def test_a_reopened_item_is_not_decided(decided, world):
    act(decided, item_id(world, "r-praise-1"), "reopen", reason="Look again")
    assert by_key(decided.get("/api/v1/feedback").json())["review_reply"]["decided"] == 2


def test_drafts_that_arrived_with_problems_are_counted(world):
    with world() as session:
        item = session.scalars(select(WorkItem).filter_by(subject_key="r-praise-1")).one()
        assert item.current_version == 1
    before = sign_in("csm").get("/api/v1/feedback").json()["drafts_with_problems"]
    assert before == {"count": 0, "of": 7, "rate": 0.0}


def test_feedback_is_limited_to_your_clients(decided):
    assert decided.get("/api/v1/feedback?client_id=T2").status_code == 404
    assert sign_in("admin").get("/api/v1/feedback?client_id=T2").json()["total"]["decided"] == 0


def test_no_decisions_means_no_rates(world):
    total = sign_in("csm").get("/api/v1/feedback").json()["total"]
    assert (total["decided"], total["approved"]["rate"], total["average_hours_to_approval"]) == (0, None, None)
