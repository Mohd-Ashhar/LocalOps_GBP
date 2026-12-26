"""When Claude does not answer, the run says so, earlier work is kept, and Resume finishes the job."""

from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from localops.db.models import (
    AdvisoryRow,
    AnalysisCache,
    OfferSpecRow,
    PlannedPost,
    ReviewAnalysis,
    ReviewRow,
    WorkflowRun,
    WorkflowStep,
    WorkItem,
    WorkItemVersion,
)
from localops.domain.enums import RunStatus, WorkItemStatus
from localops.workflows.runner import claim_next, execute, resume
from tests.people import act, add_people, item_id, sign_in
from tests.test_runs import go
from tests.world import SensibleModel, load_world

pytestmark = pytest.mark.db
# The model sees the danger here, and no rule does.
SUBTLE = "Careful, a nail was baked right into the bun."


def outage() -> SensibleModel:
    return SensibleModel({task: ["timeout"] * 99 for task in ("classify", "reply", "check", "posts", "offer")})


def drafts(db) -> dict[str, tuple[str, str, int]]:
    """Status, wording and version of everything that has wording."""
    with db() as session:
        rows = session.execute(
            select(WorkItem.subject_key, WorkItem.status, WorkItemVersion.payload, WorkItem.current_version).join(
                WorkItemVersion,
                (WorkItemVersion.work_item_id == WorkItem.id)
                & (WorkItemVersion.version_no == WorkItem.current_version),
            )
        ).all()
    return {key: (status, payload["text"], number) for key, status, payload, number in rows if "text" in payload}


def forget_answers(db) -> None:
    with db() as session:
        session.execute(delete(AnalysisCache))


def rewrite_review(db, review_id: str, text: str) -> None:
    with db() as session:
        session.get_one(ReviewRow, review_id).text = text


def finish(db, run_id, model=None) -> RunStatus:
    with db() as session:
        resume(session, session.get_one(WorkflowRun, run_id))
    with db() as session:
        claim = claim_next(session)
    assert claim.run_id == run_id
    return execute(claim, model or SensibleModel(), retry_delay=lambda attempt: 0)


def run_row(db, run_id) -> WorkflowRun:
    with db() as session:
        return session.get_one(WorkflowRun, run_id)


# --- Earlier work ---------------------------------------------------------------------------------


def test_an_outage_never_replaces_finished_drafts(db):
    load_world(db)
    go(db)
    before = drafts(db)
    forget_answers(db)
    status, _, _ = go(db, outage())
    assert status is RunStatus.PARTIAL
    assert drafts(db) == before


def test_an_outage_never_lowers_an_escalation(db):
    load_world(db)
    rewrite_review(db, "r-nail", SUBTLE)
    go(db, parts=["reviews"])
    before = drafts(db)["r-nail"]
    assert before[0] == WorkItemStatus.ESCALATED
    forget_answers(db)
    # Only the reading fails, so a fresh "careful" reply would be ready to take its place.
    go(db, SensibleModel({"classify": ["timeout"] * 99}), parts=["reviews"])
    assert drafts(db)["r-nail"] == before


def test_a_new_danger_is_raised_even_during_an_outage(db):
    load_world(db)
    go(db, parts=["reviews"])
    rewrite_review(db, "r-praise-1", "I bit into a nail.")  # a rule sees this one
    go(db, outage(), parts=["reviews"])
    status, text, _ = drafts(db)["r-praise-1"]
    assert (status, text) == (WorkItemStatus.ESCALATED, "")  # the cheerful reply is gone


def test_an_unchecked_draft_does_not_replace_a_checked_one(db):
    load_world(db)
    go(db)
    before = drafts(db)
    status, _, _ = go(db, SensibleModel({"check": ["timeout"] * 99}))
    assert status is RunStatus.PARTIAL
    assert drafts(db) == before


class Parrot(SensibleModel):
    """Repeats one earlier reply, so each reply is too similar to it, and each post lacks its facts."""

    def __init__(self, words: str) -> None:
        super().__init__()
        self.words = words

    def _unique(self, text: str, seed: str) -> str:
        return self.words


def test_a_draft_with_a_problem_does_not_replace_a_clean_one(db):
    load_world(db)
    go(db)
    before = drafts(db)
    parrot = Parrot(before["r-praise-2"][1])
    go(db, parrot)
    assert drafts(db) == before
    # When the review itself has changed, the old reply may no longer fit, so the new one is shown.
    rewrite_review(db, "r-praise-1", "The rye loaf is good.")
    go(db, parrot, parts=["reviews"])
    assert {key for key, draft in drafts(db).items() if draft != before[key]} == {"r-praise-1"}


# --- The state of the run -------------------------------------------------------------------------


