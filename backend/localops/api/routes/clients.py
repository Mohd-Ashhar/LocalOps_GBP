from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import case, func, select

from localops.api.access import Access, Db
from localops.api.errors import not_found
from localops.api.routes.work_items import summary, with_details
from localops.api.schemas import ClientDetail, ClientOverview, LastRun, LocationOut, Overview
from localops.db.models import (
    ClientRow,
    ListingScoreRow,
    LlmCall,
    LocationRow,
    LocationSummary,
    WorkflowRun,
    WorkItem,
    WorkItemVersion,
)
from localops.domain.enums import OPEN_STATUSES, Part, Role, WorkItemStatus
from localops.exports import latest_runs
from localops.validation.text import brand_rules

router = APIRouter(tags=["clients"])
COST_WINDOW = timedelta(days=30)


@router.get("/overview")
def overview(session: Db, access: Access) -> Overview:
    ids = list(access.client_ids)
    is_open = WorkItem.status.in_(OPEN_STATUSES)
    has_problem = func.jsonb_array_length(WorkItemVersion.problems) > 0
    counts = {
        row.client_id: row
        for row in session.execute(
            select(
                WorkItem.client_id,
                func.count().filter(is_open).label("waiting"),
                func.count().filter(WorkItem.status == WorkItemStatus.ESCALATED).label("escalated"),
                func.count().filter(is_open, has_problem).label("with_problems"),
            )
            .join(
                WorkItemVersion,
                (WorkItemVersion.work_item_id == WorkItem.id)
                & (WorkItemVersion.version_no == WorkItem.current_version),
            )
            .where(WorkItem.client_id.in_(ids))
            .group_by(WorkItem.client_id)
        )
    }

    def per_client(query):
        return dict(session.execute(query).all())

    places = per_client(
        select(LocationRow.client_id, func.count())
        .where(LocationRow.client_id.in_(ids))
        .group_by(LocationRow.client_id)
    )
    scores = per_client(
        select(ListingScoreRow.client_id, func.round(func.avg(ListingScoreRow.score)))
        .where(ListingScoreRow.run_id.in_(latest_runs(session, Part.LISTINGS, ids)))
        .group_by(ListingScoreRow.client_id)
    )
    costs = per_client(
        select(LlmCall.client_id, func.sum(LlmCall.estimated_cost_usd))
        .where(LlmCall.client_id.in_(ids), LlmCall.created_at > datetime.now(UTC) - COST_WINDOW)
        .group_by(LlmCall.client_id)
    )
    clients = []
    for client in session.scalars(
        select(ClientRow).where(ClientRow.client_id.in_(ids)).order_by(ClientRow.client_name)
    ):
        key = client.client_id
        run = session.scalars(
            select(WorkflowRun).where(WorkflowRun.client_id == key).order_by(WorkflowRun.created_at.desc()).limit(1)
        ).one_or_none()
        row = counts.get(key)
        clients.append(
            ClientOverview(
                client_id=key,
                client_name=client.client_name,
                locations=places.get(key, 0),
                waiting=row.waiting if row else 0,
                escalated=row.escalated if row else 0,
                with_problems=row.with_problems if row else 0,
                average_score=scores.get(key),
                last_run=LastRun.model_validate(run) if run else None,
                ai_cost_usd=float(costs.get(key) or 0),
            )
        )
    escalated_first = case((WorkItem.status == WorkItemStatus.ESCALATED, 0), else_=1)
    attention = session.execute(
        with_details()
        .where(WorkItem.client_id.in_(ids), is_open, WorkItem.priority <= 2)
        .order_by(escalated_first, WorkItem.priority, WorkItem.location_id, WorkItem.subject_key)
        .limit(12)
    )
    statuses = per_client(
        select(WorkItem.status, func.count()).where(WorkItem.client_id.in_(ids)).group_by(WorkItem.status)
    )
    return Overview(
        clients=clients,
        attention=[summary(*row) for row in attention],
        waiting_by_type=per_client(
            select(WorkItem.type, func.count()).where(WorkItem.client_id.in_(ids), is_open).group_by(WorkItem.type)
        ),
        approved=statuses.get(WorkItemStatus.APPROVED, 0),
        published=statuses.get(WorkItemStatus.PUBLISHED_SIMULATED, 0),
    )


@router.get("/clients/{client_id}")
def read_client(session: Db, access: Access, client_id: str) -> ClientDetail:
    if not access.sees(client_id):
        raise not_found("This client")
    client = session.get_one(ClientRow, client_id)
    runs = latest_runs(session, Part.REVIEWS, [client_id])
    weekly = {
        row.location_id: row.data
        for row in session.scalars(select(LocationSummary).where(LocationSummary.run_id.in_(runs)))
    }
    places = session.scalars(
        select(LocationRow).where(LocationRow.client_id == client_id).order_by(LocationRow.location_id)
    )
    fields = ("location_id", "client_id", "name", "address", "phone", "website", "status", "hours", "categories")
    return ClientDetail(
        client_id=client.client_id,
        client_name=client.client_name,
        brand_voice=client.brand_voice,
        never_say=client.never_say,
        # Internal contact: people who only read reports do not need it.
        escalation_contact=client.escalation_contact if access.user.role != Role.VIEWER else None,
        rules=brand_rules(client_id),
        locations=[
            LocationOut(**{f: getattr(place, f) for f in fields}, summary=weekly.get(place.location_id))
            for place in places
        ],
    )
