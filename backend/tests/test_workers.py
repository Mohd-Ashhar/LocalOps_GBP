"""Two workers, crashes and shared budgets. Whatever happens, work is saved once and paid for once."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from localops.db.models import LlmCall, WorkflowRun, WorkflowStep, WorkItem
from localops.domain.enums import RunStatus, StepStatus
from localops.llm.gateway import LlmFailure
from localops.settings import load_config
from localops.workflows import runner
from localops.workflows.context import load_context
from localops.workflows.runner import RunRefused, claim_next, create_run, execute, now, resume
from tests.factories import AS_OF
from tests.test_runs import go, start
from tests.world import SensibleModel, load_world

pytestmark = pytest.mark.db


def let_the_lease_run_out(db, run_id) -> None:
    with db() as session:
        session.get_one(WorkflowRun, run_id).lease_until = now() - timedelta(seconds=1)


def take_over(db):
    with db() as session:
        return claim_next(session)


# --- Two workers ----------------------------------------------------------------------------------


def test_a_replaced_worker_saves_nothing(db):
    """The first worker falls asleep in the middle of a step. A second one takes the run and finishes it."""
    load_world(db)
    first = start(db, parts=["reviews"])
    model, second = SensibleModel(), []
    answer = model._answer

    def fall_asleep(request):
        if not second:
            second.append(None)
            let_the_lease_run_out(db, first.run_id)
            second[0] = take_over(db)
            assert execute(second[0], SensibleModel(), retry_delay=lambda attempt: 0) is RunStatus.SUCCEEDED
        return answer(request)

    model._answer = fall_asleep
    with db() as session:
        before = session.scalar(select(func.count()).select_from(WorkItem))
    status = execute(first, model, retry_delay=lambda attempt: 0)
    assert (before, status) == (0, RunStatus.SUCCEEDED)  # what the second worker made of it
    with db() as session:
        steps = session.scalars(select(WorkflowStep)).all()
        assert {step.status for step in steps} == {StepStatus.SUCCEEDED}
        assert len(steps) == len({step.step_key for step in steps})
        items = session.scalars(select(WorkItem)).all()
        assert {item.current_version for item in items} == {1}


def test_a_replaced_worker_takes_no_new_steps_and_does_not_end_the_run(db):
    load_world(db)
    first = start(db, parts=["listings"])
    let_the_lease_run_out(db, first.run_id)
    second = take_over(db)
    assert (second.run_id, second.owner != first.owner) == (first.run_id, True)
    assert execute(first, None) is RunStatus.RUNNING
    with db() as session:
        run = session.get_one(WorkflowRun, first.run_id)
        assert (run.status, run.lease_owner) == (RunStatus.RUNNING, second.owner)
        assert session.scalar(select(func.count()).select_from(WorkflowStep)) == 0
    assert execute(second, None) is RunStatus.SUCCEEDED


def test_a_late_worker_nobody_replaced_carries_on(db):
    """A laptop that slept and woke up again is still the owner."""
    load_world(db)
    claim = start(db, parts=["listings"])
    let_the_lease_run_out(db, claim.run_id)
    assert execute(claim, None) is RunStatus.SUCCEEDED


# --- Crashes --------------------------------------------------------------------------------------


def test_a_step_that_keeps_crashing_the_worker_is_given_up_after_three_tries(db, monkeypatch):
    load_world(db)
    claim = start(db, parts=["listings", "content"])

    class Killed(BaseException):
        """Ends the process without a chance to tidy up."""

    def crash(ctx, subject, last_try):
        raise Killed

    monkeypatch.setitem(runner.HANDLERS, "audit", crash)
    for _ in range(runner.MAX_ATTEMPTS):
        with pytest.raises(Killed):
            execute(claim, SensibleModel())
        let_the_lease_run_out(db, claim.run_id)
        claim = take_over(db)
    assert execute(claim, SensibleModel(), retry_delay=lambda attempt: 0) is RunStatus.PARTIAL
    with db() as session:
        audit = session.scalars(select(WorkflowStep).filter_by(kind="audit")).one()
        assert (audit.status, audit.attempts, audit.error) == (StepStatus.FAILED, 3, "crashed")
        assert "the worker stopped every time" in session.get_one(WorkflowRun, claim.run_id).error
        assert session.scalar(select(func.count()).filter(WorkItem.type == "post")) == 3  # the rest went on


# --- Money ----------------------------------------------------------------------------------------


def spend(db, amount) -> None:
    with db() as session:
        session.add(
            LlmCall(
                task="x",
                provider="p",
                model="m",
                prompt_version="v",
                estimated_cost_usd=Decimal(amount),
                latency_ms=1,
                success=True,
            )
        )


def test_runs_side_by_side_share_one_limit(db):
    load_world(db)
    ours = load_context(start(db).run_id, SensibleModel())
    theirs = load_context(start(db, client_id="T2").run_id, SensibleModel())
    ours.ai._budget.check()
    spend(db, load_config("models")["total_budget_usd"])  # the other run, a moment later
    for context in (ours, theirs):
        with pytest.raises(LlmFailure) as failure:
            context.ai._budget.check()
        assert failure.value.kind == "total_budget_reached"


def test_the_two_limits_are_told_apart(db):
    load_world(db)
    spend(db, load_config("models")["total_budget_usd"])
    status, run_id, _ = go(db, parts=["reviews"])
    assert status is RunStatus.PARTIAL
    with db() as session:
        run = session.get_one(WorkflowRun, run_id)
        assert "the limit on all AI spending is reached" in run.error
        budget = run.budget_usd
        resume(session, run)
        assert run.budget_usd == budget  # more money for this run would not help


# --- One active run per client --------------------------------------------------------------------


def test_the_database_refuses_a_second_active_run(db):
    load_world(db)
    start(db, parts=["listings"])
    with pytest.raises(IntegrityError, match="uq_workflow_runs_one_active"), db() as session:
        session.add(WorkflowRun(client_id="T1", as_of=AS_OF, parts=["listings"], budget_usd=1))


def test_an_old_run_cannot_be_resumed_beside_a_new_one(db):
    load_world(db)
    _, old, _ = go(db, parts=["reviews"], budget_usd=Decimal("0.0000001"))
    with db() as session:
        create_run(session, "T1", AS_OF, ["listings"])
    with db() as session, pytest.raises(RunRefused, match="already in progress"):
        resume(session, session.get_one(WorkflowRun, old))
