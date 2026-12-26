"""Source records and engine results. Plain data, no database or network access."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field

from localops.domain.enums import (
    IssueType,
    MatchOutcome,
    OfferKind,
    Severity,
)
from localops.domain.hours import CLOSED_FOR_NOW, tidy_dates, tidy_status, tidy_week
from localops.domain.hours import DAYS as DAYS  # most code takes the days from here

Week = Annotated[dict[str, str], BeforeValidator(tidy_week)]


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
    hours: Week
    categories: list[str]
    website: str
    status: Annotated[str, AfterValidator(tidy_status)]

    @property
    def is_open(self) -> bool:
        """Only a clear yes counts, because this decides whether customers are invited."""
        return self.status == "open"

    @property
    def is_closed(self) -> bool:
        """For good or for now. A status we do not know is neither open nor closed."""
        return self.status in ("closed", CLOSED_FOR_NOW)

    @property
    def status_words(self) -> str:
        if self.is_open or self.is_closed:
            return self.status.replace("_", " ")
        return f"marked '{self.status}'" if self.status else "without a status"

    @property
    def area(self) -> str:
        """The neighbourhood: the last part of a name such as 'Harbor Coffee – Indiranagar', or else the address."""
        parts = re.split(r"\s+[–—|-]\s+|\s*,\s+|\s*\((?=[^()]+\)$)", self.name)
        if len(parts) > 1:
            return parts[-1].strip(" )")
        lines = [line.strip() for line in self.address.split(",")]
        return lines[-2] if len(lines) > 2 else self.name.strip()


class Listing(Record):
    listing_id: str
    name: str
    address: str
    phone: str
    hours: Week
    holiday_hours: Annotated[dict[str, str] | None, BeforeValidator(tidy_dates)]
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
