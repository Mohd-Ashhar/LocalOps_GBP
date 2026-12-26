"""Runs, evaluation, exports and settings."""

import csv
import io
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, aliased

from localops import alerts
from localops.api import tokens
from localops.api.access import Access, Admin, Db, Editor, Scope
from localops.api.accounts import open_sessions
from localops.api.audit import record
from localops.api.errors import ApiError, not_found
from localops.api.schemas import (
    AlertsOut,
    ChangedPrediction,
    EvaluationDetail,
    EvaluationOut,
    EvaluationResult,
    RunDetail,
    RunIn,
    RunOut,
    SettingsOut,
    StepOut,
    StepTime,
    SystemStatus,
    UserOut,
)
from localops.db.models import (
    EscalationAlert,
    EvalResult,
    EvalRun,
    LlmCall,
    User,
    UserClient,
    WorkflowRun,
    WorkflowStep,
)
from localops.domain.contracts import CONTRACTS
from localops.domain.enums import AlertState, Decision, Part, StepStatus
from localops.evaluation.metrics import Scored, classification_metrics
from localops.exports import build_exports
from localops.settings import load_config
from localops.workflows.runner import ai_is_ready, create_run, request_cancel, resume

router = APIRouter(tags=["operations"])


# --- Runs -----------------------------------------------------------------------------------------


def _run_out(session: Session, run: WorkflowRun) -> RunOut:
    steps = dict(
        session.execute(
            select(WorkflowStep.status, func.count())
            .where(WorkflowStep.run_id == run.id)
            .group_by(WorkflowStep.status)
        ).all()
    )
    calls, cost = session.execute(
        select(func.count(), func.coalesce(func.sum(LlmCall.estimated_cost_usd), 0)).where(LlmCall.run_id == run.id)
    ).one()
    user = session.get(User, run.requested_by) if run.requested_by else None
    columns = ("id", "client_id", "as_of", "parts", "status", "error", "created_at", "started_at", "finished_at")
    return RunOut(
        **{column: getattr(run, column) for column in columns},
        seconds=(run.finished_at - run.started_at).total_seconds() if run.started_at and run.finished_at else None,
        requested_by=user.name if user else "No person",
        steps_done=steps.get(StepStatus.SUCCEEDED, 0),
        steps_failed=steps.get(StepStatus.FAILED, 0),
        steps_total=sum(steps.values()),
        ai_calls=calls,
        ai_cost_usd=float(cost),
    )


def _get_run(session: Session, access: Scope, run_id: uuid.UUID, lock: bool = False) -> WorkflowRun:
    run = session.get(WorkflowRun, run_id, with_for_update=lock)
    if run is None:
        raise not_found("This run")
    access.require(run.client_id, "This run")
    return run


def _need_ai(parts: list[str]) -> None:
    if any(Part(part).needs_ai for part in parts) and not ai_is_ready():
        raise ApiError(
            409, "ai_not_configured", "Reviews and content need a Claude API key. The listing audit runs without one"
        )


