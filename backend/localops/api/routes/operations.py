"""Runs, AI cost, evaluation, exports and settings."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from localops.api.access import Access, Admin, Db, Editor, Scope, record
from localops.api.errors import ApiError, not_found
from localops.api.schemas import (
    EvaluationDetail,
    EvaluationOut,
    EvaluationResult,
    RunDetail,
    RunIn,
    RunOut,
    SettingsOut,
    StepOut,
    SystemStatus,
    Usage,
    UsageRow,
    UserOut,
)
from localops.db.models import EvalResult, EvalRun, LlmCall, User, UserClient, WorkflowRun, WorkflowStep
from localops.domain.contracts import CONTRACTS
from localops.domain.enums import Part, StepStatus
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
        requested_by=user.name if user else "Command line",
        steps_done=steps.get(StepStatus.SUCCEEDED, 0),
        steps_failed=steps.get(StepStatus.FAILED, 0),
        steps_total=sum(steps.values()),
        ai_calls=calls,
        ai_cost_usd=float(cost),
    )


def _get_run(session: Session, access: Scope, run_id: uuid.UUID, lock: bool = False) -> WorkflowRun:
    run = session.get(WorkflowRun, run_id, with_for_update=lock)
    if run is None or not access.sees(run.client_id):
        raise not_found("This run")
    return run


def _need_ai(parts: list[str]) -> None:
    if set(parts) != {Part.LISTINGS.value} and not ai_is_ready():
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
    return RunDetail(run=_run_out(session, run), steps=[StepOut.model_validate(step) for step in steps])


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


# --- AI cost --------------------------------------------------------------------------------------

GROUPS = {
    "client": LlmCall.client_id,
    "model": LlmCall.model,
    "task": LlmCall.task,
    "day": func.to_char(func.timezone("Asia/Kolkata", LlmCall.created_at), "YYYY-MM-DD"),
}


@router.get("/usage")
def usage(
    session: Db,
    access: Access,
    group_by: Literal["client", "model", "task", "day"] = "task",
    client_id: str | None = None,
    run_id: uuid.UUID | None = None,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> Usage:
    where = [
        LlmCall.client_id.in_(access.narrow(client_id)),
        LlmCall.created_at > datetime.now(UTC) - timedelta(days=days),
    ]
    if run_id:
        where.append(LlmCall.run_id == run_id)
    totals = [
        func.count(),
        func.count().filter(~LlmCall.success),
        func.coalesce(func.sum(LlmCall.input_tokens + LlmCall.cache_write_tokens), 0),
        func.coalesce(func.sum(LlmCall.output_tokens), 0),
        func.coalesce(func.sum(LlmCall.cache_read_tokens), 0),
        func.coalesce(func.sum(LlmCall.estimated_cost_usd), 0),
        func.coalesce(func.round(func.avg(LlmCall.latency_ms)), 0),
    ]
    group = GROUPS[group_by]
    rows = session.execute(select(group, *totals).where(*where).group_by(group).order_by(group)).all()
    return Usage(
        group_by=group_by,
        rows=[_usage_row(row) for row in rows],
        total=_usage_row(("total", *session.execute(select(*totals).where(*where)).one())),
        prices_checked=load_config("models")["prices_checked"],
        note="Estimated from token counts and our price list. The provider's invoice is the final figure.",
    )


def _usage_row(row) -> UsageRow:
    key, calls, failures, tokens_in, tokens_out, cached, cost, latency = row
    return UsageRow(
        key=str(key),
        calls=calls,
        failures=failures,
        input_tokens=tokens_in,
        output_tokens=tokens_out,
        cached_tokens=cached,
        cost_usd=float(cost),
        average_ms=int(latency),
    )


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
    )
    return EvaluationDetail(
        evaluation=EvaluationOut.model_validate(row), results=[EvaluationResult.model_validate(r) for r in results]
    )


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
    names = ("models", "scoring", "matching", "review_policy", "brands", "content", "evaluation")
    return SettingsOut(
        ai_configured=ai_is_ready(),
        users=[
            UserOut(
                name=user.name,
                email=user.email,
                role=user.role,
                clients=list(access.client_ids) if user.role == "admin" else sorted(clients.get(user.id, [])),
            )
            for user in users
        ],
        config={name: load_config(name) for name in names},
    )
