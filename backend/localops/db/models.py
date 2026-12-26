"""Application database. The Passionfruit source database is never written to."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from localops.domain.enums import (
    AlertState,
    CheckState,
    ConfirmationState,
    ConnectionState,
    DataSource,
    Decision,
    EvalStage,
    IssueType,
    Mapping,
    MatchOutcome,
    PublishState,
    RiskLevel,
    Role,
    RunStatus,
    Severity,
    StepStatus,
    Workflow,
    WorkItemStatus,
    WorkItemType,
)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        str: Text,
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        dict[str, str]: JSONB,
        list[str]: ARRAY(Text),
        list[Any]: JSONB,
    }


def one_of(column: str, enum: type) -> CheckConstraint:
    values = ", ".join(f"'{member.value}'" for member in enum)
    return CheckConstraint(f"{column} IN ({values})", name=f"{column}_valid")


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


# --- Access ---------------------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    __table_args__ = (one_of("role", Role),)

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = created()


class UserClient(Base):
    """Which clients a CSM or viewer may see. Admins see all clients."""

    __tablename__ = "user_clients"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), primary_key=True)


class UserSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = created()
    last_seen_at: Mapped[datetime] = created()
    revoked_at: Mapped[datetime | None]
    device_hash: Mapped[str | None]  # recognises a browser this person has used before


class AccessToken(Base):
    """Lets an AI assistant work for one person through the MCP server. Only the digest is stored."""

    __tablename__ = "access_tokens"
    __table_args__ = (
        CheckConstraint("permissions <@ ARRAY['read', 'draft', 'decide']", name="permissions_valid"),
        CheckConstraint("cardinality(client_ids) > 0", name="for_a_client"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    client_ids: Mapped[list[str]]
    permissions: Mapped[list[str]]
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
    # For the limit on calls: how many since when.
    minute_from: Mapped[datetime] = created()
    calls: Mapped[int] = mapped_column(default=0, server_default=text("0"))


class ToolCall(Base):
    """One thing an AI assistant asked for. It never holds what was said, only the IDs. Nothing changes it later."""

    __tablename__ = "tool_calls"
    __table_args__ = (Index(None, "token_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[datetime] = created()
    token_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("access_tokens.id"))
    kind: Mapped[str]  # tools/call, resources/read or prompts/get
    name: Mapped[str]
    about: Mapped[dict[str, Any]] = mapped_column(default=dict)
    problem: Mapped[str | None]  # empty when it worked
    ms: Mapped[int]


# --- Source snapshot ------------------------------------------------------------------------------


class IngestRun(Base):
    __tablename__ = "ingest_runs"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    started_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None]
    rows_read: Mapped[dict[str, Any]] = mapped_column(default=dict)
    rows_changed: Mapped[dict[str, Any]] = mapped_column(default=dict)
    set_aside: Mapped[list[Any]] = mapped_column(JSONB, server_default="[]")  # rows nobody could use, and why


class SnapshotMixin:
    content_hash: Mapped[str]
    ingested_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ClientRow(SnapshotMixin, Base):
    __tablename__ = "clients"
    __table_args__ = (one_of("data_source", DataSource),)

    client_id: Mapped[str] = mapped_column(primary_key=True)
    client_name: Mapped[str]
    brand_voice: Mapped[str]
    never_say: Mapped[list[str]]
    escalation_contact: Mapped[str]
    data_source: Mapped[str] = mapped_column(default=DataSource.IMPORT, server_default=text("'import'"))
    # Added by hand with `localops add-client`. The Passionfruit database does not know this client.
    is_local: Mapped[bool] = mapped_column(default=False, server_default=text("false"))


class LocationRow(SnapshotMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (UniqueConstraint("client_id", "location_id"),)

    location_id: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    name: Mapped[str]
    address: Mapped[str]
    phone: Mapped[str]
    hours: Mapped[dict[str, str]]
    categories: Mapped[list[str]]
    website: Mapped[str]
    status: Mapped[str]  # open, closed or temporarily_closed. Any other word is the client's own, and is asked about


class FromGoogleMixin:
    """For rows that were read from Google and not imported. Google allows us to keep the content for 30 days."""

    synced_at: Mapped[datetime | None]  # when Google last confirmed this content. Empty for imported rows
    gone_at: Mapped[datetime | None]  # no longer on Google


class ListingRow(SnapshotMixin, FromGoogleMixin, Base):
    """As on Google. There is no location or client here: matching has to work that out.

    A listing that was read from Google does say whose it is, through `google_location_id`.
    """

    __tablename__ = "listings"

    listing_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    address: Mapped[str]
    phone: Mapped[str]
    hours: Mapped[dict[str, str]]
    holiday_hours: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))
    categories: Mapped[list[str]]
    website: Mapped[str]
    photo_count: Mapped[int]
    last_photo_date: Mapped[date | None] = mapped_column(Date)
    verified: Mapped[bool]
    open_status: Mapped[str | None]
    cleared_at: Mapped[datetime | None]  # the content was deleted here, and only the IDs are left
    google_location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("google_locations.id"), unique=True)


class ReviewRow(SnapshotMixin, FromGoogleMixin, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        Index(None, "listing_id", "posted_at"),
    )

    review_id: Mapped[str] = mapped_column(primary_key=True)
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.listing_id"))
    rating: Mapped[int]
    text: Mapped[str]
    author: Mapped[str]
    posted_at: Mapped[datetime]
    replied: Mapped[bool]
    google_name: Mapped[str | None] = mapped_column(unique=True)  # locations/2/reviews/3
    changed_at: Mapped[datetime | None]  # when the reviewer last changed it, according to Google
    reply_text: Mapped[str | None]
    reply_state: Mapped[str | None]  # Google's moderation: PENDING, APPROVED or REJECTED
    reply_changed_at: Mapped[datetime | None]


class OfferRow(SnapshotMixin, Base):
    __tablename__ = "offers"
    __table_args__ = (CheckConstraint("end_date >= start_date", name="dates_in_order"),)

    offer_id: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    location_ids: Mapped[list[str]]
    title: Mapped[str]
    details: Mapped[str]
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    withdrawn_at: Mapped[datetime | None]  # when it was first missing from the client's calendar


# --- Google ---------------------------------------------------------------------------------------


class GoogleSignIn(Base):
    """Someone was sent to Google to connect a client, and has not come back yet."""

    __tablename__ = "google_sign_ins"

    state_hash: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id", ondelete="CASCADE"))
    session_hash: Mapped[str] = mapped_column(ForeignKey("sessions.token_hash", ondelete="CASCADE"))
    verifier: Mapped[str]
    mode: Mapped[str]
    expires_at: Mapped[datetime]


class GoogleConnection(Base):
    """Access to Google for one client. The tokens are encrypted: see google/vault.py."""

    __tablename__ = "google_connections"
    __table_args__ = (
        one_of("state", ConnectionState),
        CheckConstraint("mode IN ('mock', 'live')", name="mode_valid"),
    )

    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), primary_key=True)
    mode: Mapped[str]  # a connection to the mock can never be used with Google, nor the other way round
    state: Mapped[str] = mapped_column(default=ConnectionState.CONNECTED)
    tokens: Mapped[str]
    access_ends_at: Mapped[datetime]
    connected_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    connected_at: Mapped[datetime] = created()
    problem: Mapped[str | None]
    # Nothing is published until an admin has written down that the client agreed.
    publishing_agreed_at: Mapped[datetime | None]
    publishing_agreed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    publishing_note: Mapped[str | None]


class GoogleLocation(Base):
    """A location in the client's Google account, and the official location it belongs to."""

    __tablename__ = "google_locations"
    __table_args__ = (
        UniqueConstraint("client_id", "name"),
        one_of("mapping", Mapping),
        CheckConstraint("mapping <> 'confirmed' OR location_id IS NOT NULL", name="confirmed_has_location"),
        Index("uq_google_locations_one_client", "name", unique=True, postgresql_where=text("mapping = 'confirmed'")),
        ForeignKeyConstraint(
            ["client_id", "location_id"], ["locations.client_id", "locations.location_id"], name="tenant_location"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    account: Mapped[str]  # accounts/1
    name: Mapped[str]  # locations/2
    title: Mapped[str]
    location_id: Mapped[str | None]
    mapping: Mapped[str] = mapped_column(default=Mapping.PROPOSED)
    match: Mapped[dict[str, Any]] = mapped_column(default=dict)  # why code proposed this location
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None]
    first_seen_at: Mapped[datetime] = created()
    last_seen_at: Mapped[datetime] = created()
    gone_at: Mapped[datetime | None]
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))  # Google's own answer
    synced_at: Mapped[datetime | None]
    problem: Mapped[str | None]  # why the last sync of this location failed
    reviews_until: Mapped[datetime | None]  # the newest change that was read
    reviews_complete_at: Mapped[datetime | None]  # the last time every review was read


