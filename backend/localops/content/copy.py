"""Writes the words of each post. Which posts exist, and every fact in them, is already decided."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel

from localops.content.facts import Facts, check_post, facts_for
from localops.domain.enums import Cta, OfferKind
from localops.domain.models import Client, Location, OfferSpec, PostSlot
from localops.llm.gateway import CallContext, Gateway, LlmFailure
from localops.llm.prompts import data_block, load_prompt
from localops.settings import load_config
from localops.validation.meaning import check_meaning
from localops.validation.text import Problem, brand_rules, find_repeats

PROMPT = "write_posts.v1"
MAX_POSTS_PER_CALL = 8

REQUIRED = {
    OfferKind.PROMOTION: ["area", "offer_terms", "dates"],
    OfferKind.EVENT: ["area", "offer_terms", "dates"],
    OfferKind.HOURS_NOTICE: ["area", "hours", "dates"],
    OfferKind.PRODUCT: ["area"],
    OfferKind.GENERAL: ["area"],
}


class PostText(BaseModel):
    id: int
    text: str


class Posts(BaseModel):
    posts: list[PostText]


@dataclass
class PostDraft:
    slot: PostSlot
    text: str
    cta: Cta
    problems: list[Problem] = field(default_factory=list)


def cta_for(client_id: str, kind: OfferKind) -> Cta:
    choices = load_config("content")["cta_by_kind"][kind]
    return Cta(choices.get(client_id, choices["default"]))


def group_slots(slots: list[PostSlot]) -> list[list[PostSlot]]:
    """Posts for one offer in one week are written together, so the model can make them differ."""
    groups: dict[tuple, list[PostSlot]] = {}
    for slot in slots:
        groups.setdefault((slot.week, slot.offer_id, slot.angle), []).append(slot)
    return [
        slots[start : start + MAX_POSTS_PER_CALL]
        for _, slots in sorted(groups.items())
        for start in range(0, len(slots), MAX_POSTS_PER_CALL)
    ]


def write_posts(
    *,
    client: Client,
    spec: OfferSpec,
    slots: list[PostSlot],
    locations: dict[str, Location],
    special_hours: dict[str, dict[date, str]],
    gateway: Gateway,
    context: CallContext,
    existing: dict[str, str] | None = None,
) -> list[PostDraft]:
    """Writes, fills in the facts, checks, and rewrites once if needed."""
    existing = existing or {}
    facts = {
        s.location_id: facts_for(spec, locations[s.location_id], special_hours.get(s.location_id, {})) for s in slots
    }
    shared = shared_wording(spec, locations.values(), facts.values())
    drafts = _write(client, spec, slots, facts, [], existing, gateway, context)
    _check(drafts, client, spec, facts, existing, shared, gateway, context)

    failed = [draft for draft in drafts if draft.problems]
    if not failed:
        return drafts
    feedback = sorted({problem.message for draft in failed for problem in draft.problems})
    kept = existing | {key(d.slot): d.text for d in drafts if not d.problems}
    try:
        second = _write(client, spec, [d.slot for d in failed], facts, feedback, kept, gateway, context)
    except LlmFailure:
        return drafts  # keep the first version with its problems listed
    _check(second, client, spec, facts, kept, shared, gateway, context)
    better = {key(draft.slot): draft for draft in second}
    return [
        better[key(d.slot)] if d.problems and len(better[key(d.slot)].problems) <= len(d.problems) else d
        for d in drafts
    ]


def key(slot: PostSlot) -> str:
    return f"{slot.location_id}:{slot.offer_id}:{slot.post_date}"


def _write(
    client: Client,
    spec: OfferSpec,
    slots: list[PostSlot],
    facts: dict[str, Facts],
    feedback: list[str],
    existing: dict[str, str],
    gateway: Gateway,
    context: CallContext,
) -> list[PostDraft]:
    rules, config = brand_rules(client.client_id), load_config("content")
    cta = cta_for(client.client_id, spec.kind)
    openings = config["openings"]
    shift = slots[0].week - 1  # the same location gets a different way in each week
    available = list(facts[slots[0].location_id].placeholders())
    brief = {
        "business_name": client.client_name,
        "business_type": rules["business_type"],
        "brand_voice": client.brand_voice,
        "never_say": client.never_say,
        "max_emojis": rules["max_emojis"],
        "healthcare": rules["healthcare"],
        "offer_title": spec.title,
        "offer_details": spec.terms,
        "kind": spec.kind,
        "focus": slots[0].angle,
        "button": cta,
        "required_placeholders": REQUIRED[spec.kind],
        "optional_placeholders": [name for name in available if name not in REQUIRED[spec.kind]],
        "target_characters": config["post_target_characters"],
        "posts": [
            {"id": number, "start_with": openings[(number + shift) % len(openings)]}
            for number, _ in enumerate(slots, start=1)
        ],
    }
    if existing:
        brief["openings_already_used"] = sorted({" ".join(text.split()[:7]) for text in existing.values()})[:20]
    if feedback:
        brief["problems_in_the_last_drafts"] = feedback
    answer = gateway.ask("write_posts", load_prompt(PROMPT), data_block("brief", brief), Posts, context)
    by_id = {post.id: post.text for post in answer.posts}
    if missing := [number for number in range(1, len(slots) + 1) if not by_id.get(number, "").strip()]:
        raise LlmFailure("too_few_drafts", f"No text for {len(missing)} of {len(slots)} posts")
    return [
        PostDraft(slot, facts[slot.location_id].fill(by_id[number]), cta)
        for number, slot in enumerate(slots, start=1)
    ]


def _check(
    drafts: list[PostDraft],
    client: Client,
    spec: OfferSpec,
    facts: dict[str, Facts],
    existing: dict[str, str],
    shared: list[str],
    gateway: Gateway,
    context: CallContext,
) -> None:
    for draft in drafts:
        draft.problems = check_post(draft.text, client, spec, facts[draft.slot.location_id])
    repeats = find_repeats(existing | {key(d.slot): d.text for d in drafts}, ignore=shared)
    for draft in drafts:
        if key(draft.slot) in repeats:
            draft.problems.append(Problem("repeated", "Too similar to another post"))
    passed = {}
    for draft in drafts:
        if not draft.problems:
            known = facts[draft.slot.location_id]
            source = f"{spec.title}. {spec.terms} Valid: {known.dates}. Area: {known.area}"
            passed[key(draft.slot)] = {"text": draft.text, "source": source}
    if not passed:
        return
    try:
        meaning = check_meaning(passed, client, gateway, context)
    except LlmFailure:
        unchecked = Problem("not_checked", "The meaning check could not run. Read it carefully")
        meaning = {name: [unchecked] for name in passed}
    for draft in drafts:
        draft.problems += meaning.get(key(draft.slot), [])


def shared_wording(spec: OfferSpec, locations: Iterable[Location], facts: Iterable[Facts]) -> list[str]:
    """Wording that posts have to share, such as the offer terms. It does not count as repetition."""
    required = {value for item in facts for value in item.placeholders().values()}
    return sorted(required | {location.area for location in locations} | {spec.terms.rstrip(".")})
