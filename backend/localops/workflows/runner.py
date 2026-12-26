"""Runs the steps. PostgreSQL holds the queue, so a crashed run picks up where it stopped."""

import logging
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import any_, func, or_, select, update
from sqlalchemy.orm import Session

from localops import alerts, clock, logs
from localops.db.models import GoogleConnection, GoogleLocation, LlmCall, WorkflowRun, WorkflowStep
from localops.db.session import session_scope
from localops.domain.enums import ConnectionState, Mapping, Part, RunStatus, StepStatus
from localops.google import expiry
from localops.google.client import EXPLAINED, GoogleError, Trouble
from localops.llm.gateway import LlmFailure, Transport, explain
from localops.settings import get_settings, load_config
from localops.workflows.context import RunContext, load_context
from localops.workflows.google_steps import HANDLERS as GOOGLE_HANDLERS
from localops.workflows.google_steps import STOPS_THE_RUN
from localops.workflows.steps import FATAL, HANDLERS, RetryLater, add_steps, first_steps

LEASE = timedelta(minutes=2)
MAX_ATTEMPTS = 3
TIDY_EVERY = timedelta(hours=1)
ACTIVE = (RunStatus.QUEUED, RunStatus.RUNNING)
CRASHED = "crashed"  # the worker itself stopped, so there is no error to name


class RunRefused(Exception):
    """The run cannot start, with a reason a person can act on."""


class LeaseLost(Exception):
    """Another worker took over this run, for example because this computer was asleep."""


@dataclass(frozen=True)
class Claim:
    """The right to work on a run. A worker that takes the run over gets another owner ID."""

    run_id: uuid.UUID
    owner: uuid.UUID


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
    if Part.GOOGLE in parts:
        _refuse_without_google(session, client_id, parts)
    _refuse_if_busy(session, client_id)
    budget = budget_usd or Decimal(str(load_config("models")["run_budget_usd"]))
    run = WorkflowRun(client_id=client_id, as_of=as_of, parts=parts, requested_by=requested_by, budget_usd=budget)
    session.add(run)
    session.flush()
    logs.once_saved(session, "run_requested", run_id=run.id, client_id=client_id, parts=parts)
    return run


def _refuse_without_google(session: Session, client_id: str, parts: list[str]) -> None:
    if len(parts) > 1:
        # A run loads its data once, at the start, so the other parts would not see what this one reads.
        raise RunRefused("Read from Google first, then start the other parts")
    row = session.get(GoogleConnection, client_id)
    if row is None or row.mode != get_settings().google_mode or row.state != ConnectionState.CONNECTED:
        raise RunRefused("Connect this client to Google first")


