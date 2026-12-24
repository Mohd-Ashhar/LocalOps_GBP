"""Drafts replies. Every unreplied review gets one, and none is sent without a human."""

from dataclasses import dataclass, field, replace

from pydantic import BaseModel

from localops.domain.enums import Decision
from localops.domain.models import Client, Review
from localops.llm.gateway import CallContext, Gateway, LlmFailure
from localops.llm.prompts import data_block, load_prompt
from localops.reviews.classify import Analysis
from localops.validation.meaning import NOT_CHECKED, check_meaning, unchecked
from localops.validation.text import Problem, brand_rules, check_reply, find_repeats

PROMPT = "draft_reply.v1"
MAX_DRAFTS_PER_CALL = 8
MAX_REWRITES = 2

MODES = {
    Decision.AUTO_APPROVE: "standard",
    Decision.NEEDS_HUMAN: "careful",
    Decision.ESCALATE_NOW: "holding",
    Decision.FLAG_FAKE: "neutral",
}
HEALTHCARE_RULE = (
    "Write as if you do not know whether the reviewer has ever been to the clinic, because a reply must not"
    " confirm that anyone is a patient. Never accept a detail from the review as true: not a wait, a price they"
    " paid, a cleaning, an explanation or how something went. Do not mention visits, appointments, treatments,"
    " dentists or results, even to thank them. Thank them only for their words or feedback. For a complaint, speak"
    " about the subject in general, such as 'We know that waiting is frustrating' or 'We understand that cost"
    " matters'. Make no promise about any clinical outcome."
)


class Drafts(BaseModel):
    replies: list[str]


@dataclass
class Draft:
    review_id: str
    text: str
    problems: list[Problem] = field(default_factory=list)
    template: str = ""  # as the model wrote it, without the reviewer's name

    @property
    def needs_rewrite(self) -> bool:
        """New words cannot help when the only problem is that a check did not run."""
        return any(problem.code != NOT_CHECKED for problem in self.problems)

    def beats(self, other: "Draft") -> bool:
        return len(self.problems) <= len(other.problems)


@dataclass(frozen=True)
class Group:
    """Reviews that say the same thing. One request writes a different reply for each."""

    client: Client
    decision: Decision
    theme: str
    rating: int
    text: str
    reviews: tuple[Review, ...]


def group_reviews(client: Client, items: list[tuple[Review, Analysis]]) -> list[Group]:
    buckets: dict[tuple, list[Review]] = {}
    for review, analysis in items:
        key = (analysis.decision, analysis.primary_theme.value, review.rating, review.text)
        buckets.setdefault(key, []).append(review)
    groups = []
    for (decision, theme, rating, text), reviews in buckets.items():
        for start in range(0, len(reviews), MAX_DRAFTS_PER_CALL):
            groups.append(
                Group(client, decision, theme, rating, text, tuple(reviews[start : start + MAX_DRAFTS_PER_CALL]))
            )
    return groups


def fill_name(text: str, review: Review) -> str:
    """The name is added here, so it is never sent to the model."""
    first = review.author.split()[0] if review.author.split() else ""
    if first.isalpha():
        return text.replace("{first_name}", first)
    return text.replace("{first_name}, ", "").replace("{first_name}", "there")


def draft_replies(
    group: Group, gateway: Gateway, context: CallContext, existing: dict[str, str] | None = None
) -> list[Draft]:
    """Writes, checks, and rewrites what failed. Remaining problems stay attached for the human."""
    existing = existing or {}
    texts = _write(group, len(group.reviews), [], gateway, context)
    drafts = [_draft(review, text) for review, text in zip(group.reviews, texts, strict=True)]
    _check(drafts, group, gateway, context, existing)

    reviews = {review.review_id: review for review in group.reviews}
    for _ in range(MAX_REWRITES):
        failed = [draft for draft in drafts if draft.needs_rewrite]
        if not failed:
            break
        try:
            texts = _write(group, len(failed), failed, gateway, context)
        except LlmFailure:
            break  # keep the last version with its problems listed
        rewritten = [_draft(reviews[old.review_id], text) for old, text in zip(failed, texts, strict=True)]
        kept = {d.review_id: d.text for d in drafts if not d.problems}
        _check(rewritten, group, gateway, context, existing | kept)
        better = {new.review_id: new for new, old in zip(rewritten, failed, strict=True) if new.beats(old)}
        drafts = [better.get(draft.review_id, draft) for draft in drafts]
    return drafts


