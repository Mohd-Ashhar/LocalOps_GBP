"""Checks an edited proposal with the same rules that were used when it was generated."""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from localops.approvals.queue import texts_in_queue
from localops.content.copy import shared_wording
from localops.content.facts import check_post, check_post_date, facts_for
from localops.content.offers import expected_special_hours, parse_offer
from localops.db.models import ClientRow, LocationRow, OfferRow, WorkItem
from localops.domain.enums import Cta, IssueType, WorkItemType
from localops.domain.models import Client, Location, Offer, OfferSpec
from localops.listings.normalize import phone_digits, read_hours, read_special_hours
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


def validate_payload(session: Session, item: WorkItem, raw: dict[str, Any]) -> tuple[dict[str, Any], list[Problem]]:
    """Returns the cleaned payload and its problems. A payload of the wrong shape raises ValidationError."""
    payload = PAYLOADS[item.type].model_validate(raw)
    client = Client.model_validate(session.get_one(ClientRow, item.client_id))
    if isinstance(payload, FixPayload):
        problems = _check_fix(payload, item)
    elif isinstance(payload, ReplyPayload):
        problems = _check_reply(session, payload, item, client)
    else:
        problems = _check_post(session, payload, item, client)
    return payload.model_dump(mode="json"), problems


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


def _check_reply(session: Session, payload: ReplyPayload, item: WorkItem, client: Client) -> list[Problem]:
    problems = check_reply(payload.text, client, item.context["theme"], item.context["decision"])
    others = texts_in_queue(session, item.client_id, [WorkItemType.REVIEW_REPLY])
    name = (item.context["author"].split() or [""])[0]
    return problems + _repeats(others, item.subject_key, payload.text, [name])


def _check_post(session: Session, payload: PostPayload, item: WorkItem, client: Client) -> list[Problem]:
    spec = OfferSpec.model_validate(item.context["offer"])
    places = [
        Location.model_validate(row)
        for row in session.scalars(select(LocationRow).where(LocationRow.client_id == item.client_id))
    ]
    place = next(p for p in places if p.location_id == item.location_id)
    offers = session.scalars(select(OfferRow).where(OfferRow.client_id == item.client_id))
    special = expected_special_hours([parse_offer(Offer.model_validate(row)) for row in offers])
    hours = special.get(place.location_id, {})
    facts = facts_for(spec, place, hours)
    problems = check_post(payload.text, client, spec, facts)
    problems += check_post_date(payload.post_date, spec, place, hours)
    all_facts = [facts_for(spec, p, special.get(p.location_id, {})) for p in places]
    others = texts_in_queue(session, item.client_id, POSTS)
    return problems + _repeats(others, item.subject_key, payload.text, shared_wording(spec, places, all_facts))


def _repeats(others: dict[str, str], key: str, text: str, ignore: list[str]) -> list[Problem]:
    others.pop(key, None)
    if not text or key not in find_repeats(others | {key: text}, ignore=ignore):
        return []
    return [Problem("repeated", "Too similar to another text")]
