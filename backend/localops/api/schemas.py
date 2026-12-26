"""What the API accepts and returns. The front end generates its types from these."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from localops.domain.enums import (
    CheckState,
    ConnectionState,
    Cta,
    DataSource,
    Decision,
    EvalStage,
    Mapping,
    Part,
    Permission,
    PublishState,
    RiskLevel,
    Role,
    RunStatus,
    Severity,
    StepStatus,
    WorkItemStatus,
    WorkItemType,
)
from localops.domain.models import FieldComparison
from localops.domain.plain_text import PlainText


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SignIn(BaseModel):
    email: PlainText = Field(max_length=200)
    password: PlainText = Field(max_length=200)


class NewPassword(BaseModel):
    current: PlainText = Field(max_length=200)
    new: PlainText = Field(min_length=12, max_length=200)


class SessionsEnded(Out):
    ended: int


class TokenIn(BaseModel):
    """The password is asked again, because a token lives longer than a browser that was left open."""

    name: PlainText = Field(min_length=1, max_length=60)
    client_ids: list[PlainText] = Field(min_length=1, max_length=100)
    permissions: set[Permission]
    days: int = Field(default=30, ge=1, le=90)
    password: PlainText = Field(max_length=200)


class TokenOut(Out):
    id: uuid.UUID
    name: str
    client_ids: list[str]
    permissions: list[Permission]
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None


class NewToken(TokenOut):
    token: str  # shown this once and never stored
    connect_to: str


class ConfirmationIn(BaseModel):
    work_item_id: uuid.UUID
    action: Literal["approve", "reject", "publish"]
    version_no: int
    reason: PlainText | None = Field(default=None, max_length=1000)


class ConfirmationOut(Out):
    id: uuid.UUID
    work_item_id: uuid.UUID
    client_id: str
    title: str
    version_no: int
    action: Literal["approve", "reject", "publish"]
    reason: str | None  # the assistant's
    asked_by: str  # the name of its access token
    state: Literal["waiting", "confirmed", "declined", "expired", "outdated"]
    item_status: WorkItemStatus
    link: str
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None


class ConfirmIn(BaseModel):
    note: PlainText | None = Field(default=None, max_length=1000)


class ClientRef(Out):
    client_id: str
    client_name: str


class Me(Out):
    name: str
    email: str
    role: Role
    clients: list[ClientRef]


class GoogleLocationOut(Out):
    id: uuid.UUID
    title: str
    name: str
    mapping: Mapping
    location_id: str | None
    match: dict[str, Any]
    first_seen_at: datetime
    gone_at: datetime | None
    synced_at: datetime | None
    problem: str | None


class GoogleOut(Out):
    """The connection of one client. It never holds a token."""

    mode: Literal["off", "mock", "live"]
    ready: bool  # the server has its Google ID, secret and key
    connected_to: Literal["mock", "live"] | None = None
    state: ConnectionState | None = None
    problem: str | None = None
    connected_by: str | None = None
    connected_at: datetime | None = None
    publishing: bool = False
    publishing_agreed_by: str | None = None
    publishing_agreed_at: datetime | None = None
    publishing_note: str | None = None
    data_source: DataSource
    locations: list[GoogleLocationOut] = []


class FigureOut(Out):
    value: int | None  # empty when Google has no figure, which is not the same as 0
    days: int  # of the period, the days that Google has a figure for
    before: int | None  # the same number of days before. Empty unless both periods are complete


class LocationFigures(Out):
    location_id: str
    name: str
    figures: dict[str, FigureOut]


class PerformanceOut(Out):
    days: int
    until: date | None
    locations: list[LocationFigures]


class MappingIn(BaseModel):
    mapping: Mapping
    location_id: PlainText | None = Field(default=None, max_length=100)


class GoogleAddress(Out):
    address: str


class GoogleEnded(Out):
    confirmed_by_google: bool


class PublishingIn(BaseModel):
    agreed: bool
    note: PlainText = Field(default="", max_length=500)


class ProblemOut(Out):
    code: str
    message: str


class ItemSummary(Out):
    id: uuid.UUID
    type: WorkItemType
    client_id: str
    location_id: str
    location_name: str
    title: str
    lane: str
    priority: int
    status: WorkItemStatus
    current_version: int
    problems: int
    check: CheckState
    outdated: bool  # the brand rules have changed since the check, so it no longer counts
    bulk_ok: bool
    preview: str
    due: date | None
    updated_at: datetime


class ItemPage(Out):
    items: list[ItemSummary]
    total: int
    counts: dict[str, int]


class CheckedWith(Out):
    at: datetime
    model: str | None = None  # empty when the text broke a rule in code, so the AI did not read it
    prompt: str | None = None


class VersionOut(Out):
    version_no: int
    payload: dict[str, Any]
    check: CheckState
    problems: list[ProblemOut]
    checked_with: CheckedWith | None  # empty for listing fixes, and for texts from before this was recorded
    created_by: str
    by_person: bool
    created_at: datetime


class EventOut(Out):
    action: str
    from_status: str | None
    to_status: str
    to_version: int
    user: str
    through: str | None  # the name of the access token, when an AI assistant did it for this person
    reason: str | None
    created_at: datetime


class RequestPreview(Out):
    kind: Literal["api", "manual"]
    method: str | None
    url: str | None
    body: dict[str, Any] | None
    steps: list[str]
    notes: list[str]


class PublishingOut(Out):
    """Where this item goes, and how far it has come."""

    mode: Literal["simulated", "mock", "live"]
    blocked: str | None  # why it cannot be published now
    current_reply: str | None  # what customers see under the review on Google
    state: PublishState | None
    problem: str | None
    next_try_at: datetime | None


class ItemDetail(Out):
    item: ItemSummary
    context: dict[str, Any]
    payload: dict[str, Any]
    problems: list[ProblemOut]
    blocked: bool
    needs_confirmation: str | None
    buttons: list[Cta]  # the ones that suit this post's offer
    allowed_actions: list[str]
    escalation_owner: str | None  # who has to clear an escalated item. Never shown to viewers
    versions: list[VersionOut]
    events: list[EventOut]
    request: RequestPreview
    publishing: PublishingOut
    published_at: datetime | None


class ActionIn(BaseModel):
    action: Literal[
        *("edit", "recheck", "accept_unchecked", "approve", "reject", "ask", "answer", "escalate", "reopen"),
        "withdraw",
    ]
    version_no: int
    reason: PlainText | None = Field(default=None, max_length=1000)
    payload: dict[str, Any] | None = None


class PayloadIn(BaseModel):
    payload: dict[str, Any]


class CheckOut(Out):
    problems: list[ProblemOut]
    blocked: bool
    note: str | None  # what this quick check leaves out


class PublishIn(BaseModel):
    version_no: int
    replace: bool = False  # the person saw the reply that is on Google, and wants this one instead


class ChosenItem(BaseModel):
    id: uuid.UUID
    version_no: int


class BulkIn(BaseModel):
    items: list[ChosenItem] = Field(min_length=1, max_length=200)


class BulkResult(Out):
    id: uuid.UUID
    approved: bool
    message: str | None


class RunIn(BaseModel):
    client_id: PlainText
    as_of: date
    parts: list[Part] = Field(min_length=1)


class RunOut(Out):
    id: uuid.UUID
    client_id: str
    as_of: date
    parts: list[Part]
    status: RunStatus
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    seconds: float | None  # how long the work took, once it has ended
    requested_by: str
    steps_done: int
    steps_failed: int
    steps_total: int
    ai_calls: int
    ai_cost_usd: float


class StepOut(Out):
    step_key: str
    kind: str
    stage: int
    status: StepStatus
    attempts: int
    error: str | None
    result: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None


class StepTime(Out):
    """How long steps of one kind took. A step that was tried again counts with its last try."""

    kind: str
    average_seconds: float
    slowest_seconds: float


class RunDetail(Out):
    run: RunOut
    steps: list[StepOut]
    times: list[StepTime]


class LastRun(Out):
    id: uuid.UUID
    status: RunStatus
    error: str | None
    as_of: date
    created_at: datetime


class ClientOverview(Out):
    client_id: str
    client_name: str
    locations: int
    waiting: int
    escalated: int
    with_problems: int
    not_checked: int
    open_fixes: int
    serious_fixes: int
    average_score: int | None
    last_run: LastRun | None
    ai_cost_usd: float


class RecentDecision(Out):
    item_id: uuid.UUID
    client_id: str
    title: str
    action: str
    to_status: str | None
    user: str
    reason: str | None
    created_at: datetime


class Overview(Out):
    clients: list[ClientOverview]
    attention: list[ItemSummary]
    decisions: list[RecentDecision]
    waiting_by_type: dict[str, int]
    approved: int
    publishing: int
    published: int
    not_published: int


class LocationOut(Out):
    location_id: str
    client_id: str
    name: str
    address: str
    phone: str
    website: str
    status: str
    hours: dict[str, str]
    categories: list[str]
    summary: dict[str, Any] | None


class ClientDetail(Out):
    client_id: str
    client_name: str
    brand_voice: str
    never_say: list[str]
    escalation_contact: str | None
    rules: dict[str, Any]
    locations: list[LocationOut]


class FindingOut(Out):
    work_item_id: uuid.UUID | None
    issue_type: str
    field: str
    severity: Severity
    current_value: str
    correct_value: str
    suggested_fix: str
    method: str
    evidence: dict[str, Any]
    confirm_with_client: bool


class ListingOut(Out):
    client_id: str
    location_id: str
    location_name: str
    listing_id: str | None
    listing_name: str | None
    match: str
    match_reason: str
    score: int | None
    capped_by: str | None  # the issue type of the serious fault that holds the score down
    components: dict[str, float | None]
    comparison: list[FieldComparison]
    findings: list[FindingOut]


class AdvisoryOut(Out):
    client_id: str
    location_id: str | None
    listing_id: str | None
    topic: str
    observation: str
    question: str


class ListingsPage(Out):
    listings: list[ListingOut]
    advisories: list[AdvisoryOut]
    formula: dict[str, Any]


class ReviewOut(Out):
    review_id: str
    client_id: str
    location_id: str
    location_name: str
    rating: int
    text: str
    author: str
    posted_at: datetime
    replied: bool
    decision: Decision
    theme: str
    intents: list[str]
    reason: str
    decided_by: str
    work_item_id: uuid.UUID | None
    work_item_status: WorkItemStatus | None


class QuoteOut(Out):
    intent: str
    quote: str


class SignalOut(Out):
    intent: str
    strength: Literal["strong", "weak"]
    matched: str


class ReadingOut(Out):
    """What the model reported in one reading. The decision beside it was worked out by code."""

    task: str
    model: str
    prompt_version: str
    decision: Decision | None
    intents: list[str]
    certainty: str
    uncertainty_reason: str | None
    summary: str
    evidence: list[QuoteOut]


class TraceOut(Out):
    """How a decision was reached. Empty for reviews that were read before this was recorded."""

    readings: list[ReadingOut] = []
    doubts: list[str] = []
    conflict: str | None = None


class SavedReply(Out):
    text: str
    check: CheckState
    outdated: bool
    problems: list[ProblemOut]


class ReviewDetail(ReviewOut):
    risk_level: RiskLevel | None
    language: str
    evidence: list[QuoteOut]
    signals: list[SignalOut]
    trace: TraceOut
    model: str | None
    prompt_version: str | None
    reused: bool
    as_of: date
    reply: SavedReply | None


class ReviewsPage(Out):
    reviews: list[ReviewOut]
    total: int
    counts: dict[str, int]


class CalendarPost(Out):
    work_item_id: uuid.UUID
    client_id: str
    location_id: str
    location_name: str
    offer_id: str
    offer_title: str
    kind: str
    post_date: date
    text: str
    cta: str
    status: WorkItemStatus
    check: CheckState
    outdated: bool
    needs_confirmation: str | None


class OfferOut(Out):
    offer_id: str
    client_id: str
    title: str
    details: str
    kind: str
    start_date: date
    end_date: date
    allowed_days: list[str]
    location_ids: list[str]


class ExclusionOut(Out):
    client_id: str
    offer_id: str | None
    location_id: str | None
    week: int | None
    reason_code: str
    reason: str


class ContentPage(Out):
    posts: list[CalendarPost]
    offers: list[OfferOut]
    exclusions: list[ExclusionOut]
    advisories: list[AdvisoryOut]


class Share(Out):
    """A rate that never travels without its counts."""

    count: int
    of: int
    rate: float | None  # None when there is nothing to measure


class UsageRow(Out):
    key: str
    calls: int
    failed: Share
    retried: Share  # by us or inside the SDK, among the calls where that was recorded
    rewritten: Share  # among the calls that write a reply or a post
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    cost_usd: float
    cost_share: float | None
    average_ms: int
    slow_ms: int  # 95 of 100 calls were faster than this


class UnitCost(Out):
    """Everything spent on a kind of text, checks and rewrites included, divided by the texts delivered."""

    what: Literal["reply", "post"]
    cost_usd: float
    written: int
    each_usd: float | None


class Usage(Out):
    group_by: str
    rows: list[UsageRow]
    total: UsageRow
    unit_costs: list[UnitCost]
    prices_checked: date
    note: str


class RequestRow(Out):
    """Requests of one kind: from us to Google, or from an AI assistant to us."""

    key: str
    calls: int
    failed: Share
    retried: Share | None  # an assistant decides for itself what to ask again
    average_ms: int
    slow_ms: int  # 95 of 100 were faster than this


class Counted(Out):
    key: str
    label: str
    count: int


class GoogleUsage(Out):
    """Google's own errors. Errors of the AI are in Usage."""

    mode: Literal["off", "mock", "live"]
    rows: list[RequestRow]
    total: RequestRow
    errors: list[Counted]
    syncs: dict[str, int]  # how many runs ended in each state
    average_sync_seconds: float | None
    last_sync_at: datetime | None  # the last one that read everything
    publishing: dict[str, int]  # how many requests to publish are in each state
    average_seconds_to_live: float | None  # from sending until Google showed it