def _draft(review: Review, template: str) -> Draft:
    return Draft(review.review_id, fill_name(template, review), template=template)


def _write(group: Group, count: int, rejected: list[Draft], gateway: Gateway, context: CallContext) -> list[str]:
    rules = brand_rules(group.client.client_id)
    brief = {
        "business_name": group.client.client_name,
        "business_type": rules["business_type"],
        "brand_voice": group.client.brand_voice,
        "never_say": group.client.never_say,
        "mode": MODES[group.decision],
        "drafts_needed": count,
        "max_characters": rules["reply_max_characters"] - 30,  # leaves room for a name
        "max_emojis": rules["max_emojis"] if group.decision is Decision.AUTO_APPROVE else 0,
        "may_use_first_name": rules["use_first_name"],
        "extra_rules": [HEALTHCARE_RULE] if rules["healthcare"] else [],
    }
    if rejected:
        brief["rejected_drafts"] = [draft.template for draft in rejected]
        brief["why_they_were_rejected"] = sorted({p.message for draft in rejected for p in draft.problems})
        context = replace(context, is_rewrite=True)
    review = {"star_rating": group.rating, "text": group.text or "(rating only, no text)"}
    user = f"{data_block('brief', brief)}\n\n{data_block('review', review)}"
    replies = [
        text.strip() for text in gateway.ask("draft_reply", load_prompt(PROMPT), user, Drafts, context).replies
    ]
    if len(replies) < count:
        raise LlmFailure("too_few_drafts", f"Asked for {count} drafts and received {len(replies)}")
    return replies[:count]


def reply_to_check(text: str, review_text: str) -> dict[str, str]:
    """What the meaning check is given for one reply."""
    return {"text": text, "review": review_text or "(no text)"}


def _check(
    drafts: list[Draft], group: Group, gateway: Gateway, context: CallContext, existing: dict[str, str]
) -> None:
    for draft in drafts:
        draft.problems = check_reply(draft.text, group.client, group.theme, group.decision)
    names = [review.author.split()[0] for review in group.reviews if review.author.split()]
    every = existing | {draft.review_id: draft.text for draft in drafts}
    repeats = find_repeats(every, ignore=names)
    for draft in drafts:
        if draft.review_id in repeats:
            draft.problems.append(Problem("repeated", "Too similar to another reply"))
    # The paid check only runs on text that passed the free ones.
    passed = {d.review_id: reply_to_check(d.text, group.text) for d in drafts if not d.problems}
    if not passed:
        return
    try:
        meaning = check_meaning(passed, group.client, gateway, context)
    except LlmFailure as failure:
        meaning = {key: [unchecked(failure)] for key in passed}
    for draft in drafts:
        draft.problems += meaning.get(draft.review_id, [])


def reason_for_csv(decision: Decision, reason: str, text: str, problems: list[dict[str, str]]) -> str:
    """The `reason` column: why this decision, and what the reader must do with the draft."""
    notes = {
        Decision.ESCALATE_NOW: "HOLD: do not send this draft until the escalation owner clears it",
        Decision.FLAG_FAKE: "Looks fake or spam: report it to Google first. Use the draft only if it stays up",
        Decision.NEEDS_HUMAN: "A person should check this before replying",
        Decision.AUTO_APPROVE: "Safe for one-click approval",
    }
    parts = [reason.rstrip("."), notes[decision]]
    if not text:
        parts.append("No draft could be written, so a person needs to write the reply")
    elif problems:
        parts[1] = notes[decision] if decision is not Decision.AUTO_APPROVE else "Standard reply"
        parts.append("Draft needs editing: " + "; ".join(p["message"].rstrip(".") for p in problems))
    return ". ".join(parts) + "."
