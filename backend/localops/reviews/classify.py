"""Reads a review with rules and Claude, then applies the written policy."""

import hashlib
import json
import re
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from localops.domain.enums import Decision, Intent, Theme
from localops.llm.gateway import CallContext, Gateway, LlmFailure
from localops.llm.prompts import data_block, load_prompt
from localops.reviews.signals import Signal, find_signals
from localops.settings import load_config

PROMPT = "classify_review.v2"


class Evidence(BaseModel):
    quote: str
    intent: Intent


class Reading(BaseModel):
    """What the model reports. It does not choose the decision."""

    evidence: list[Evidence]
    intents: list[Intent]
    primary_theme: Theme
    tone: Literal["positive", "mixed", "negative", "neutral"]
    language: Literal["english", "hinglish", "hindi", "other", "none"]
    certainty: Literal["clear", "unclear"]
    uncertainty_reason: str | None
    summary: str


@dataclass
class Analysis:
    decision: Decision
    primary_theme: Theme
    intents: list[Intent]
    reason: str
    decided_by: str  # rules, first_reading, second_opinion or failure
    language: str = "none"
    evidence: list[dict[str, str]] = field(default_factory=list)
    signals: list[dict[str, str]] = field(default_factory=list)
    model: str | None = None
    prompt_version: str | None = None
    reused: bool = False
    failure: str | None = None  # why the model gave no answer, when it did not


def analyse(
    *,
    business: dict[str, str],  # name and type
    rating: int,
    text: str,
    gateway: Gateway,
    context: CallContext,
    cache: MutableMapping[str, dict[str, Any]] | None = None,
) -> Analysis:
    if not text.strip():
        return Analysis(
            decision=policy([Intent.NO_CONTENT]),
            primary_theme=Theme.NO_TEXT,
            intents=[Intent.NO_CONTENT],
            reason=f"Rating only ({rating} stars, no text), so there is nothing to interpret",
            decided_by="rules",
        )
    signals = find_signals(text)
    cache = {} if cache is None else cache
    try:
        first, reused = _read(gateway, "classify_review", business, rating, text, context, cache)
        doubts = find_doubts(first, signals, rating, text)
        if not doubts:
            return _decide(first, None, signals, gateway, reused)
        second, reused = _read(gateway, "second_opinion", business, rating, text, context, cache)
    except LlmFailure as failure:
        return _without_model(signals, failure)
    return _decide(first, second, signals, gateway, reused, text)


def _read(
    gateway: Gateway,
    task: str,
    business: dict[str, str],
    rating: int,
    text: str,
    context: CallContext,
    cache: MutableMapping[str, dict[str, Any]],
) -> tuple[Reading, bool]:
    """Identical input gets the model's own earlier answer. Labels are never involved."""
    prompt = load_prompt(PROMPT)
    review = {"star_rating": rating, "text": text}
    settings = [task, gateway.model_for(task), gateway.effort_for(task), prompt.version]
    identity = json.dumps([*settings, business, review], sort_keys=True)
    key = hashlib.sha256(identity.encode()).hexdigest()
    if (stored := cache.get(key)) is not None:
        return Reading.model_validate(stored), True
    user = f"{data_block('business', business)}\n\n{data_block('review', review)}"
    reading = gateway.ask(task, prompt, user, Reading, context)
    cache[key] = reading.model_dump(mode="json")
    return reading, False


def _squash(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def quotes_are_real(reading: Reading, text: str) -> bool:
    return all(_squash(item.quote) in _squash(text) for item in reading.evidence)


def find_doubts(reading: Reading, signals: list[Signal], rating: int, text: str) -> list[str]:
    """Reasons to read it again, more carefully. Empty means the first reading stands."""
    doubts = []
    if reading.certainty == "unclear":
        doubts.append("the first reading was unsure")
    if not reading.intents:
        doubts.append("no intent was found")
    if not quotes_are_real(reading, text):
        doubts.append("a quote was not in the review")
    if missed := [s.intent.value for s in signals if s.intent not in reading.intents]:
        doubts.append(f"rules saw {', '.join(missed)}")
    if (rating >= 4 and reading.tone == "negative") or (rating <= 2 and reading.tone == "positive"):
        doubts.append("the rating and the words disagree")
    return doubts


def policy(intents: list[Intent]) -> Decision:
    table = load_config("review_policy")["decisions"]
    return min((Decision(table[intent]) for intent in intents), key=lambda d: d.rank, default=Decision.NEEDS_HUMAN)


def main_theme(intents: list[Intent], suggested: Theme) -> Theme:
    table = load_config("review_policy")["themes"]
    return next((Theme(theme) for intent, theme in table.items() if intent in intents), suggested)


def _decide(
    first: Reading,
    second: Reading | None,
    signals: list[Signal],
    gateway: Gateway,
    reused: bool,
    text: str = "",
) -> Analysis:
    final = second or first
    floor = [s.intent for s in signals if s.strength == "strong"]
    intents = list(dict.fromkeys([*final.intents, *floor]))
    decision = policy(intents)
    notes = []

    if second is not None:
        first_decision = policy(first.intents)
        if first_decision is Decision.ESCALATE_NOW and decision is not Decision.ESCALATE_NOW:
            # Either reading is enough to escalate. A needless escalation is cheaper than a missed one.
            decision = Decision.ESCALATE_NOW
            intents = list(dict.fromkeys([*intents, *first.intents]))
            notes.append("one of two readings saw a serious risk")
        elif second.certainty == "unclear" or not quotes_are_real(second, text):
            decision = min(decision, Decision.NEEDS_HUMAN, key=lambda d: d.rank)
            notes.append(f"needs review: {second.uncertainty_reason or 'the meaning is unclear'}")

    if not final.intents:
        notes.append("needs review: no clear intent was found")
    if unseen := [s for s in signals if s.strength == "strong" and s.intent not in final.intents]:
        notes.append("rule matched: " + ", ".join(f"'{s.matched}'" for s in unseen))

    labels = ", ".join(intent.value.replace("_", " ") for intent in intents) or "unclear"
    reason = f"{labels.capitalize()}. {final.summary.strip()}"
    if notes:
        reason = f"{reason} ({'; '.join(notes)})"
    task = "second_opinion" if second is not None else "classify_review"
    return Analysis(
        decision=decision,
        primary_theme=main_theme(intents, final.primary_theme),
        intents=intents,
        reason=reason,
        decided_by="second_opinion" if second is not None else "first_reading",
        language=final.language,
        evidence=[item.model_dump(mode="json") for item in final.evidence],
        signals=[{"intent": s.intent, "strength": s.strength, "matched": s.matched} for s in signals],
        model=gateway.model_for(task),
        prompt_version=load_prompt(PROMPT).version,
        reused=reused,
    )


def _without_model(signals: list[Signal], failure: LlmFailure) -> Analysis:
    """The model gave no usable answer. Rules can still escalate; otherwise a person decides."""
    intents = [s.intent for s in signals]
    strong = [s.intent for s in signals if s.strength == "strong"]
    decision = min(policy(strong), Decision.NEEDS_HUMAN, key=lambda d: d.rank)
    return Analysis(
        decision=decision,
        primary_theme=Theme.GENERAL,
        intents=intents,
        reason=f"Needs review: the AI could not read this review ({failure.kind.replace('_', ' ')})",
        decided_by="failure",
        failure=failure.kind,
        signals=[{"intent": s.intent, "strength": s.strength, "matched": s.matched} for s in signals],
    )
