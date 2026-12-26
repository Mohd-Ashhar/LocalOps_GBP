"""What the AI cost, and what people did with its drafts. Every figure is worked out in SQL."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from localops.api.access import Access, Db
from localops.api.schemas import (
    CheckFailure,
    DecidedDraft,
    Escalations,
    Feedback,
    FeedbackRow,
    Share,
    UnitCost,
    Usage,
    UsageRow,
)
from localops.approvals import analytics
from localops.db.models import LlmCall
from localops.domain.enums import Role, Workflow, WorkItemType
from localops.settings import load_config

router = APIRouter(tags=["figures"])
Days = Annotated[int, Query(ge=1, le=365)]


# --- AI cost --------------------------------------------------------------------------------------

NO_CLIENT = Workflow.EVALUATION.value  # only our own evaluation runs without a client
GROUPS = {
    "client": func.coalesce(LlmCall.client_id, NO_CLIENT),
    "model": LlmCall.model,
    "task": LlmCall.task,
    "workflow": func.coalesce(LlmCall.workflow, "unknown"),
    "day": func.to_char(func.timezone("Asia/Kolkata", LlmCall.created_at), "YYYY-MM-DD"),
}
# Calls from before these were recorded say nothing either way, so they are left out of the rate.
KNOWN = LlmCall.sdk_retries.is_not(None)
WRITING = LlmCall.task.in_(["draft_reply", "write_posts"])
TOTALS = [
    func.count().label("calls"),
    func.count().filter(~LlmCall.success).label("failures"),
    func.count().filter(KNOWN).label("known"),
    func.count().filter(KNOWN, or_(LlmCall.sdk_retries > 0, LlmCall.attempt > 1)).label("retried"),
    func.count().filter(KNOWN, WRITING).label("writing"),
    func.count().filter(KNOWN, WRITING, LlmCall.is_rewrite).label("rewrites"),
    func.coalesce(func.sum(LlmCall.input_tokens + LlmCall.cache_write_tokens), 0).label("input_tokens"),
    func.coalesce(func.sum(LlmCall.output_tokens), 0).label("output_tokens"),
    func.coalesce(func.sum(LlmCall.cache_read_tokens), 0).label("cached_tokens"),
    func.coalesce(func.sum(LlmCall.estimated_cost_usd), 0).label("cost"),
    func.coalesce(func.round(func.avg(LlmCall.latency_ms)), 0).label("latency"),
    func.coalesce(func.percentile_cont(0.95).within_group(LlmCall.latency_ms), 0).label("slow"),
]


@router.get("/usage")
def usage(
    session: Db,
    access: Access,
    group_by: Literal["client", "model", "task", "workflow", "day"] = "task",
    client_id: str | None = None,
    run_id: uuid.UUID | None = None,
    days: Days = 30,
) -> Usage:
    clients, since = access.narrow(client_id), _since(days)
    whose = LlmCall.client_id.in_(clients)
    if access.user.role == Role.ADMIN and access.token is None and client_id is None:
        whose = or_(whose, LlmCall.client_id.is_(None))
    where = [whose, LlmCall.created_at > since]
    if run_id:
        where.append(LlmCall.run_id == run_id)
    total = session.execute(select(*TOTALS).where(*where)).one()
    group = GROUPS[group_by].label("key")
    rows = session.execute(select(group, *TOTALS).where(*where).group_by(group).order_by(group))

    spent = dict(
        session.execute(
            select(LlmCall.workflow, func.sum(LlmCall.estimated_cost_usd)).where(*where).group_by(LlmCall.workflow)
        ).all()
    )
    written = analytics.drafts_written(session, clients, since, run_id)
    replies = written.get(WorkItemType.REVIEW_REPLY, 0)
    posts = written.get(WorkItemType.POST, 0) + written.get(WorkItemType.HOURS_POST, 0)
    return Usage(
        group_by=group_by,
        rows=[_usage_row(row.key, row, total.cost) for row in rows],
        total=_usage_row("total", total, total.cost),
        unit_costs=[
            _unit_cost("reply", spent.get(Workflow.REPLIES, 0), replies),
            _unit_cost("post", spent.get(Workflow.POSTS, 0), posts),
        ],
        prices_checked=load_config("models")["prices_checked"],
        note="Estimated from token counts and our price list. The provider's invoice is the final figure.",
    )


def _usage_row(key: str, row: Any, all_cost: Any) -> UsageRow:
    return UsageRow(
        key=key,
        calls=row.calls,
        failed=_share(row.failures, row.calls),
        retried=_share(row.retried, row.known),
        rewritten=_share(row.rewrites, row.writing),
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cached_tokens=row.cached_tokens,
        cost_usd=float(row.cost),
        cost_share=round(float(row.cost / all_cost), 4) if all_cost else None,
        average_ms=int(row.latency),
        slow_ms=round(row.slow),
    )


def _unit_cost(what: str, cost: Any, written: int) -> UnitCost:
    return UnitCost(
        what=what, cost_usd=float(cost), written=written, each_usd=float(cost) / written if written else None
    )


def _share(count: int, of: int) -> Share:
    return Share(count=count, of=of, rate=round(count / of, 4) if of else None)


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


# --- What people did ------------------------------------------------------------------------------


@router.get("/feedback")
def feedback(session: Db, access: Access, client_id: str | None = None, days: Days = 30) -> Feedback:
    clients, since = access.narrow(client_id), _since(days)
    rows = [_feedback_row(row) for row in analytics.decisions(session, clients, since)]
    escalated = analytics.escalations(session, clients, since)
    return Feedback(
        written=sum(analytics.drafts_written(session, clients, since).values()),
        waiting=analytics.waiting(session, clients),
        accepted_unchecked=analytics.accepted_unchecked(session, clients, since),
        rows=[row for row in rows if row.key != "total"],
        total=rows[-1],  # the database always adds this one, even when nothing was decided
        drafts_with_problems=_share(*analytics.drafts_with_problems(session, clients, since)),
        failures=[CheckFailure.model_validate(row) for row in analytics.common_failures(session, clients, since, 8)],
        escalations=Escalations(
            **{name: getattr(escalated, name) for name in ("opened", "waiting", "approved", "rejected", "closed")},
            average_hours=_hours(escalated.average_seconds),
        ),
        edits=[DecidedDraft.model_validate(row) for row in analytics.latest(session, clients, since, True, 20)],
        rejections=[DecidedDraft.model_validate(row) for row in analytics.latest(session, clients, since, False, 20)],
    )


def _feedback_row(row: Any) -> FeedbackRow:
    return FeedbackRow(
        key=row.type or "total",
        decided=row.decided,
        approved=_share(row.approved, row.decided),
        rejected=_share(row.rejected, row.decided),
        edited=_share(row.edited, row.decided),
        unchanged=_share(row.unchanged, row.approved),
        intervened=_share(row.intervened, row.decided),
        average_edits=None if row.average_edits is None else round(float(row.average_edits), 2),
        average_hours_to_approval=_hours(row.average_seconds),
    )


def _hours(seconds: Any) -> float | None:
    return None if seconds is None else round(float(seconds) / 3600, 1)