class GoogleMetric(Base):
    """One figure from Google for one profile and day. No row means that Google gave none, which is not a zero."""

    __tablename__ = "google_metrics"

    google_location_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("google_locations.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    metric: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger)
    synced_at: Mapped[datetime] = created()


class GoogleCall(Base):
    """One row per request to Google, including failures. Errors of the AI are counted apart, in llm_calls."""

    __tablename__ = "google_calls"
    __table_args__ = (Index(None, "client_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[datetime] = created()
    client_id: Mapped[str | None]
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflow_runs.id", ondelete="SET NULL"))
    mode: Mapped[str]
    operation: Mapped[str]
    attempt: Mapped[int]
    ms: Mapped[int]
    status: Mapped[int | None]
    trouble: Mapped[str | None]


# --- Runs -----------------------------------------------------------------------------------------


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        one_of("status", RunStatus),
        Index(None, "status", "created_at"),
        Index(
            "uq_workflow_runs_one_active",
            "client_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"), index=True)
    as_of: Mapped[date] = mapped_column(Date)
    parts: Mapped[list[str]]
    status: Mapped[str] = mapped_column(default=RunStatus.QUEUED)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    lease_until: Mapped[datetime | None]
    lease_owner: Mapped[uuid.UUID | None]  # which worker may save; see workflows/runner.py
    error: Mapped[str | None]
    created_at: Mapped[datetime] = created()
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "step_key"),
        one_of("status", StepStatus),
        Index(None, "run_id", "stage", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workflow_runs.id", ondelete="CASCADE"))
    step_key: Mapped[str]
    kind: Mapped[str]
    stage: Mapped[int]
    subject: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(default=StepStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    not_before: Mapped[datetime | None]
    error: Mapped[str | None]
    result: Mapped[dict[str, Any]] = mapped_column(default=dict)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class LlmCall(Base):
    """One row per request to a model, including failures."""

    __tablename__ = "llm_calls"
    __table_args__ = (one_of("workflow", Workflow), Index(None, "run_id"), Index(None, "client_id", "created_at"))

    id: Mapped[uuid.UUID] = uuid_pk()
    created_at: Mapped[datetime] = created()
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflow_runs.id", ondelete="SET NULL"))
    client_id: Mapped[str | None]
    location_id: Mapped[str | None]
    subject_id: Mapped[str | None]
    workflow: Mapped[str | None]
    task: Mapped[str]
    provider: Mapped[str]
    model: Mapped[str]
    prompt_version: Mapped[str]
    provider_request_id: Mapped[str | None]
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cache_read_tokens: Mapped[int] = mapped_column(default=0)
    cache_write_tokens: Mapped[int] = mapped_column(default=0)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 8))
    latency_ms: Mapped[int]
    attempt: Mapped[int] = mapped_column(default=1)
    is_rewrite: Mapped[bool | None]  # this and sdk_retries are empty for calls from before they were recorded
    sdk_retries: Mapped[int | None]
    success: Mapped[bool]
    error_type: Mapped[str | None]


class AnalysisCache(Base):
    """The model's own earlier answers for identical input. Never contains labels."""

    __tablename__ = "analysis_cache"

    key: Mapped[str] = mapped_column(primary_key=True)
    payload: Mapped[dict[str, Any]]
    # The client whose review from Google this quotes. Then it has to go after 30 days, like the review.
    google_client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.client_id"))
    created_at: Mapped[datetime] = created()


# --- Engine results -------------------------------------------------------------------------------


def run_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("workflow_runs.id", ondelete="CASCADE"), index=True)