class AssistantUsage(Out):
    rows: list[RequestRow]
    total: RequestRow
    problems: list[Counted]
    confirmations: dict[str, int]  # how many requests for a decision are in each state


class FeedbackRow(Out):
    key: str
    decided: int
    approved: Share
    rejected: Share
    edited: Share
    unchanged: Share  # among the approved ones
    intervened: Share  # a person changed it, rejected it, or had to ask somebody
    average_edits: float | None
    average_hours_to_approval: float | None


class DecidedDraft(Out):
    item_id: uuid.UUID
    type: WorkItemType
    client_id: str
    title: str
    decided_at: datetime
    edits: int
    ai_text: str
    final_text: str
    reason: str | None


class CheckFailure(Out):
    code: str
    drafts: int  # texts written by the AI
    edits: int  # texts that a person changed


class Escalations(Out):
    opened: int
    waiting: int
    approved: int
    rejected: int
    closed: int  # a later run no longer proposes it
    average_hours: float | None  # until an admin approved or rejected it


class Feedback(Out):
    written: int
    waiting: int  # now, whenever it was written
    accepted_unchecked: int
    rows: list[FeedbackRow]
    total: FeedbackRow
    drafts_with_problems: Share
    failures: list[CheckFailure]
    escalations: Escalations
    edits: list[DecidedDraft]
    rejections: list[DecidedDraft]


