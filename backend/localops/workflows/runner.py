"""Runs the steps. PostgreSQL holds the queue, so a crashed run picks up where it stopped."""

import logging
import time
import uuid
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from localops.db.models import WorkflowRun, WorkflowStep
from localops.db.session import session_scope
from localops.domain.enums import Part, RunStatus, StepStatus
from localops.llm.gateway import LlmFailure, Transport, explain
from localops.settings import get_settings, load_config
from localops.workflows.context import RunContext, load_context
from localops.workflows.steps import FATAL, HANDLERS, RetryLater, add_steps, first_steps

log = logging.getLogger("localops.runner")
LEASE = timedelta(minutes=2)
MAX_ATTEMPTS = 3
ACTIVE = (RunStatus.QUEUED, RunStatus.RUNNING)


class RunRefused(Exception):
    """The run cannot start, with a reason a person can act on."""


def now() -> datetime:
    return datetime.now(UTC)


def ai_is_ready() -> bool:
    key = get_settings().anthropic_api_key
    return bool(key and key.get_secret_value())


def create_run(
    session: Session,
    client_id: str,
    as_of: date,
    parts: list[str],
    requested_by: uuid.UUID | None = None,
    budget_usd: Decimal | None = None,
) -> WorkflowRun:
    parts = [part.value for part in Part if part in parts]
    if not parts:
        raise RunRefused("Choose at least one part to run: listings, reviews or content")
    # Holding this lock stops two people from starting the same client at the same moment.
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"run:{client_id}"))))
    busy = select(WorkflowRun.id).where(WorkflowRun.client_id == client_id, WorkflowRun.status.in_(ACTIVE))
    if session.scalar(busy.limit(1)):
        raise RunRefused(f"A run for {client_id} is already in progress")
    budget = budget_usd or Decimal(str(load_config("models")["run_budget_usd"]))
    run = WorkflowRun(client_id=client_id, as_of=as_of, parts=parts, requested_by=requested_by, budget_usd=budget)
    session.add(run)
    session.flush()
    return run


def claim_next(session: Session) -> uuid.UUID | None:
    """Takes the oldest waiting run, or one whose worker stopped renewing its lease."""
    abandoned = (WorkflowRun.status == RunStatus.RUNNING) & (WorkflowRun.lease_until < now())
    run = session.scalars(
        select(WorkflowRun)
        .where(or_(WorkflowRun.status == RunStatus.QUEUED, abandoned))
        .order_by(WorkflowRun.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).one_or_none()
    return claim(run) if run else None


def claim(run: WorkflowRun) -> uuid.UUID:
    run.status = RunStatus.RUNNING
    run.lease_until = now() + LEASE
    run.started_at = run.started_at or now()
    return run.id


def request_cancel(session: Session, run: WorkflowRun) -> None:
    if run.status not in ACTIVE:
        raise RunRefused("Only a waiting or running run can be cancelled")
    run.cancel_requested = True
    if run.status == RunStatus.QUEUED:
        _close(session, run, RunStatus.CANCELLED)


def resume(session: Session, run: WorkflowRun) -> None:
    """Runs only the steps that did not succeed."""
    if run.status not in (RunStatus.CANCELLED, RunStatus.FAILED, RunStatus.PARTIAL):
        raise RunRefused("Only a cancelled, failed or partly finished run can be resumed")
    unfinished = WorkflowStep.status.in_([StepStatus.CANCELLED, StepStatus.FAILED])
    left = session.execute(
        select(WorkflowStep.kind, WorkflowStep.error).where(WorkflowStep.run_id == run.id, unfinished)
    ).all()
    kinds = {kind for kind, _ in left}
    if any(error == "budget_reached" for _, error in left):
        # Without more money it would stop at the same place. The limit on all spending still holds.
        run.budget_usd += Decimal(str(load_config("models")["run_budget_usd"]))
    # Newly classified reviews still need replies and a place in the summary.
    again = {"finish"} | ({"plan_replies", "summarise"} if "classify" in kinds else set())
    session.execute(
        update(WorkflowStep)
        .where(WorkflowStep.run_id == run.id, or_(unfinished, WorkflowStep.kind.in_(again)))
        .values(status=StepStatus.PENDING, attempts=0, error=None, not_before=None)
    )
    run.status, run.cancel_requested, run.error, run.finished_at = RunStatus.QUEUED, False, None, None


def execute(
    run_id: uuid.UUID,
    transport: Transport | None,
    retry_delay: Callable[[int], float] = lambda attempt: 5.0 * 3 ** (attempt - 1),
) -> RunStatus:
    """Works through a claimed run, stage by stage, with several AI steps at a time."""
    try:
        ctx = load_context(run_id, transport)
        _prepare(ctx)
    except Exception as error:
        log.exception("Run %s could not start", run_id)
        return _end(run_id, f"Could not start: {type(error).__name__}")

    workers = load_config("models")["concurrency"]
    in_flight: set[Future[str | None]] = set()
    fatal: str | None = None
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="step") as pool:
        while True:
            stop = _renew_lease(run_id) or fatal is not None
            ready, waiting = ([], False) if stop else _take_ready(run_id, workers - len(in_flight))
            in_flight |= {pool.submit(_run_step, ctx, step_id, retry_delay) for step_id in ready}
            if not in_flight:
                if not waiting:
                    break
                time.sleep(0.2)
                continue
            done, in_flight = wait(in_flight, timeout=5, return_when=FIRST_COMPLETED)
            fatal = next((result for future in done if (result := future.result())), fatal)
    return _end(run_id, fatal)


