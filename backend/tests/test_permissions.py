"""Who may do what, written out in full. A change of rights has to be made here as well, so it cannot go unnoticed."""

import pytest
from sqlalchemy import update

from localops.approvals.actions import RULES, Readiness, allowed_actions
from localops.db.models import User, WorkItem
from localops.domain.enums import CheckState, Role, WorkItemStatus
from tests.people import act, item_id, sign_in

S, C = WorkItemStatus, CheckState
PASSED = Readiness(C.PASSED, outdated=False, accepted=False)
UNREAD = Readiness(C.NOT_CHECKED, outdated=False, accepted=False)
CHECKS = {
    "passed": PASSED,
    "not checked": UNREAD,
    "accepted": Readiness(C.NOT_CHECKED, outdated=False, accepted=True),
    "failed": Readiness(C.FAILED, outdated=False, accepted=False),
    "pending": Readiness(C.PENDING, outdated=False, accepted=False),
    "outdated": Readiness(C.PASSED, outdated=True, accepted=False),
    "outdated and not checked": Readiness(C.NOT_CHECKED, outdated=True, accepted=False),
}
BY_STATUS = {  # for a text that passed its check
    S.PENDING_REVIEW: "edit approve reject ask escalate",
    S.CLARIFICATION: "edit reject answer escalate",
    S.ESCALATED: "edit approve reject",
    S.APPROVED: "reopen publish",
    S.PUBLISHING: "",
    S.PUBLISHED: "",
    S.PUBLISH_FAILED: "reopen publish",
    S.REJECTED: "reopen",
    S.PUBLISHED_SIMULATED: "",
    S.SUPERSEDED: "",
}
FOR_AN_ADMIN = {S.ESCALATED: {"approve", "reject"}}  # a CSM may not do these
OPEN = (S.PENDING_REVIEW, S.CLARIFICATION, S.ESCALATED)
READ_AGAIN = {"not checked", "pending", "outdated", "outdated and not checked"}


def expected(role: Role, status: WorkItemStatus, check: str) -> set[str]:
    if role is Role.VIEWER:
        return set()
    actions = set(BY_STATUS[status].split())
    if role is Role.CSM:
        actions -= FOR_AN_ADMIN.get(status, set())
    if status in OPEN and check in READ_AGAIN:
        actions.add("recheck")
    if status in OPEN and check == "not checked" and role is Role.ADMIN:
        actions.add("accept_unchecked")
    return actions


@pytest.mark.parametrize("status", S)
@pytest.mark.parametrize("role", Role)
def test_every_role_has_exactly_these_actions(role, status):
    for name, check in CHECKS.items():
        actions = allowed_actions(WorkItem(status=status, context={}), User(role=role), check)
        assert set(actions) == expected(role, status, name), name


def test_only_something_that_was_not_sent_yet_can_be_withdrawn():
    waiting = Readiness(C.PASSED, outdated=False, accepted=False, unsent=True)
    for role, may in ((Role.ADMIN, ["withdraw"]), (Role.CSM, ["withdraw"]), (Role.VIEWER, [])):
        assert allowed_actions(WorkItem(status=S.PUBLISHING, context={}), User(role=role), waiting) == may


@pytest.mark.parametrize(("name", "ready"), [(name, name in ("passed", "accepted")) for name in CHECKS])
def test_only_a_text_that_passed_or_was_accepted_is_ready(name, ready):
    assert CHECKS[name].ready is ready


@pytest.mark.db
def test_the_api_refuses_everything_else(world):
    """The interface hides these buttons, but only the server's answer counts."""
    item = item_id(world, "r-praise-1")
    for role in Role:
        client = sign_in(role)
        for status in S:
            with world() as session:
                session.execute(update(WorkItem).where(WorkItem.subject_key == "r-praise-1").values(status=status))
            for action in RULES.keys() - expected(role, status, "passed"):
                answer = act(client, item, action, reason="Trying", payload={"text": "Mine"})
                refused = (403,) if role is Role.VIEWER else (403, 409)
                assert answer.status_code in refused, (role, status, action, answer.text)
