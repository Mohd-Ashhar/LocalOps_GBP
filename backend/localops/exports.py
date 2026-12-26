"""Builds the CSV deliverables from the latest finished run of each client."""

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import any_, literal, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from localops.db.models import (
    AdvisoryRow,
    AuditFinding,
    ListingScoreRow,
    LocationSummary,
    PlannedPost,
    PostExclusion,
    ReviewAnalysis,
    ReviewRow,
    WorkflowRun,
    WorkItem,
    WorkItemVersion,
)
from localops.domain.contracts import CONTRACTS, write_csv
from localops.domain.enums import CheckState, Decision, Part, RunStatus, Severity, WorkItemStatus, WorkItemType
from localops.reviews.reply import reason_for_csv

Rows = list[dict[str, Any]]


def latest_runs(session: Session, part: Part, client_ids: list[str]) -> list[uuid.UUID]:
    """The newest finished run of this part, for each client."""
    finished = [RunStatus.SUCCEEDED, RunStatus.PARTIAL]
    return list(
        session.scalars(
            select(WorkflowRun.id)
            .where(
                WorkflowRun.client_id.in_(client_ids),
                WorkflowRun.status.in_(finished),
                literal(part.value) == any_(WorkflowRun.parts),
            )
            .ext(distinct_on(WorkflowRun.client_id))
            .order_by(WorkflowRun.client_id, WorkflowRun.created_at.desc())
        )
    )


def _number(value: Any) -> str | None:
    """15.0 becomes 15, and 7.5 stays 7.5."""
    return None if value is None else f"{float(value):g}"


def _rows_of(session: Session, table: Any, runs: list[uuid.UUID], *order: Any) -> list[Any]:
    return list(session.scalars(select(table).where(table.run_id.in_(runs)).order_by(*order)))


def items_with_text(
    session: Session, client_ids: list[str], types: list[WorkItemType]
) -> dict[str, tuple[WorkItem, WorkItemVersion]]:
    """Each item with its current wording, by subject."""
    is_current = (WorkItemVersion.work_item_id == WorkItem.id) & (
        WorkItemVersion.version_no == WorkItem.current_version
    )
    found = session.execute(
        select(WorkItem, WorkItemVersion)
        .join(WorkItemVersion, is_current)
        .where(WorkItem.client_id.in_(client_ids), WorkItem.type.in_(types))
    )
    return {item.subject_key: (item, version) for item, version in found}


def build_exports(session: Session, client_ids: list[str]) -> dict[str, Rows]:
    """Files whose part has never been run are left out, so an empty file always means 'nothing found'."""
    files: dict[str, Rows] = {}
    if runs := latest_runs(session, Part.LISTINGS, client_ids):
        files |= _listing_files(session, runs)
    if runs := latest_runs(session, Part.REVIEWS, client_ids):
        files |= _review_files(session, runs, client_ids)
    if runs := latest_runs(session, Part.CONTENT, client_ids):
        files |= _content_files(session, runs, client_ids)
    listing_runs = latest_runs(session, Part.LISTINGS, client_ids)
    content_runs = latest_runs(session, Part.CONTENT, client_ids)
    if listing_runs or content_runs:
        # The newest listings run may not be the newest content run. Each kind of question comes from its own.
        rows = [
            a
            for a in _rows_of(session, AdvisoryRow, [*listing_runs, *content_runs], AdvisoryRow.id)
            if a.run_id in (listing_runs if a.part == Part.LISTINGS else content_runs)
        ]
        rows.sort(key=lambda a: (a.client_id, a.listing_id is None))
        files["audit_advisories.csv"] = [
            {
                "listing_id": a.listing_id,
                "location_id": a.location_id or f"all {a.client_id} locations",
                "topic": a.topic,
                "observation": a.observation,
                "question_for_client": a.question,
            }
            for a in rows
        ]
    return files