def test_a_failed_task_marks_its_step_and_says_why(db):
    load_world(db)
    _, run_id, _ = go(db, SensibleModel({"reply": ["refused"] * 99}), parts=["reviews"])
    with db() as session:
        steps = session.scalars(select(WorkflowStep).filter_by(run_id=run_id)).all()
    assert {(s.kind, s.error) for s in steps if s.status == "failed"} == {("reply", "refused")}
    assert "Claude declined to answer" in run_row(db, run_id).error
    assert "Resume" in run_row(db, run_id).error


def test_an_unexpected_error_is_not_blamed_on_the_ai(db, monkeypatch):
    from localops.workflows import steps

    def broken(*args):
        raise ValueError("secret review text")

    monkeypatch.setitem(steps.HANDLERS, "audit", broken)
    load_world(db)
    _, run_id, _ = go(db)
    message = run_row(db, run_id).error
    assert "unexpected error (ValueError)" in message and "secret" not in message


def test_a_run_that_reached_its_budget_can_be_resumed(db):
    load_world(db)
    status, run_id, _ = go(db, budget_usd=Decimal("0.0000001"))
    assert status is RunStatus.PARTIAL
    assert "budget" in run_row(db, run_id).error
    assert finish(db, run_id) is RunStatus.SUCCEEDED
    assert run_row(db, run_id).error is None
    everything = drafts(db)
    assert len(everything) == 7 and all(text for _, text, _ in everything.values())


def test_a_budget_that_ends_at_the_last_check_is_named_and_raised_too(db):
    load_world(db)
    status, run_id, _ = go(db, SensibleModel({"check": ["budget_reached"] * 99}))
    before = run_row(db, run_id)
    assert (status, "budget of this run is used up" in before.error) == (RunStatus.PARTIAL, True)
    assert finish(db, run_id) is RunStatus.SUCCEEDED
    assert run_row(db, run_id).budget_usd > before.budget_usd


def test_resuming_reads_the_failed_reviews_and_writes_their_replies_again(db):
    load_world(db)
    rewrite_review(db, "r-nail", SUBTLE)
    status, run_id, _ = go(db, SensibleModel({"classify": ["timeout"] * 99}), parts=["reviews"])
    assert status is RunStatus.PARTIAL
    assert drafts(db)["r-nail"][0] == WorkItemStatus.PENDING_REVIEW
    assert finish(db, run_id) is RunStatus.SUCCEEDED
    assert drafts(db)["r-nail"][0] == WorkItemStatus.ESCALATED
    with db() as session:
        assert session.scalar(select(func.count()).select_from(ReviewAnalysis)) == 5  # replaced, not repeated
        assert "failure" not in set(session.scalars(select(ReviewAnalysis.decided_by)))


def test_resuming_makes_no_second_item_and_keeps_what_a_person_wrote_meanwhile(db, claude):
    load_world(db)
    with db() as session:
        add_people(session)
    _, run_id, _ = go(db, SensibleModel({"reply": ["timeout"] * 99}), parts=["reviews"])
    before = drafts(db)
    assert before["r-praise-1"][1] == ""  # the review has its place in the queue, and no draft yet
    mine = "Written by me while the AI was away."
    act(sign_in("csm"), item_id(db, "r-praise-1"), "edit", payload={"text": mine})
    writer = SensibleModel()
    assert finish(db, run_id, writer) is RunStatus.SUCCEEDED
    after = drafts(db)
    assert after.keys() == before.keys()
    assert after["r-praise-1"][1:] == (mine, 2)
    assert after["r-praise-2"][1]  # the others got their drafts
    with db() as session:
        assert session.scalar(select(func.count()).select_from(WorkItem)) == len(before)


def test_planning_posts_again_does_not_repeat_the_plan(db):
    load_world(db)

    def saved(session):
        tables = (OfferSpecRow, PlannedPost, AdvisoryRow)
        return [session.scalar(select(func.count()).select_from(table)) for table in tables]

    go(db, parts=["listings", "content"])
    with db() as session:
        clean = saved(session)
    status, run_id, _ = go(db, SensibleModel({"offer": ["timeout"] * 3}), parts=["listings", "content"])
    assert status is RunStatus.PARTIAL
    assert finish(db, run_id) is RunStatus.SUCCEEDED
    with db() as session:
        assert saved(session) == [2 * count for count in clean]  # one full set for each of the two runs


def test_old_proposals_are_closed_only_once_nothing_is_missing(db):
    load_world(db)
    go(db, parts=["reviews"])
    with db() as session:
        session.get_one(ReviewRow, "r-nail").replied = True  # so it needs no reply any more
    _, run_id, _ = go(db, SensibleModel({"reply": ["refused"] * 99}), parts=["reviews"])
    assert drafts(db)["r-nail"][0] == WorkItemStatus.ESCALATED
    assert finish(db, run_id) is RunStatus.SUCCEEDED
    assert drafts(db)["r-nail"][0] == WorkItemStatus.SUPERSEDED
