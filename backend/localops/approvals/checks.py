"""Checks an edited proposal with the same rules that were used when it was generated."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from localops.approvals.queue import texts_in_queue
from localops.content.copy import check_button, post_to_check, shared_wording
from localops.content.facts import Facts, check_post, check_post_date, check_still_offered, facts_for
from localops.content.offers import expected_special_hours, parse_offer
from localops.db.models import ClientRow, LocationRow, OfferRow, WorkItem, WorkItemEvent, WorkItemVersion
from localops.domain.enums import Cta, IssueType, Workflow, WorkItemType
from localops.domain.models import Client, Location, Offer, OfferSpec
from localops.listings.normalize import phone_digits, read_hours, read_special_hours
from localops.llm.gateway import CallContext, Gateway, LlmFailure
from localops.reviews.reply import reply_to_check
from localops.validation.meaning import KINDS, NOT_CHECKED, check_meaning, unchecked
from localops.validation.text import Problem, check_reply, find_repeats

POSTS = [WorkItemType.POST, WorkItemType.HOURS_POST]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FixPayload(Payload):
    correct_value: str = Field(max_length=1000)
    suggested_fix: str = Field(max_length=2000)


class ReplyPayload(Payload):
    text: str = Field(max_length=4000)


class PostPayload(Payload):
    text: str = Field(max_length=4000)
    cta: Cta
    post_date: date


PAYLOADS: dict[str, type[Payload]] = {
    WorkItemType.LISTING_FIX: FixPayload,
    WorkItemType.REVIEW_REPLY: ReplyPayload,
    WorkItemType.POST: PostPayload,
    WorkItemType.HOURS_POST: PostPayload,
}


@dataclass(frozen=True)
class Checked:
    """A payload that has been through every check it needs, ready to be saved as a version."""

    payload: dict[str, Any]
    problems: list[dict[str, str]]


def check_in_full(session: Session, item: WorkItem, raw: dict[str, Any], gateway: Gateway | None) -> Checked:
    """Runs the free checks, then the paid reading for meaning. It can take seconds, so never hold a lock here."""
    payload, problems = check_with_code(session, item, raw)
    if item.type != WorkItemType.LISTING_FIX:
        if problems:
            problems.append(Problem(NOT_CHECKED, "The AI check for meaning runs once the other problems are fixed"))
        else:
            problems = _read_for_meaning(session, item, payload, gateway)
    return Checked(payload, [problem.as_dict() for problem in problems])


def check_with_code(
    session: Session, item: WorkItem, raw: dict[str, Any], repeats: bool = True
) -> tuple[dict[str, Any], list[Problem]]:
    """Returns the cleaned payload and its problems. A payload of the wrong shape raises ValidationError."""
    payload = PAYLOADS[item.type].model_validate(raw)
    client = Client.model_validate(session.get_one(ClientRow, item.client_id))
    if isinstance(payload, FixPayload):
        problems = _check_fix(payload, item)
    elif isinstance(payload, ReplyPayload):
        problems = check_reply(payload.text, client, item.context["theme"], item.context["decision"])
        shared = [(item.context["author"].split() or [""])[0]]
        types = [WorkItemType.REVIEW_REPLY]
    else:
        facts = PostFacts(session, item)
        problems = check_still_offered(facts.spec, facts.now, facts.place)
        problems += check_post(payload.text, client, facts.spec, facts.here)
        problems += check_button(payload.cta, item.client_id, facts.spec.kind)
        if facts.place.is_open:
            problems += check_post_date(payload.post_date, facts.spec, facts.place, facts.hours)
        shared, types = facts.shared_wording(), POSTS
    if repeats and not isinstance(payload, FixPayload):
        problems += _repeats(texts_in_queue(session, item.client_id, types), item.subject_key, payload.text, shared)
    return payload.model_dump(mode="json"), problems


def _read_for_meaning(
    session: Session, item: WorkItem, payload: dict[str, Any], gateway: Gateway | None
) -> list[Problem]:
    text = payload["text"]
    if (earlier := _earlier_verdict(session, item, text)) is not None:
        return earlier
    if item.type == WorkItemType.REVIEW_REPLY:
        question = reply_to_check(text, item.context["text"])
    else:
        facts = PostFacts(session, item)
        question = post_to_check(text, facts.spec, facts.here)
    client = Client.model_validate(session.get_one(ClientRow, item.client_id))
    context = CallContext(
        client_id=item.client_id,
        location_id=item.location_id,
        subject_id=item.subject_key,
        workflow=Workflow.REPLIES if item.type == WorkItemType.REVIEW_REPLY else Workflow.POSTS,
    )
    try:
        if gateway is None:
            raise LlmFailure("not_configured", "This process has no access to Claude")
        return check_meaning({"text": question}, client, gateway, context)["text"]
    except LlmFailure as failure:
        return [unchecked(failure)]


def _earlier_verdict(session: Session, item: WorkItem, text: str) -> list[Problem] | None:
    """The answer from an earlier version with the same words, so the same question is not paid for twice.

    Versions from before the last run do not count, because the facts behind them may have changed.
    """
    last_run = (
        select(func.max(WorkItemEvent.to_version))
        .where(WorkItemEvent.work_item_id == item.id, WorkItemEvent.user_id.is_(None))
        .scalar_subquery()
    )
    versions = session.scalars(
        select(WorkItemVersion)
        .where(
            WorkItemVersion.work_item_id == item.id,
            WorkItemVersion.version_no >= last_run,
            WorkItemVersion.payload["text"].astext == text,
        )
        .order_by(WorkItemVersion.version_no.desc())
    )
    for version in versions:
        # Any other kind of problem means that the reading for meaning did not run.
        if all(problem["code"] in KINDS for problem in version.problems):
            return [Problem(**problem) for problem in version.problems]
    return None


def _check_fix(payload: FixPayload, item: WorkItem) -> list[Problem]:
    """The corrected value becomes the request to Google, so it has to be readable."""
    value, issue, field = payload.correct_value, item.context["issue_type"], item.context["field"]
    problems = []
    if not value or not payload.suggested_fix:
        return [Problem("empty", "Fill in both the correct value and the fix")]
    if field == "phone" and len(phone_digits(value)) != 10:
        problems.append(Problem("phone", "An Indian phone number needs 10 digits after the country code"))
    if field == "website" and not value.startswith("https://"):
        problems.append(Problem("website", "The website should start with https://"))
    if issue == IssueType.HOURS and read_hours(value) is None:
        problems.append(Problem("hours", "Write hours like: mon-fri 08:00-22:00, sun closed"))
    if field == "holiday_hours" and read_special_hours(value) is None:
        problems.append(Problem("hours", "Write special hours like: 2027-01-01 10:00-18:00"))
    return problems


class PostFacts:
    """What a post may say today: its offer as planned, and the client's locations and hours as they are now."""

    def __init__(self, session: Session, item: WorkItem) -> None:
        self.spec = OfferSpec.model_validate(item.context["offer"])
        places = session.scalars(select(LocationRow).where(LocationRow.client_id == item.client_id))
        self.places = [Location.model_validate(row) for row in places]
        self.place = next(place for place in self.places if place.location_id == item.location_id)
        rows = session.scalars(
            select(OfferRow).where(OfferRow.client_id == item.client_id, OfferRow.withdrawn_at.is_(None))
        )
        offers = {row.offer_id: parse_offer(Offer.model_validate(row)) for row in rows}
        self.now = offers.get(self.spec.offer_id)
        self.special = expected_special_hours(list(offers.values()))
        self.hours = self.special.get(self.place.location_id, {})
        self.here: Facts = facts_for(self.spec, self.place, self.hours)

    def shared_wording(self) -> list[str]:
        every = [facts_for(self.spec, place, self.special.get(place.location_id, {})) for place in self.places]
        return shared_wording(self.spec, self.places, every)


def _repeats(others: dict[str, str], key: str, text: str, ignore: list[str]) -> list[Problem]:
    others.pop(key, None)
    if not text or key not in find_repeats(others | {key: text}, ignore=ignore):
        return []
    return [Problem("repeated", "Too similar to another text")]