@router.get("/runs")
def list_runs(
    session: Db, access: Access, client_id: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 25
) -> list[RunOut]:
    runs = session.scalars(
        select(WorkflowRun)
        .where(WorkflowRun.client_id.in_(access.narrow(client_id)))
        .order_by(WorkflowRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_run_out(session, run) for run in runs]


@router.post("/runs", status_code=201)
def start_run(session: Db, access: Editor, body: RunIn, request: Request) -> RunOut:
    access.narrow(body.client_id)
    _need_ai(body.parts)
    run = create_run(session, body.client_id, body.as_of, body.parts, requested_by=access.user.id)
    record(session, request, "run_started", access.user, body.client_id, run=str(run.id), parts=run.parts)
    session.flush()
    session.refresh(run)
    return _run_out(session, run)


@router.get("/runs/{run_id}")
def read_run(session: Db, access: Access, run_id: uuid.UUID) -> RunDetail:
    run = _get_run(session, access, run_id)
    steps = session.scalars(
        select(WorkflowStep).where(WorkflowStep.run_id == run_id).order_by(WorkflowStep.stage, WorkflowStep.id)
    )
    seconds = func.extract("epoch", WorkflowStep.finished_at - WorkflowStep.started_at)
    times = session.execute(
        select(
            WorkflowStep.kind,
            func.round(func.avg(seconds), 2).label("average_seconds"),
            func.round(func.max(seconds), 2).label("slowest_seconds"),
        )
        .where(WorkflowStep.run_id == run_id, seconds.is_not(None))
        .group_by(WorkflowStep.kind)
    )
    return RunDetail(
        run=_run_out(session, run),
        steps=[StepOut.model_validate(step) for step in steps],
        times=[StepTime.model_validate(row) for row in times],
    )


@router.post("/runs/{run_id}/cancel")
def cancel_run(session: Db, access: Editor, run_id: uuid.UUID, request: Request) -> RunOut:
    run = _get_run(session, access, run_id, lock=True)
    request_cancel(session, run)
    record(session, request, "run_cancelled", access.user, run.client_id, run=str(run.id))
    session.flush()
    return _run_out(session, run)


@router.post("/runs/{run_id}/resume")
def resume_run(session: Db, access: Editor, run_id: uuid.UUID, request: Request) -> RunOut:
    run = _get_run(session, access, run_id, lock=True)
    _need_ai(run.parts)
    resume(session, run)
    record(session, request, "run_resumed", access.user, run.client_id, run=str(run.id))
    session.flush()
    return _run_out(session, run)


# --- Evaluation, exports, settings ----------------------------------------------------------------


@router.get("/evaluations")
def evaluations(session: Db, access: Admin) -> list[EvaluationOut]:
    """Admin only, because results quote reviews from every client."""
    rows = session.scalars(select(EvalRun).order_by(EvalRun.created_at.desc()).limit(50))
    return [EvaluationOut.model_validate(row) for row in rows]


@router.get("/evaluations/{evaluation_id}")
def read_evaluation(session: Db, access: Admin, evaluation_id: uuid.UUID) -> EvaluationDetail:
    row = session.get(EvalRun, evaluation_id)
    if row is None:
        raise not_found("This evaluation")
    results = session.scalars(
        select(EvalResult)
        .where(EvalResult.eval_run_id == evaluation_id)
        .order_by(EvalResult.correct, EvalResult.item_id)
    ).all()
    evaluation = EvaluationOut.model_validate(row)
    if results and "confusion" in row.metrics:
        # Runs from before a figure existed still show it: it is counted again from their saved predictions.
        evaluation.metrics = row.metrics | classification_metrics(
            [Scored(r.item_id, Decision(r.expected), Decision(r.actual), r.weight) for r in results]
        )
    earlier = select(EvalRun).where(EvalRun.suite == row.suite, EvalRun.created_at < row.created_at)
    previous = session.scalar(earlier.order_by(EvalRun.created_at.desc()).limit(1))
    return EvaluationDetail(
        evaluation=evaluation,
        results=[EvaluationResult.model_validate(r) for r in results],
        previous=EvaluationOut.model_validate(previous) if previous else None,
        changes=_changed_predictions(session, previous, row) if previous else [],
    )


def _changed_predictions(session: Session, before: EvalRun, after: EvalRun) -> list[ChangedPrediction]:
    old, new = aliased(EvalResult), aliased(EvalResult)
    rows = session.execute(
        select(new.item_id, new.expected, old.actual.label("before"), new.actual.label("after"))
        .join(old, and_(old.item_id == new.item_id, old.eval_run_id == before.id))
        .where(new.eval_run_id == after.id, new.actual != old.actual)
        .order_by(new.item_id)
    )
    return [ChangedPrediction.model_validate(row) for row in rows]


@router.get("/exports/{filename}")
def export(session: Db, access: Access, filename: str, request: Request, client_id: str | None = None) -> Response:
    ids = access.narrow(client_id)
    if filename not in CONTRACTS:
        raise not_found("This file")
    rows = build_exports(session, ids).get(filename)
    if rows is None:
        raise ApiError(404, "nothing_to_export", "Nothing has been run for this file yet")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CONTRACTS[filename], lineterminator="\n")
    writer.writeheader()
    writer.writerows([{key: _safe_cell(value) for key, value in row.items()} for row in rows])
    record(session, request, "export", access.user, client_id, file=filename, rows=len(rows))
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    # The byte order mark makes Excel read the text as UTF-8.
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


def _safe_cell(value: object) -> object:
    """Review text is written by strangers. A leading '=' could run as a formula when opened in Excel."""
    if value is None:
        return ""
    is_phone = isinstance(value, str) and value.startswith("+") and value[1:].replace(" ", "").isdigit()
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") and not is_phone:
        return "'" + value
    return value


@router.get("/system")
def system(access: Access) -> SystemStatus:
    return SystemStatus(ai_configured=ai_is_ready(), exports=list(CONTRACTS))


@router.get("/settings")
def settings(session: Db, access: Admin) -> SettingsOut:
    """Read-only. Rules live in YAML files in the repository, so every change is reviewed."""
    clients: dict[uuid.UUID, list[str]] = {}
    for user_id, client_id in session.execute(select(UserClient.user_id, UserClient.client_id)):
        clients.setdefault(user_id, []).append(client_id)
    users = session.scalars(select(User).order_by(User.role, User.name))
    sessions, assistants = open_sessions(session), tokens.count_open(session)
    names = ("models", "scoring", "matching", "review_policy", "brands", "content", "evaluation")
    latest = select(EscalationAlert.problem).order_by(EscalationAlert.created_at.desc()).limit(1)
    waiting = select(func.count()).where(EscalationAlert.state == AlertState.WAITING)
    return SettingsOut(
        ai_configured=ai_is_ready(),
        alerts=AlertsOut(
            to=alerts.recipients(),
            last_sent_at=session.scalar(select(func.max(EscalationAlert.sent_at))),
            waiting=session.scalar(waiting) or 0,
            problem=session.scalar(latest),
        ),
        users=[
            UserOut(
                id=user.id,
                name=user.name,
                email=user.email,
                role=user.role,
                clients=list(access.client_ids) if user.role == "admin" else sorted(clients.get(user.id, [])),
                open_sessions=sessions.get(user.id, 0),
                open_tokens=assistants.get(user.id, 0),
            )
            for user in users
        ],
        config={name: load_config(name) for name in names},
    )
