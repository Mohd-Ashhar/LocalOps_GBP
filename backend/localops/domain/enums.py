"""Controlled vocabularies shared by the engines, the database and the API."""

from enum import StrEnum


class MatchOutcome(StrEnum):
    MATCHED = "MATCHED"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"
    DUPLICATE_CANDIDATE = "DUPLICATE_CANDIDATE"


class IssueType(StrEnum):
    MISSING_LISTING = "missing_listing"
    DUPLICATE_LISTING = "duplicate_listing"
    CLOSED_STILL_LISTED = "closed_still_listed"
    SHOWN_AS_CLOSED = "shown_as_closed"
    UNCERTAIN_MATCH = "uncertain_match"
    NAME = "name_mismatch"
    ADDRESS = "address_mismatch"
    PHONE = "phone_mismatch"
    WEBSITE = "website_mismatch"
    HOURS = "hours_mismatch"
    CATEGORY = "category_mismatch"
    MISSING_HOLIDAY_HOURS = "missing_holiday_hours"
    HOLIDAY_HOURS = "holiday_hours_mismatch"
    UNVERIFIED = "unverified"
    STALE_PHOTOS = "stale_photos"


class Severity(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Decision(StrEnum):
    """Ordered from most to least urgent. When several apply, the first one wins."""

    ESCALATE_NOW = "escalate_now"
    FLAG_FAKE = "flag_fake"
    NEEDS_HUMAN = "needs_human"
    AUTO_APPROVE = "auto_approve"

    @property
    def rank(self) -> int:
        return list(Decision).index(self)

    @property
    def label(self) -> str:
        """As the screens say it."""
        return {
            Decision.ESCALATE_NOW: "escalate now",
            Decision.FLAG_FAKE: "looks fake",
            Decision.NEEDS_HUMAN: "needs a person",
            Decision.AUTO_APPROVE: "standard reply",
        }[self]


class RiskLevel(StrEnum):
    """How serious the event behind a review is. Separate from the decision, which is what to do about it."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @property
    def rank(self) -> int:
        return list(RiskLevel).index(self)


class Theme(StrEnum):
    SERVICE = "service"
    WAIT_TIME = "wait_time"
    GENERAL = "general"
    PRODUCT_QUALITY = "product_quality"
    STAFF = "staff"
    SPAM = "spam"
    BILLING_REFUND = "billing_refund"
    TREATMENT = "treatment"
    LEGAL = "legal"
    PRICE = "price"
    AMBIENCE = "ambience"
    COMPETITOR_PLUG = "competitor_plug"
    WARRANTY = "warranty"
    NOT_A_CUSTOMER = "not_a_customer"
    HEALTH = "health"
    CONSENT_MEDICAL = "consent_medical"
    SAFETY_LEGAL = "safety_legal"
    NO_TEXT = "no_text"


class Intent(StrEnum):
    """What a review contains. One review can have several."""

    PRAISE = "praise"
    MILD_COMPLAINT = "mild_complaint"
    STRONG_COMPLAINT = "strong_complaint"
    SARCASM = "sarcasm"
    SAFETY_INCIDENT = "safety_incident"
    HEALTH_INCIDENT = "health_incident"
    MEDICAL_HARM = "medical_harm"
    CONSENT_OR_PRIVACY = "consent_or_privacy"
    LEGAL_THREAT = "legal_threat"
    REFUND_DEMAND = "refund_demand"
    BILLING_DISPUTE = "billing_dispute"
    WARRANTY_DISPUTE = "warranty_dispute"
    SPAM_PROMOTION = "spam_promotion"
    COMPETITOR_PLUG = "competitor_plug"
    NOT_A_CUSTOMER = "not_a_customer"
    MANIPULATION_ATTEMPT = "manipulation_attempt"
    NO_CONTENT = "no_content"


class OfferKind(StrEnum):
    PROMOTION = "promotion"
    PRODUCT = "product"
    EVENT = "event"
    HOURS_NOTICE = "hours_notice"
    GENERAL = "general"


class Cta(StrEnum):
    """Labels map to Google's local post call-to-action types in the publisher."""

    LEARN_MORE = "Learn more"
    BOOK = "Book"
    SHOP = "Shop"
    ORDER = "Order online"
    CALL = "Call now"


class Workflow(StrEnum):
    """What a request to the model was for. Costs are reported by these."""

    REVIEWS = "reviews"
    REPLIES = "replies"
    POSTS = "posts"
    EVALUATION = "evaluation"


class WorkItemType(StrEnum):
    LISTING_FIX = "listing_fix"
    REVIEW_REPLY = "review_reply"
    POST = "post"
    HOURS_POST = "hours_post"


class WorkItemStatus(StrEnum):
    PENDING_REVIEW = "PENDING_REVIEW"
    CLARIFICATION = "CLARIFICATION"
    ESCALATED = "ESCALATED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PUBLISHING = "PUBLISHING"  # on its way to Google, or waiting for Google to show it
    PUBLISHED = "PUBLISHED"  # Google shows it
    PUBLISH_FAILED = "PUBLISH_FAILED"
    PUBLISHED_SIMULATED = "PUBLISHED_SIMULATED"  # the request was only recorded
    SUPERSEDED = "SUPERSEDED"  # a later run no longer proposes it, and nobody had acted on it


class CheckState(StrEnum):
    """What the checks said about one version of a text. Only a text that passed can be approved."""

    PENDING = "pending"  # saved, and still being checked
    PASSED = "passed"
    FAILED = "failed"
    NOT_CHECKED = "not_checked"  # the AI check could not run or gave no clear answer


OPEN_STATUSES = (WorkItemStatus.PENDING_REVIEW, WorkItemStatus.CLARIFICATION, WorkItemStatus.ESCALATED)


class Role(StrEnum):
    ADMIN = "admin"
    CSM = "csm"
    VIEWER = "viewer"


class Part(StrEnum):
    """What a run can be asked to do. The listing audit and the sync with Google work without AI."""

    GOOGLE = "google"  # reads from Google. It runs alone, and the listing audit follows it
    LISTINGS = "listings"
    REVIEWS = "reviews"
    CONTENT = "content"

    @property
    def needs_ai(self) -> bool:
        return self in (Part.REVIEWS, Part.CONTENT)


class Permission(StrEnum):
    """What an AI assistant may do for the person whose access token it uses. Never more than the person may."""

    READ = "read"
    DRAFT = "draft"  # start runs, and change or check texts that wait for approval
    DECIDE = "decide"  # ask the person to approve, reject or publish. It never does so itself


class ConfirmationState(StrEnum):
    WAITING = "waiting"
    CONFIRMED = "confirmed"
    DECLINED = "declined"


class DataSource(StrEnum):
    """Where a client's listings and reviews come from. Never both, or each would look like a copy of the other."""

    IMPORT = "import"
    GOOGLE = "google"


class ConnectionState(StrEnum):
    CONNECTED = "connected"
    NEEDS_RECONNECT = "needs_reconnect"


class Mapping(StrEnum):
    """Which official location a Google location belongs to. Code proposes it, and an admin decides."""

    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    IGNORED = "ignored"


class PublishState(StrEnum):
    """Where a request to Google stands. Only what Google itself shows can make it LIVE."""

    SIMULATED = "simulated"  # recorded, and never sent
    WAITING = "waiting"  # nothing has been sent yet
    SENDING = "sending"  # a request may have reached Google
    SENT = "sent"  # Google has it, and is checking it
    LIVE = "live"  # Google shows it
    REFUSED = "refused"  # Google's own check turned it down
    FAILED = "failed"  # it is not on Google
    UNCLEAR = "unclear"  # it may be on Google, so a person has to look
    WITHDRAWN = "withdrawn"  # a person stopped it in time


class AlertState(StrEnum):
    """Where an email about something serious stands."""

    WAITING = "waiting"
    SENT = "sent"  # Resend took it
    NOT_NEEDED = "not_needed"  # a person had decided everything before it was sent
    FAILED = "failed"  # it was given up


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EvalStage(StrEnum):
    FIRST_CONTACT = "first_contact"  # the one time these texts were new to the rules and the prompt
    REGRESSION = "regression"