def _lock_client(session: Session, client_id: str) -> None:
    """Until this transaction ends, nobody else can start a run for this client."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"run:{client_id}"))))


def _refuse_if_busy(session: Session, client_id: str) -> None:
    _lock_client(session, client_id)
    busy = select(WorkflowRun.id).where(WorkflowRun.client_id == client_id, WorkflowRun.status.in_(ACTIVE))
    if session.scalar(busy.limit(1)):
        raise RunRefused(f"A run for {client_id} is already in progress")


def claim_next(session: Session) -> Claim | None:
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


def claim(run: WorkflowRun) -> Claim:
    run.status = RunStatus.RUNNING
    run.lease_until, run.lease_owner = now() + LEASE, uuid.uuid4()
    run.started_at = run.started_at or now()
    return Claim(run.id, run.lease_owner)


@contextmanager
def _as_owner(mine: Claim) -> Iterator[tuple[Session, WorkflowRun]]:
    """Every save goes through here, one at a time. A worker that was replaced finds out and saves nothing."""
    with session_scope() as session:
        run = session.get_one(WorkflowRun, mine.run_id, with_for_update=True)
        if run.lease_owner != mine.owner:
            raise LeaseLost
        yield session, run


def request_cancel(session: Session, run: WorkflowRun) -> None:
    if run.status not in ACTIVE:
        raise RunRefused("Only a waiting or running run can be cancelled")
    run.cancel_requested = True
    logs.once_saved(session, "run_cancel_requested", run_id=run.id, client_id=run.client_id)
    if run.status == RunStatus.QUEUED:
        _close(session, run, RunStatus.CANCELLED)


def stop_runs(session: Session, client_id: str) -> None:
    """Ends every run of this client at once, for when its Google data goes away. Their workers save nothing more."""
    _lock_client(session, client_id)
    active = select(WorkflowRun).where(WorkflowRun.client_id == client_id, WorkflowRun.status.in_(ACTIVE))
    # This lock stops the workers. It is the weaker kind, so rows that only refer to a run can still be written.
    for run in session.scalars(active.with_for_update(key_share=True)).all():
        run.error = "Stopped, because an admin changed what this client uses from Google"
        _close(session, run, RunStatus.CANCELLED)


def resume(session: Session, run: WorkflowRun) -> None:
    """Runs only the steps that did not succeed."""
    if run.status not in (RunStatus.CANCELLED, RunStatus.FAILED, RunStatus.PARTIAL):
        raise RunRefused("Only a cancelled, failed or partly finished run can be resumed")
    _refuse_if_busy(session, run.client_id)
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
    run.status, run.cancel_requested, run.error = RunStatus.QUEUED, False, None
    run.started_at = run.finished_at = None  # the time it waited for someone to resume it is not working time
    logs.once_saved(session, "run_resumed", run_id=run.id, client_id=run.client_id, retries=len(left))


def execute(
    mine: Claim,
    transport: Transport | None,
    retry_delay: Callable[[int], float] = lambda attempt: 5.0 * 3 ** (attempt - 1),
) -> RunStatus:
    """Works through a claimed run, stage by stage, with several AI steps at a time."""
    try:
        with logs.about(run_id=mine.run_id):
            return _work(mine, transport, retry_delay)
    except LeaseLost:
        logs.event("run_taken_over", logging.WARNING, run_id=mine.run_id)
        with session_scope() as session:
            return RunStatus(session.get_one(WorkflowRun, mine.run_id).status)


def _work(mine: Claim, transport: Transport | None, retry_delay: Callable[[int], float]) -> RunStatus:
    try:
        ctx = load_context(mine.run_id, transport)
        _prepare(ctx, mine)
        logs.event("run_started", client_id=ctx.client.client_id)
    except LeaseLost:
        raise
    except Exception as error:
        logs.unexpected("run_could_not_start", error)
        return _end(mine, f"Could not start: {type(error).__name__}")

    workers = load_config("models")["concurrency"]
    in_flight: set[Future[str | None]] = set()
    fatal: str | None = None
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="step") as pool:
        while True:
            stop = _renew_lease(mine) or fatal is not None
            ready, waiting = ([], False) if stop else _take_ready(mine, workers - len(in_flight))
            # Each thread gets a copy of the context, so its events name the run.
            in_flight |= {
                pool.submit(copy_context().run, _run_step, ctx, mine, step_id, retry_delay) for step_id in ready
            }
            if not in_flight:
                if not waiting:
                    break
                time.sleep(0.2)
                continue
            done, in_flight = wait(in_flight, timeout=5, return_when=FIRST_COMPLETED)
            fatal = next((result for future in done if (result := future.result())), fatal)
    return _end(mine, fatal)


def _prepare(ctx: RunContext, mine: Claim) -> None:
    with _as_owner(mine) as (session, _):
        # Steps left 'running' belong to a worker that died. They saved nothing, so they start again,
        # unless this is the third time. One bad step must not hold up its client for ever.
        left = [WorkflowStep.run_id == ctx.run_id, WorkflowStep.status == StepStatus.RUNNING]
        session.execute(
            update(WorkflowStep)
            .where(*left, WorkflowStep.attempts >= MAX_ATTEMPTS)
            .values(status=StepStatus.FAILED, error=CRASHED, finished_at=now())
        )
        session.execute(update(WorkflowStep).where(*left).values(status=StepStatus.PENDING))
        if not session.scalar(select(WorkflowStep.id).where(WorkflowStep.run_id == ctx.run_id).limit(1)):
            add_steps(session, ctx, first_steps(ctx))


def _renew_lease(mine: Claim) -> bool:
    """Returns True when someone asked for the run to stop."""
    with _as_owner(mine) as (_, run):
        run.lease_until = now() + LEASE
        return run.cancel_requested


def _take_ready(mine: Claim, limit: int) -> tuple[list[int], bool]:
    """Steps to start now, and whether any are waiting. A stage starts when the one before has ended."""
    open_steps = (StepStatus.PENDING, StepStatus.RUNNING)
    with _as_owner(mine) as (session, _):
        stage = session.scalar(
            select(func.min(WorkflowStep.stage)).where(
                WorkflowStep.run_id == mine.run_id, WorkflowStep.status.in_(open_steps)
            )
        )
        if stage is None:
            return [], False
        ready = session.scalars(
            select(WorkflowStep)
            .where(
                WorkflowStep.run_id == mine.run_id,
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


def _run_step(ctx: RunContext, mine: Claim, step_id: int, retry_delay: Callable[[int], float]) -> str | None:
    """Does one step. Returns a message only when the whole run should stop."""
    with session_scope() as session:
        step = session.get_one(WorkflowStep, step_id)
        kind, subject, attempts = step.kind, step.subject, step.attempts
    last_try, started = attempts >= MAX_ATTEMPTS, time.monotonic()
    step_is = {"step_id": step_id, "kind": kind, "attempt": attempts}
    logs.event("step_started", **step_is)
    try:
        save = (HANDLERS | GOOGLE_HANDLERS)[kind](ctx, subject, last_try)
        with _as_owner(mine) as (session, _):
            result = save(session)
            # The step may have saved something to work with although Claude did not answer.
            failure = result.pop("failure", None)
            step = session.get_one(WorkflowStep, step_id)
            step.status = StepStatus.FAILED if failure else StepStatus.SUCCEEDED
            step.result, step.error, step.finished_at = result, failure, now()
            _report_step(session, step, started, step_is)
        return None
    except LeaseLost:
        raise
    except LlmFailure as failure:
        error, again, stop = failure.kind, False, failure.kind in FATAL
    except GoogleError as refused:
        error, stop = refused.trouble.value, refused.trouble in STOPS_THE_RUN
        again = refused.trouble is Trouble.BUSY and not last_try
    except RetryLater as later:
        error, again, stop = str(later), not last_try, False
    except Exception as problem:
        # Only the type is stored. The message could contain review text or names.
        logs.unexpected("step_error", problem, **step_is)
        error, again, stop = type(problem).__name__, not last_try, False
    with _as_owner(mine) as (session, _):
        step = session.get_one(WorkflowStep, step_id)
        step.error = error
        if again:
            step.status = StepStatus.PENDING
            step.not_before = now() + timedelta(seconds=retry_delay(attempts))
        else:
            step.status, step.finished_at = StepStatus.FAILED, now()
        _report_step(session, step, started, step_is)
    if not stop:
        return None
    if error in EXPLAINED:
        return f"{EXPLAINED[Trouble(error)]}. Then resume the run"
    return f"AI access failed ({error}). Check ANTHROPIC_API_KEY, then resume the run"


def _report_step(session: Session, step: WorkflowStep, started: float, step_is: dict[str, Any]) -> None:
    again = step.status == StepStatus.PENDING
    name, level = ("step_retry", logging.WARNING) if again else ("step_ended", logging.INFO)
    if step.status == StepStatus.FAILED:
        level = logging.WARNING
    logs.once_saved(session, name, level, status=step.status, error=step.error, ms=logs.since(started), **step_is)


def _end(mine: Claim, error: str | None) -> RunStatus:
    with _as_owner(mine) as (session, run):
        counts = dict(
            session.execute(
                select(WorkflowStep.status, func.count())
                .where(WorkflowStep.run_id == run.id, WorkflowStep.kind != "finish")
                .group_by(WorkflowStep.status)
            ).all()
        )
        run.error = error or _what_failed(session, run.id)
        if error:
            status = RunStatus.FAILED
        elif run.cancel_requested:
            status = RunStatus.CANCELLED
        elif not counts.get(StepStatus.FAILED):
            status = RunStatus.SUCCEEDED
        else:
            status = RunStatus.PARTIAL if counts.get(StepStatus.SUCCEEDED) else RunStatus.FAILED
        _close(session, run, status)
        alerts.after_run(session, run)
        spent = session.scalar(select(func.sum(LlmCall.estimated_cost_usd)).where(LlmCall.run_id == run.id))
        level = logging.INFO if status == RunStatus.SUCCEEDED else logging.WARNING
        took = round(1000 * (run.finished_at - run.started_at).total_seconds())
        logs.once_saved(
            session, "run_ended", level, client_id=run.client_id, status=status, ms=took, cost_usd=float(spent or 0)
        )
        if Part.GOOGLE in run.parts and status in (RunStatus.SUCCEEDED, RunStatus.PARTIAL):
            _audit_what_was_read(session, run)
        return status


def _audit_what_was_read(session: Session, run: WorkflowRun) -> None:
    """Compares the new listings with the client's records at once. This uses no AI, so it costs nothing."""
    read = select(GoogleLocation.id).where(
        GoogleLocation.client_id == run.client_id, GoogleLocation.mapping == Mapping.CONFIRMED
    )
    if session.scalar(read.limit(1)):
        session.flush()  # this run has to be over before the next one may start
        create_run(session, run.client_id, run.as_of, [Part.LISTINGS], run.requested_by)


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
    if error in EXPLAINED:
        return EXPLAINED[Trouble(error)]
    if error == CRASHED:
        return "the worker stopped every time it tried"
    # Failures of the AI have a name in lower case. Anything else is the type of a Python error.
    return explain(error) if error.islower() else f"an unexpected error ({error})"