def _listing_files(session: Session, runs: list[uuid.UUID]) -> dict[str, Rows]:
    findings = _rows_of(session, AuditFinding, runs)
    findings.sort(key=lambda f: (list(Severity).index(Severity(f.severity)), f.location_id, f.issue_type))
    scores = _rows_of(session, ListingScoreRow, runs, ListingScoreRow.listing_id)
    components = CONTRACTS["listing_scores.csv"][6:]
    columns = CONTRACTS["listing_audit.csv"]
    return {
        "listing_audit.csv": [{column: getattr(f, column) for column in columns} for f in findings],
        "listing_scores.csv": [
            {
                "listing_id": s.listing_id,
                "location_id": s.location_id,
                "score": s.score,
                "points_earned": _number(s.earned),
                "points_applicable": _number(s.applicable),
                "capped_by": s.capped_by,
                **{name: _number(s.components.get(name)) for name in components},
            }
            for s in scores
        ],
        "accepted_differences.csv": [
            {
                "listing_id": s.listing_id,
                "field": item["field"],
                "listing_value": item["listing_value"],
                "official_value": item["official_value"],
                "why_accepted": item["reason"],
            }
            for s in scores
            for item in s.comparison
            if item["verdict"] == "equivalent"
        ],
    }


def _review_files(session: Session, runs: list[uuid.UUID], client_ids: list[str]) -> dict[str, Rows]:
    analyses = _rows_of(session, ReviewAnalysis, runs, ReviewAnalysis.review_id)
    replied = dict(session.execute(select(ReviewRow.review_id, ReviewRow.replied)).all())
    items = items_with_text(session, client_ids, [WorkItemType.REVIEW_REPLY])
    replies = []
    for a in analyses:
        if replied[a.review_id]:
            continue
        version = items[a.review_id][1] if a.review_id in items else None
        text, problems = (version.payload["text"], version.problems) if version else ("", [])
        if version and version.validation == CheckState.PENDING:
            problems = [{"message": "its check has not finished"}]
        reason = reason_for_csv(Decision(a.decision), a.reason, text, problems)
        replies.append({"review_id": a.review_id, "decision": a.decision, "draft_reply": text, "reason": reason})
    return {
        "review_replies.csv": replies,
        "review_decisions_all.csv": [
            {
                "review_id": a.review_id,
                "location_id": a.location_id,
                "decision": a.decision,
                "primary_theme": a.primary_theme,
                "intents": ", ".join(a.intents),
                "already_replied": "yes" if replied[a.review_id] else "no",
                "reason": a.reason,
            }
            for a in analyses
        ],
        "weekly_summary.csv": [s.data for s in _rows_of(session, LocationSummary, runs, LocationSummary.location_id)],
    }


def _content_files(session: Session, runs: list[uuid.UUID], client_ids: list[str]) -> dict[str, Rows]:
    items = items_with_text(session, client_ids, [WorkItemType.POST, WorkItemType.HOURS_POST])
    posts = []
    for post in _rows_of(session, PlannedPost, runs):
        item, version = items.get(f"{post.location_id}:{post.offer_id}:{post.post_date}", (None, None))
        if item is None or item.status == WorkItemStatus.REJECTED:
            continue
        posts.append(
            {
                "location_id": post.location_id,
                "post_date": version.payload["post_date"],
                "post_text": version.payload["text"],
                "cta": version.payload["cta"],
                "source_offer": post.offer_id,
            }
        )
    posts.sort(key=lambda p: (p["location_id"], p["post_date"], p["source_offer"]))
    exclusions = _rows_of(
        session, PostExclusion, runs, PostExclusion.client_id, PostExclusion.offer_id, PostExclusion.location_id
    )
    return {
        "post_plan.csv": posts,
        "post_exclusions.csv": [
            {column: getattr(e, column) for column in CONTRACTS["post_exclusions.csv"]} for e in exclusions
        ],
    }


def save_exports(session: Session, client_ids: list[str], folder: Path) -> dict[str, int]:
    return {name: write_csv(folder, name, rows) for name, rows in build_exports(session, client_ids).items()}