class EvaluationOut(Out):
    id: uuid.UUID
    created_at: datetime
    suite: str
    stage: EvalStage | None  # only for the suites that score review decisions
    dataset_version: str
    label_version: str | None
    models: dict[str, Any]
    prompt_versions: dict[str, Any]
    metrics: dict[str, Any]
    gates: list[dict[str, Any]]
    passed: bool
    cost_usd: float


class EvaluationResult(Out):
    item_id: str
    expected: str | None
    actual: str
    correct: bool | None
    weight: int
    detail: dict[str, Any]


class ChangedPrediction(Out):
    item_id: str
    expected: str | None
    before: str
    after: str


class EvaluationDetail(Out):
    evaluation: EvaluationOut
    results: list[EvaluationResult]
    previous: EvaluationOut | None  # the run of the same suite before this one
    changes: list[ChangedPrediction]  # texts in both runs that got another decision


class UserOut(Out):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    clients: list[str]
    open_sessions: int
    open_tokens: int


class AlertsOut(Out):
    to: list[str]
    last_sent_at: datetime | None
    waiting: int
    problem: str | None  # why the latest email was not sent


class SettingsOut(Out):
    ai_configured: bool
    alerts: AlertsOut
    users: list[UserOut]
    config: dict[str, Any]


class SystemStatus(Out):
    ai_configured: bool
    exports: list[str]