def _prepare(ctx: RunContext) -> None:
    with session_scope() as session:
        # Steps left 'running' belong to a worker that died. They saved nothing, so they start again.
        session.execute(
            update(WorkflowStep)
            .where(WorkflowStep.run_id == ctx.run_id, WorkflowStep.status == StepStatus.RUNNING)
            .values(status=StepStatus.PENDING)
        )
        if not session.scalar(select(WorkflowStep.id).where(WorkflowStep.run_id == ctx.run_id).limit(1)):
            add_steps(session, ctx, first_steps(ctx))


def _renew_lease(run_id: uuid.UUID) -> bool:
    """Returns True when someone asked for the run to stop."""
    with session_scope() as session:
        run = session.get_one(WorkflowRun, run_id)
        run.lease_until = now() + LEASE
        return run.cancel_requested


def _take_ready(run_id: uuid.UUID, limit: int) -> tuple[list[int], bool]:
    """Steps to start now, and whether any are waiting. A stage starts when the one before has ended."""
    open_steps = (StepStatus.PENDING, StepStatus.RUNNING)
    with session_scope() as session:
        stage = session.scalar(
            select(func.min(WorkflowStep.stage)).where(
                WorkflowStep.run_id == run_id, WorkflowStep.status.in_(open_steps)
            )
        )
        if stage is None:
            return [], False
        ready = session.scalars(
            select(WorkflowStep)
            .where(
                WorkflowStep.run_id == run_id,
                WorkflowStep.stage == stage,
                WorkflowStep.status == StepStatus.PENDING,
                or_(WorkflowStep.not_before.is_(None), WorkflowStep.not_before <= now()),
            )
            .order_by(WorkflowStep.id)
            .limit(limit)
        ).all()
        for step in ready:
            step.status, step.started_at = StepStatus.RUNNING, now()
            step.attempts += 1
        return [step.id for step in ready], True


def _run_step(ctx: RunContext, step_id: int, retry_delay: Callable[[int], float]) -> str | None:
    """Does one step. Returns a message only when the whole run should stop."""
    with session_scope() as session:
        step = session.get_one(WorkflowStep, step_id)
        kind, subject, attempts = step.kind, step.subject, step.attempts
    last_try = attempts >= MAX_ATTEMPTS
    try:
        save = HANDLERS[kind](ctx, subject, last_try)
        with session_scope() as session:
            result = save(session)
            # The step may have saved something to work with although Claude did not answer.
            failure = result.pop("failure", None)
            step = session.get_one(WorkflowStep, step_id)
            step.status = StepStatus.FAILED if failure else StepStatus.SUCCEEDED
            step.result, step.error, step.finished_at = result, failure, now()
        return None
    except LlmFailure as failure:
        error, again, stop = failure.kind, False, failure.kind in FATAL
    except RetryLater as later:
        error, again, stop = str(later), not last_try, False
    except Exception as problem:
        # Only the type is stored. The message could contain review text or names.
        log.exception("Step %s failed", step_id)
        error, again, stop = type(problem).__name__, not last_try, False
    with session_scope() as session:
        step = session.get_one(WorkflowStep, step_id)
        step.error = error
        if again:
            step.status = StepStatus.PENDING
            step.not_before = now() + timedelta(seconds=retry_delay(attempts))
        else:
            step.status, step.finished_at = StepStatus.FAILED, now()
    return f"AI access failed ({error}). Check ANTHROPIC_API_KEY, then resume the run" if stop else None


def _end(run_id: uuid.UUID, error: str | None) -> RunStatus:
    with session_scope() as session:
        run = session.get_one(WorkflowRun, run_id)
        counts = dict(
            session.execute(
                select(WorkflowStep.status, func.count())
                .where(WorkflowStep.run_id == run_id, WorkflowStep.kind != "finish")
                .group_by(WorkflowStep.status)
            ).all()
        )
        run.error = error or _what_failed(session, run_id)
        if error:
            status = RunStatus.FAILED
        elif run.cancel_requested:
            status = RunStatus.CANCELLED
        elif not counts.get(StepStatus.FAILED):
            status = RunStatus.SUCCEEDED
        else:
            status = RunStatus.PARTIAL if counts.get(StepStatus.SUCCEEDED) else RunStatus.FAILED
        _close(session, run, status)
        return status


def _what_failed(session: Session, run_id: uuid.UUID) -> str | None:
    """What a person should know about the gaps in this run, in one sentence for each cause."""
    causes = session.execute(
        select(WorkflowStep.error, func.count())
        .where(WorkflowStep.run_id == run_id, WorkflowStep.status == StepStatus.FAILED)
        .group_by(WorkflowStep.error)
        .order_by(func.count().desc(), WorkflowStep.error)
    ).all()
    if not causes:
        return None
    found = [f"{count} {'step' if count == 1 else 'steps'} not finished: {_cause(error)}" for error, count in causes]
    return ". ".join([*found, "Resume the run to do only these steps again"])


def _cause(error: str) -> str:
    # Failures of the AI have a name in lower case. Anything else is the type of a Python error.
    return explain(error) if error.islower() else f"an unexpected error ({error})"


def _close(session: Session, run: WorkflowRun, status: RunStatus) -> None:
    session.execute(
        update(WorkflowStep)
        .where(WorkflowStep.run_id == run.id, WorkflowStep.status.in_([StepStatus.PENDING, StepStatus.RUNNING]))
        .values(status=StepStatus.CANCELLED)
    )
    run.status, run.finished_at, run.lease_until = status, now(), None


def work_forever(transport: Transport | None, idle_seconds: float = 2.0) -> None:
    """The worker process: wait for a run, do it, repeat."""
    log.info("Worker ready")
    while True:
        with session_scope() as session:
            run_id = claim_next(session)
        if run_id is None:
            time.sleep(idle_seconds)
            continue
        log.info("Run %s started", run_id)
        log.info("Run %s ended: %s", run_id, execute(run_id, transport))