def tenant_location_fk() -> ForeignKeyConstraint:
    """Stops a row from pointing at another client's location."""
    return ForeignKeyConstraint(
        ["client_id", "location_id"], ["locations.client_id", "locations.location_id"], name="tenant_location"
    )


class ListingMatchRow(Base):
    __tablename__ = "listing_matches"
    __table_args__ = (
        UniqueConstraint("run_id", "listing_id"),
        one_of("outcome", MatchOutcome),
        tenant_location_fk(),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.listing_id"))
    client_id: Mapped[str | None]
    location_id: Mapped[str | None]
    outcome: Mapped[str]
    is_primary: Mapped[bool]
    agreeing: Mapped[list[str]]
    disagreeing: Mapped[list[str]]
    candidates: Mapped[list[str]]
    reason: Mapped[str]


class AuditFinding(Base):
    __tablename__ = "audit_findings"
    __table_args__ = (
        UniqueConstraint("run_id", "finding_key"),
        one_of("severity", Severity),
        one_of("issue_type", IssueType),
        tenant_location_fk(),
        Index(None, "client_id", "severity"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    finding_key: Mapped[str]
    client_id: Mapped[str]
    location_id: Mapped[str]
    listing_id: Mapped[str | None] = mapped_column(ForeignKey("listings.listing_id"))
    issue_type: Mapped[str]
    field: Mapped[str]
    severity: Mapped[str]
    current_value: Mapped[str]
    correct_value: Mapped[str]
    suggested_fix: Mapped[str]
    method: Mapped[str]
    evidence: Mapped[dict[str, Any]]
    confirm_with_client: Mapped[bool]


class AdvisoryRow(Base):
    """Questions for the client. Kept apart from findings, which are confirmed differences."""

    __tablename__ = "advisories"
    __table_args__ = (tenant_location_fk(),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    location_id: Mapped[str | None]
    listing_id: Mapped[str | None] = mapped_column(ForeignKey("listings.listing_id"))
    part: Mapped[str]  # which part of the run asked: the listing audit or the posts
    topic: Mapped[str]
    observation: Mapped[str]
    question: Mapped[str]


class ListingScoreRow(Base):
    __tablename__ = "listing_scores"
    __table_args__ = (
        UniqueConstraint("run_id", "listing_id"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
        tenant_location_fk(),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.listing_id"))
    client_id: Mapped[str]
    location_id: Mapped[str]
    score: Mapped[int]
    earned: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    applicable: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    capped_by: Mapped[str | None]  # the issue type of the serious fault that holds the score down
    components: Mapped[dict[str, Any]]
    comparison: Mapped[list[Any]] = mapped_column(JSONB)


class ReviewAnalysis(Base):
    __tablename__ = "review_analyses"
    __table_args__ = (
        UniqueConstraint("run_id", "review_id"),
        one_of("decision", Decision),
        one_of("risk_level", RiskLevel),
        tenant_location_fk(),
        Index(None, "client_id", "decision"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    review_id: Mapped[str] = mapped_column(ForeignKey("reviews.review_id"))
    client_id: Mapped[str]
    location_id: Mapped[str]
    decision: Mapped[str]
    risk_level: Mapped[str | None]
    primary_theme: Mapped[str]
    intents: Mapped[list[str]]
    language: Mapped[str]
    evidence: Mapped[list[Any]] = mapped_column(JSONB)
    rule_signals: Mapped[list[Any]] = mapped_column(JSONB)
    reason: Mapped[str]
    decided_by: Mapped[str]
    model: Mapped[str | None]
    prompt_version: Mapped[str | None]
    reused: Mapped[bool] = mapped_column(default=False)
    trace: Mapped[dict[str, Any]] = mapped_column(default=dict)  # how the decision was reached


class LocationSummary(Base):
    __tablename__ = "location_summaries"
    __table_args__ = (UniqueConstraint("run_id", "location_id"), tenant_location_fk())

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    client_id: Mapped[str]
    location_id: Mapped[str]
    data: Mapped[dict[str, Any]]


class OfferSpecRow(Base):
    __tablename__ = "offer_specs"
    __table_args__ = (UniqueConstraint("run_id", "offer_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.offer_id"))
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    kind: Mapped[str]
    spec: Mapped[dict[str, Any]]


class PostExclusion(Base):
    __tablename__ = "post_exclusions"
    __table_args__ = (tenant_location_fk(),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    offer_id: Mapped[str | None]
    location_id: Mapped[str | None]
    week: Mapped[int | None]
    reason_code: Mapped[str]
    reason: Mapped[str]


class PlannedPost(Base):
    __tablename__ = "planned_posts"
    __table_args__ = (
        UniqueConstraint("run_id", "location_id", "offer_id", "post_date"),
        tenant_location_fk(),
        Index(None, "client_id", "post_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = run_fk()
    client_id: Mapped[str]
    location_id: Mapped[str]
    listing_id: Mapped[str] = mapped_column(ForeignKey("listings.listing_id"))
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.offer_id"))
    kind: Mapped[str]
    week: Mapped[int]
    post_date: Mapped[date] = mapped_column(Date)
    angle: Mapped[str]
    needs_confirmation: Mapped[str | None]


# --- Approval -------------------------------------------------------------------------------------


class WorkItem(Base):
    """Anything waiting for a human: a listing fix, a reply or a post."""

    __tablename__ = "work_items"
    __table_args__ = (
        UniqueConstraint("type", "subject_key"),
        one_of("type", WorkItemType),
        one_of("status", WorkItemStatus),
        tenant_location_fk(),
        Index(None, "client_id", "status", "priority"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    type: Mapped[str]
    subject_key: Mapped[str]
    client_id: Mapped[str]
    location_id: Mapped[str]
    title: Mapped[str]
    lane: Mapped[str]
    priority: Mapped[int]
    status: Mapped[str] = mapped_column(default=WorkItemStatus.PENDING_REVIEW)
    current_version: Mapped[int] = mapped_column(default=1)
    context: Mapped[dict[str, Any]] = mapped_column(default=dict)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflow_runs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class WorkItemVersion(Base):
    """Every wording an item has had. The words never change. A pending version gets one result, once."""

    __tablename__ = "work_item_versions"
    __table_args__ = (
        UniqueConstraint("work_item_id", "version_no"),
        one_of("validation", CheckState),
        CheckConstraint("validation <> 'passed' OR problems = '[]'", name="passed_without_problems"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    work_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_items.id", ondelete="CASCADE"))
    version_no: Mapped[int]
    payload: Mapped[dict[str, Any]]
    # Pending unless someone says otherwise, so a text that nobody checked cannot look like one that passed.
    validation: Mapped[str] = mapped_column(default=CheckState.PENDING, server_default=text("'pending'"))
    problems: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # Which rules, model and prompt judged it: see validation/meaning.py. Empty for listing fixes and old rows.
    checked_with: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class WorkItemEvent(Base):
    __tablename__ = "work_item_events"
    __table_args__ = (Index(None, "work_item_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    work_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_items.id", ondelete="CASCADE"))
    action: Mapped[str]
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    from_version: Mapped[int | None]
    to_version: Mapped[int]
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None]
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflow_runs.id", ondelete="SET NULL"))
    token_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("access_tokens.id"))  # an AI assistant did it
    created_at: Mapped[datetime] = created()


class Confirmation(Base):
    """An AI assistant asks its person to approve, reject or publish one exact version. Only the person can."""

    __tablename__ = "confirmations"
    __table_args__ = (
        one_of("state", ConfirmationState),
        CheckConstraint("action IN ('approve', 'reject', 'publish')", name="action_valid"),
        CheckConstraint("(state = 'waiting') = (decided_at IS NULL)", name="decided_once"),
        Index(None, "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    token_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("access_tokens.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    work_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_items.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int]
    action: Mapped[str]
    reason: Mapped[str | None]
    state: Mapped[str] = mapped_column(default=ConfirmationState.WAITING, server_default=text("'waiting'"))
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]


class EscalationAlert(Base):
    """One email to the team. It keeps IDs only, never a review."""

    __tablename__ = "escalation_alerts"
    __table_args__ = (
        one_of("state", AlertState),
        CheckConstraint("(state = 'waiting') = (next_try_at IS NOT NULL)", name="only_waiting_is_tried"),
        Index("ix_escalation_alerts_due", "next_try_at", postgresql_where=text("next_try_at IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()  # also names the email at Resend, so it is never sent twice
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.client_id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("workflow_runs.id"))  # None: a person escalated it
    item_ids: Mapped[list[str]]
    state: Mapped[str] = mapped_column(default=AlertState.WAITING, server_default=text("'waiting'"))
    tries: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    next_try_at: Mapped[datetime | None]
    problem: Mapped[str | None]
    created_at: Mapped[datetime] = created()
    sent_at: Mapped[datetime | None]


class PublishJob(Base):
    """One approved version on its way to Google. A simulated one is only recorded, and never sent."""

    __tablename__ = "publish_jobs"
    __table_args__ = (
        one_of("status", PublishState),
        CheckConstraint("mode IN ('simulated', 'mock', 'live')", name="mode_valid"),
        CheckConstraint("(mode = 'simulated') = (status = 'simulated')", name="simulated_is_never_sent"),
        # An item can be tried again only after the last try has ended without a result on Google.
        Index(
            "uq_publish_jobs_one_at_a_time",
            "work_item_id",
            unique=True,
            postgresql_where=text("status NOT IN ('refused', 'failed', 'unclear', 'withdrawn')"),
        ),
        Index("ix_publish_jobs_due", "next_try_at", postgresql_where=text("next_try_at IS NOT NULL")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    work_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("work_items.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int]
    request: Mapped[dict[str, Any]]
    mode: Mapped[str] = mapped_column(server_default=text("'simulated'"))
    status: Mapped[str]
    replaces: Mapped[str | None]  # a digest of the reply on Google that the person agreed to replace
    google_name: Mapped[str | None]  # locations/2/localPosts/3, once Google has it
    problem: Mapped[str | None]
    tries: Mapped[int] = mapped_column(default=0, server_default=text("0"))  # that did not settle it
    next_try_at: Mapped[datetime | None]
    lease_until: Mapped[datetime | None]
    lease_owner: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()
    sent_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class PublishAttempt(Base):
    """What the publisher did with a job, step by step. A row is written before anything is sent.

    The database refuses changes to this table.
    """

    __tablename__ = "publish_attempts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publish_jobs.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = created()
    step: Mapped[str]  # check, send, look or follow
    result: Mapped[str]  # one word, never a text


class AuditEvent(Base):
    """Security and administration trail: sign-ins, runs started, exports, refused access.

    The database refuses changes to this table, and to versions, events, publish attempts and tool calls.
    """

    __tablename__ = "audit_events"
    __table_args__ = (Index(None, "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    created_at: Mapped[datetime] = created()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    client_id: Mapped[str | None]
    action: Mapped[str]
    entity: Mapped[str | None]
    entity_id: Mapped[str | None]
    request_id: Mapped[str | None]
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict)


# --- Evaluation (separate schema, so the engines cannot read labels by accident) ------------------


class EvalLabel(Base):
    __tablename__ = "labels"
    __table_args__ = {"schema": "eval"}

    dataset: Mapped[str] = mapped_column(primary_key=True)
    item_id: Mapped[str] = mapped_column(primary_key=True)
    data: Mapped[dict[str, Any]]


class EvalRun(Base):
    __tablename__ = "eval_runs"
    __table_args__ = (
        one_of("stage", EvalStage),
        Index("uq_eval_runs_first_contact", "suite", unique=True, postgresql_where=text("stage = 'first_contact'")),
        {"schema": "eval"},
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    created_at: Mapped[datetime] = created()
    suite: Mapped[str]
    stage: Mapped[str | None]  # only for suites that score Claude against labels
    dataset_version: Mapped[str]
    label_version: Mapped[str | None]
    models: Mapped[dict[str, Any]]
    prompt_versions: Mapped[dict[str, Any]]
    metrics: Mapped[dict[str, Any]]
    gates: Mapped[list[Any]] = mapped_column(JSONB)
    passed: Mapped[bool]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=0)


class EvalResult(Base):
    __tablename__ = "eval_results"
    __table_args__ = {"schema": "eval"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    eval_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("eval.eval_runs.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str]
    expected: Mapped[str | None]
    actual: Mapped[str]
    correct: Mapped[bool | None]
    weight: Mapped[int] = mapped_column(Integer, default=1)
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict)
