"""Source records and engine results. Plain data, no database or network access."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from localops.domain.enums import (
    IssueType,
    MatchOutcome,
    OfferKind,
    Severity,
)

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)


class Client(Record):
    client_id: str
    client_name: str
    brand_voice: str
    never_say: list[str]
    escalation_contact: str = Field(repr=False)


class Location(Record):
    location_id: str
    client_id: str
    name: str
    address: str
    phone: str
    hours: dict[str, str]
    categories: list[str]
    website: str
    status: str

    @property
    def is_open(self) -> bool:
        return self.status == "open"

    @property
    def area(self) -> str:
        """The neighbourhood part of an official name such as 'Harbor Coffee – Indiranagar'."""
        return self.name.split("–")[-1].strip()


class Listing(Record):
    listing_id: str
    name: str
    address: str
    phone: str
    hours: dict[str, str]
    holiday_hours: dict[str, str] | None
    categories: list[str]
    website: str
    photo_count: int
    last_photo_date: date | None
    verified: bool
    open_status: str | None = None  # OPEN, CLOSED_TEMPORARILY or CLOSED_PERMANENTLY. Imported data does not say


class Review(Record):
    review_id: str
    listing_id: str
    rating: int = Field(ge=1, le=5)
    text: str
    author: str = Field(repr=False)
    posted_at: datetime
    replied: bool


class Offer(Record):
    offer_id: str
    client_id: str
    location_ids: list[str]
    title: str
    details: str
    start_date: date
    end_date: date


class FromGoogle(BaseModel):
    """What is known about the listings of a client that is connected to Google."""

    confirmed: dict[str, str] = {}  # listing: official location, as an admin decided
    undecided: bool = False  # a Google profile still waits for that decision
    changed: dict[str, list[str]] = {}  # listing: the fields that Google itself changed


class ListingMatch(BaseModel):
    listing_id: str
    outcome: MatchOutcome
    location_id: str | None = None
    client_id: str | None = None
    is_primary: bool = False
    agreeing: list[str] = []
    disagreeing: list[str] = []
    candidates: list[str] = []
    reason: str = ""


class Finding(BaseModel):
    client_id: str
    location_id: str
    listing_id: str | None
    issue_type: IssueType
    field: str
    severity: Severity
    current_value: str
    correct_value: str
    suggested_fix: str
    method: str
    evidence: dict[str, Any] = {}
    confirm_with_client: bool = False

    @property
    def key(self) -> str:
        return f"{self.listing_id or self.location_id}:{self.issue_type}:{self.field}"


class Advisory(BaseModel):
    """A question for the client. Not a confirmed issue, so it stays out of the audit CSV."""

    client_id: str
    location_id: str | None = None
    listing_id: str | None = None
    topic: str
    observation: str
    question: str


class FieldComparison(BaseModel):
    """One listing field against the official record, with the reason for the verdict."""

    field: str
    verdict: Literal["same", "equivalent", "different", "missing", "not_applicable"]
    listing_value: str
    official_value: str
    reason: str = ""
    # What was really compared, once spelling, abbreviations and number formats are taken out.
    listing_plain: str = ""
    official_plain: str = ""

    @property
    def is_problem(self) -> bool:
        return self.verdict in ("different", "missing")


class ListingScore(BaseModel):
    listing_id: str
    client_id: str
    location_id: str
    score: int
    earned: float
    applicable: float
    components: dict[str, float | None]
    comparison: list[FieldComparison] = []
    capped_by: IssueType | None = None  # the serious fault that holds the score down


class OfferSpec(BaseModel):
    """An offer turned into checkable fields. Every quoted value comes from the source text."""

    offer_id: str
    client_id: str
    kind: OfferKind
    title: str
    terms: str  # the client's own wording, always used in full so qualifiers survive
    allowed_days: list[str] = list(DAYS)
    special_hours: dict[str, str] = {}
    start_date: date
    end_date: date
    location_ids: list[str]
    notes: list[str] = []


class PostSlot(BaseModel):
    client_id: str
    location_id: str
    listing_id: str
    offer_id: str
    kind: OfferKind
    week: int
    post_date: date
    angle: str
    needs_confirmation: str | None = None


class Exclusion(BaseModel):
    client_id: str
    offer_id: str | None
    location_id: str | None
    week: int | None = None
    reason_code: str
    reason: str
