"""Checks an edited proposal with the same rules that were used when it was generated."""

from dataclasses import dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.approvals.queue import texts_in_queue
from localops.content.copy import check_button, post_to_check, shared_wording
from localops.content.facts import Facts, check_post, check_post_date, check_still_offered, facts_for
from localops.content.offers import expected_special_hours, parse_offer
from localops.db.models import ClientRow, LocationRow, OfferRow, WorkItem, WorkItemVersion
from localops.domain.enums import Cta, IssueType, Workflow, WorkItemType
from localops.domain.models import Client, Location, Offer, OfferSpec
from localops.domain.plain_text import PlainText
from localops.listings.normalize import phone_digits, read_hours, read_special_hours
from localops.llm.gateway import CallContext, Gateway, LlmFailure
from localops.reviews.reply import reply_to_check, shared_phones
from localops.validation.meaning import (
    NOT_CHECKED,
    check_meaning,
    checked_with,
    facts_version,
    rules_version,
    unchecked,
)
from localops.validation.text import Problem, check_reply, find_repeats

POSTS = [WorkItemType.POST, WorkItemType.HOURS_POST]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FixPayload(Payload):
    correct_value: PlainText = Field(max_length=1000)
    suggested_fix: PlainText = Field(max_length=2000)


class ReplyPayload(Payload):
    text: PlainText = Field(max_length=4000)


class PostPayload(Payload):
    text: PlainText = Field(max_length=4000)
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
    """The result of every check that a text needs."""

    problems: list[dict[str, str]]
    checked_with: dict[str, Any] | None = None  # empty for listing fixes, which code alone can check


def clean_payload(item: WorkItem, raw: dict[str, Any]) -> dict[str, Any]:
    """A payload of the wrong shape raises ValidationError."""
    return PAYLOADS[item.type].model_validate(raw).model_dump(mode="json")


def check_in_full(session: Session, item: WorkItem, payload: dict[str, Any], gateway: Gateway | None) -> Checked:
    """Runs the free checks, then the paid reading for meaning. It can take seconds, so never hold a lock here."""
    _, found = check_with_code(session, item, payload)
    if item.type == WorkItemType.LISTING_FIX:
        return Checked([problem.as_dict() for problem in found])
    question = _question(session, item, payload["text"])
    if found:
        found.append(Problem(NOT_CHECKED, "The AI check for meaning runs once the other problems are fixed"))
    else:
        found = _read_for_meaning(session, item, question, gateway)
    problems = [problem.as_dict() for problem in found]
    return Checked(problems, checked_with(_client(session, item), question, problems))


def rules_changed(client: ClientRow, version: WorkItemVersion) -> bool:
    """True when this text was checked under other brand rules, or with another prompt or model, than today's."""
    known = version.checked_with
    return bool(known) and known["rules"] != rules_version(Client.model_validate(client))


def is_outdated(session: Session, item: WorkItem, version: WorkItemVersion) -> bool:
    """`rules_changed`, or the offer or the location behind the text changed. Listing fixes and texts from before
    this was recorded have nothing to compare, so only the rules in code are applied to them again."""
    if not version.checked_with or "cleared_at" in item.context:
        return False
    facts = facts_version(_question(session, item, version.payload["text"]))
    client = session.get_one(ClientRow, item.client_id)
    return rules_changed(client, version) or version.checked_with["facts"] != facts


def _client(session: Session, item: WorkItem) -> Client:
    return Client.model_validate(session.get_one(ClientRow, item.client_id))


def _question(session: Session, item: WorkItem, text: str) -> dict[str, str]:
    """What the check for meaning is asked about this text."""
    if item.type == WorkItemType.REVIEW_REPLY:
        return reply_to_check(text, item.context["text"])
    facts = PostFacts(session, item)
    return post_to_check(text, facts.spec, facts.here)


def check_with_code(
    session: Session, item: WorkItem, raw: dict[str, Any], repeats: bool = True
) -> tuple[dict[str, Any], list[Problem]]:
    """Returns the cleaned payload and its problems. A payload of the wrong shape raises ValidationError."""
    payload = PAYLOADS[item.type].model_validate(raw)
    client = _client(session, item)
    if isinstance(payload, FixPayload):
        problems = _check_fix(payload, item)
    elif isinstance(payload, ReplyPayload):
        place = Location.model_validate(session.get_one(LocationRow, item.location_id))
        problems = check_reply(payload.text, client, item.context["theme"], item.context["decision"], place)
        rows = session.scalars(select(LocationRow).where(LocationRow.client_id == item.client_id))
        shared = [(item.context["author"].split() or [""])[0], *shared_phones(map(Location.model_validate, rows))]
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
    session: Session, item: WorkItem, question: dict[str, str], gateway: Gateway | None
) -> list[Problem]:
    client = _client(session, item)
    if (earlier := _earlier_verdict(session, item, client, question)) is not None:
        return earlier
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


def _earlier_verdict(
    session: Session, item: WorkItem, client: Client, question: dict[str, str]
) -> list[Problem] | None:
    """The AI's answer about an earlier version with the same words, under the same rules and facts.

    So the same question is not paid for twice.
    """
    known = WorkItemVersion.checked_with
    version = session.scalars(
        select(WorkItemVersion)
        .where(
            WorkItemVersion.work_item_id == item.id,
            WorkItemVersion.payload["text"].astext == question["text"],
            known["rules"].astext == rules_version(client),
            known["facts"].astext == facts_version(question),
            known["model"].astext.is_not(None),  # only there when the AI has read the text
        )
        .order_by(WorkItemVersion.version_no.desc())
        .limit(1)
    ).one_or_none()
    return [Problem(**problem) for problem in version.problems] if version else None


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