def _close(session: Session, run: WorkflowRun, status: RunStatus) -> None:
    session.execute(
        update(WorkflowStep)
        .where(WorkflowStep.run_id == run.id, WorkflowStep.status.in_([StepStatus.PENDING, StepStatus.RUNNING]))
        .values(status=StepStatus.CANCELLED)
    )
    run.status, run.finished_at, run.lease_until, run.lease_owner = status, now(), None, None


def tidy_up() -> None:
    """What the worker does by itself once an hour, whether or not Google is switched on."""
    try:
        with session_scope() as session:
            expiry.clear_old(session)
        with session_scope() as session:
            read_again(session)
    except Exception as error:  # the runs must go on, and an hour later there is another chance
        logs.unexpected("tidy_up_failed", error)


def read_again(session: Session) -> list[str]:
    """Reads every client from Google again whose last reading is a day old. The first reading is up to a person."""
    limit = clock.now() - timedelta(hours=load_config("google")["read_every_hours"])
    last = select(func.max(WorkflowRun.created_at)).where(
        WorkflowRun.client_id == GoogleConnection.client_id, Part.GOOGLE.value == any_(WorkflowRun.parts)
    )
    due = select(GoogleConnection.client_id).where(last.scalar_subquery() < limit)
    started = []
    for client_id in session.scalars(due.order_by(GoogleConnection.client_id)).all():
        try:
            create_run(session, client_id, clock.today(), [Part.GOOGLE])
            started.append(client_id)
        except RunRefused:  # it is busy, or the connection has to be renewed first
            continue
    return started


def work_forever(transport: Transport | None, idle_seconds: float = 2.0) -> None:
    """The worker process: wait for a run, do it, repeat."""
    logs.event("worker_ready")
    tidy_at = time.monotonic()
    while True:
        if time.monotonic() >= tidy_at:
            tidy_up()
            tidy_at = time.monotonic() + TIDY_EVERY.total_seconds()
        with session_scope() as session:
            mine = claim_next(session)
        if mine is None:
            time.sleep(idle_seconds)
            continue
        execute(mine, transport)
