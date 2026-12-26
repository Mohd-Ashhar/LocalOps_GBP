"""Writes the words of each post. Which posts exist, and every fact in them, is already decided."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date

from pydantic import BaseModel

from localops.content.facts import Facts, check_post, facts_for
from localops.domain.enums import Cta, OfferKind
from localops.domain.models import Client, Location, OfferSpec, PostSlot
from localops.llm.gateway import CallContext, Gateway, LlmFailure
from localops.llm.prompts import data_block, load_prompt
from localops.settings import load_config
from localops.validation.meaning import NOT_CHECKED, check_meaning, unchecked
from localops.validation.text import Problem, brand_rules, find_repeats

PROMPT = "write_posts.v2"
MAX_POSTS_PER_CALL = 8
MAX_REWRITES = 2

# In the last post for an offer, `end_date` takes the place of `dates`.
REQUIRED = {
    OfferKind.PROMOTION: ["area", "offer_terms", "dates"],
    OfferKind.EVENT: ["area", "offer_terms", "dates"],
    OfferKind.HOURS_NOTICE: ["area", "hours", "dates"],
    OfferKind.PRODUCT: ["area"],
    OfferKind.GENERAL: ["area", "offer_terms", "dates"],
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
    template: str = ""  # as the model wrote it, before code filled in the facts

    @property
    def needs_rewrite(self) -> bool:
        """New words cannot help when the only problem is that a check did not run."""
        return any(problem.code != NOT_CHECKED for problem in self.problems)

    def beats(self, other: "PostDraft") -> bool:
        return len(self.problems) <= len(other.problems)


def cta_for(client_id: str, kind: OfferKind) -> Cta:
    choices = load_config("content")["cta_by_kind"][kind]
    return Cta(choices.get(client_id, choices["default"]))


def buttons_for(client_id: str, kind: OfferKind) -> list[Cta]:
    """Every button that suits this kind of offer. The first is the one we would choose."""
    return list(dict.fromkeys([cta_for(client_id, kind), *map(Cta, load_config("content")["cta_always"])]))


def check_button(cta: Cta, client_id: str, kind: OfferKind) -> list[Problem]:
    allowed = buttons_for(client_id, kind)
    if cta in allowed:
        return []
    return [Problem("button", f"'{cta}' does not suit this offer. Use {' or '.join(allowed)}")]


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
    """Writes, fills in the facts, checks, and rewrites what failed."""
    existing = existing or {}
    facts = {
        s.location_id: facts_for(spec, locations[s.location_id], special_hours.get(s.location_id, {})) for s in slots
    }
    shared = shared_wording(spec, locations.values(), facts.values())
    drafts = _write(client, spec, slots, facts, [], existing, gateway, context)
    _check(drafts, client, spec, facts, existing, shared, gateway, context)

    for _ in range(MAX_REWRITES):
        failed = [draft for draft in drafts if draft.needs_rewrite]
        if not failed:
            break
        kept = existing | {key(d.slot): d.text for d in drafts if not d.problems}
        try:
            rewritten = _write(client, spec, [d.slot for d in failed], facts, failed, kept, gateway, context)
        except LlmFailure:
            break  # keep the last version with its problems listed
        _check(rewritten, client, spec, facts, kept, shared, gateway, context)
        better = {key(new.slot): new for new, old in zip(rewritten, failed, strict=True) if new.beats(old)}
        drafts = [better.get(key(draft.slot), draft) for draft in drafts]
    return drafts


def key(slot: PostSlot) -> str:
    return f"{slot.location_id}:{slot.offer_id}:{slot.post_date}"


def _write(
    client: Client,
    spec: OfferSpec,
    slots: list[PostSlot],
    facts: dict[str, Facts],
    rejected: list[PostDraft],
    existing: dict[str, str],
    gateway: Gateway,
    context: CallContext,
) -> list[PostDraft]:
    rules, config = brand_rules(client.client_id), load_config("content")
    cta = cta_for(client.client_id, spec.kind)
    left_out = config["healthcare_leaves_out"] if rules["healthcare"] else []
    openings = [opening for opening in config["openings"] if opening not in left_out]
    shift = slots[0].week - 1  # the same location gets a different way in each week
    ending = slots[0].angle == config["angles"]["last"]
    required = ["end_date" if ending and name == "dates" else name for name in REQUIRED[spec.kind]]
    if spec.kind is OfferKind.HOURS_NOTICE and not facts[slots[0].location_id].hours:
        required = ["area", "offer_terms"]
    # Giving the dates twice in one post reads badly, so only one of the two is offered.
    hidden = {"dates" if ending else "end_date", *required}
    optional = [name for name in facts[slots[0].location_id].placeholders() if name not in hidden]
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
        "required_placeholders": required,
        "optional_placeholders": optional,
        "one_day_only": spec.kind is OfferKind.EVENT and " to " not in (facts[slots[0].location_id].dates or ""),
        "target_characters": config["post_target_characters"],
        "posts": [
            {"id": number, "start_with": openings[(number + shift) % len(openings)]}
            for number, _ in enumerate(slots, start=1)
        ],
    }
    if existing:
        brief["openings_already_used"] = sorted({" ".join(text.split()[:7]) for text in existing.values()})[:20]
    if rejected:
        brief["rejected_drafts"] = [draft.template for draft in rejected]
        brief["why_they_were_rejected"] = sorted({p.message for draft in rejected for p in draft.problems})
        context = replace(context, is_rewrite=True)
    answer = gateway.ask("write_posts", load_prompt(PROMPT), data_block("brief", brief), Posts, context)
    by_id = {post.id: post.text for post in answer.posts}
    if missing := [number for number in range(1, len(slots) + 1) if not by_id.get(number, "").strip()]:
        raise LlmFailure("too_few_drafts", f"No text for {len(missing)} of {len(slots)} posts")
    return [
        PostDraft(slot, facts[slot.location_id].fill(by_id[number]), cta, template=by_id[number])
        for number, slot in enumerate(slots, start=1)
    ]


def post_to_check(text: str, spec: OfferSpec, known: Facts) -> dict[str, str]:
    """What the meaning check is given for one post."""
    valid = f" Valid: {known.dates}." if known.dates else ""
    return {"text": text, "source": f"{spec.title}. {spec.terms}{valid} Area: {known.area}"}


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
    passed = {key(d.slot): post_to_check(d.text, spec, facts[d.slot.location_id]) for d in drafts if not d.problems}
    if not passed:
        return
    try:
        meaning = check_meaning(passed, client, gateway, context)
    except LlmFailure as failure:
        meaning = {name: [unchecked(failure)] for name in passed}
    for draft in drafts:
        draft.problems += meaning.get(key(draft.slot), [])


def shared_wording(spec: OfferSpec, locations: Iterable[Location], facts: Iterable[Facts]) -> list[str]:
    """Wording that posts have to share, such as the offer terms. It does not count as repetition."""
    required = {value for item in facts for value in item.placeholders().values()}
    return sorted(required | {location.area for location in locations} | {spec.terms.rstrip(".")})
