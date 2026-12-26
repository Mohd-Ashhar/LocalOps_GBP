"""The team hears about something serious once, and learns nothing private from the email."""

import json
from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from localops import alerts
from localops.db.models import EscalationAlert, WorkItem
from localops.domain.enums import WorkItemStatus
from localops.settings import get_settings
from localops.workflows.runner import claim_next, execute, resume
from tests.people import sign_in
from tests.test_runs import go
from tests.world import SensibleModel, load_world

pytestmark = pytest.mark.db


class Resend:
    """Answers with the next status, and with 200 once they are used up."""

    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []
        self.answers: list[httpx.Response | Exception] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        answer = self.answers.pop(0) if self.answers else httpx.Response(200, json={"id": "1"})
        if isinstance(answer, Exception):
            raise answer
        return answer

    def send_all(self) -> None:
        with httpx.Client(transport=httpx.MockTransport(self)) as http:
            while alerts.send_next(http):
                pass

    def emails(self) -> list[dict]:
        return [json.loads(request.content) for request in self.asked]


@pytest.fixture
def resend(monkeypatch):
    monkeypatch.setattr(get_settings(), "alert_to", "lead@example.test, second@example.test")
    monkeypatch.setattr(get_settings(), "resend_api_key", SecretStr("re_test"))
    return Resend()


def saved(db) -> list[EscalationAlert]:
    with db() as session:
        return list(session.scalars(select(EscalationAlert).order_by(EscalationAlert.created_at)))


def test_a_run_sends_one_email_that_holds_nothing_private(db, resend):
    load_world(db)
    go(db)
    resend.send_all()
    (email,) = resend.emails()
    assert email["to"] == ["lead@example.test", "second@example.test"]
    assert "1 item needs a decision" in email["subject"]
    with db() as session:
        item = session.scalars(select(WorkItem).filter_by(subject_key="r-nail")).one()
    assert f"/approvals?view=all&item={item.id}" in email["text"]
    assert "safety incident" in email["text"]
    assert item.context["text"] not in str(email)
    assert item.context["author"].split()[0] not in str(email)
    assert item.context["reason"] not in str(email)
    assert resend.asked[0].headers["Idempotency-Key"] == str(saved(db)[0].id)


def test_the_same_escalation_is_not_reported_by_the_next_run(db, resend):
    load_world(db)
    go(db)
    again = SensibleModel()
    again.opening = "Other words. "
    go(db, again)
    resend.send_all()
    assert len(resend.asked) == 1


def test_a_resumed_run_does_not_report_it_twice(db, resend):
    load_world(db)
    _, run_id, _ = go(db, SensibleModel({"posts": ["refused", "refused", "refused", "refused"]}))
    with db() as session:
        from localops.db.models import WorkflowRun

        resume(session, session.get_one(WorkflowRun, run_id))
    with db() as session:
        mine = claim_next(session)
    execute(mine, SensibleModel(), retry_delay=lambda attempt: 0)
    assert len(saved(db)) == 1


def test_nothing_is_saved_while_alerts_are_off(db):
    load_world(db)
    go(db)
    assert saved(db) == []


def test_an_item_that_a_person_escalates_is_reported_too(world, resend):
    with world() as session:
        item = session.scalars(select(WorkItem).filter_by(subject_key="r-praise-1")).one()
    body = {"action": "escalate", "version_no": item.current_version, "reason": "Private words of a colleague"}
    answer = sign_in("csm").post(f"/api/v1/work-items/{item.id}/actions", json=body)
    assert answer.status_code == 200, answer.text
    resend.send_all()
    (email,) = resend.emails()
    assert str(item.id) in email["text"]
    assert "Private words" not in str(email)


def test_nobody_is_disturbed_when_everything_is_decided_already(db, resend):
    load_world(db)
    go(db)
    with db() as session:
        session.scalars(select(WorkItem).filter_by(subject_key="r-nail")).one().status = WorkItemStatus.REJECTED
    resend.send_all()
    assert resend.asked == []
    assert [alert.state for alert in saved(db)] == ["not_needed"]


def test_a_lost_answer_is_tried_again_under_the_same_name(db, resend, later):
    load_world(db)
    go(db)
    resend.answers = [httpx.ReadTimeout("lost"), httpx.Response(500, text="broken")]
    resend.send_all()
    (alert,) = saved(db)
    assert (alert.state, alert.problem) == ("waiting", "Resend gave no answer (ReadTimeout)")
    later.forward(minutes=2)
    resend.send_all()
    assert "Resend refused it (500)" in saved(db)[0].problem
    later.forward(minutes=10)
    resend.send_all()
    (alert,) = saved(db)
    assert (alert.state, alert.problem, alert.tries) == ("sent", None, 3)
    assert len({request.headers["Idempotency-Key"] for request in resend.asked}) == 1


def test_an_email_that_was_sent_before_with_more_items_counts_as_sent(db, resend):
    load_world(db)
    go(db)
    resend.answers = [httpx.Response(409, json={"name": "invalid_idempotent_request", "message": "x"})]
    resend.send_all()
    assert saved(db)[0].state == "sent"


def test_it_gives_up_in_the_end_and_an_admin_sees_why(world, resend, later):
    with world() as session:
        item = session.scalars(select(WorkItem).filter_by(subject_key="r-nail")).one()
        alerts.about(session, "T1", [item.id])
    refusal = {"name": "validation_error", "message": "You can only send testing emails to your own address"}
    resend.answers = [httpx.Response(403, json=refusal) for _ in range(20)]
    for _ in range(12):
        resend.send_all()
        later.forward(hours=9)
    assert saved(world)[0].state == "failed"
    assert len(resend.asked) == len(alerts.WAITS) + 1
    shown = sign_in("admin").get("/api/v1/settings").json()["alerts"]
    assert "your own address" in shown["problem"]
    assert (shown["waiting"], shown["last_sent_at"]) == (0, None)
    assert "re_test" not in str(shown)


def test_all_tries_fit_in_the_time_resend_remembers():
    assert sum(alerts.WAITS, timedelta()) < timedelta(hours=24)
