"""Reads a review with rules and Claude, then applies the written policy."""

import hashlib
import json
import re
from collections.abc import MutableMapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from localops.domain.enums import Decision, Intent, RiskLevel, Theme
from localops.domain.plain_text import clean
from localops.llm.gateway import CallContext, Gateway, LlmFailure, explain
from localops.llm.prompts import data_block, load_prompt
from localops.reviews.signals import Signal, find_signals, may_speak_to_the_system, strong_places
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
    """Three separate answers: what to do (decision), what it is about (intents), and how serious it is (risk)."""

    decision: Decision
    risk_level: RiskLevel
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
    failure: str | None = None  # why a reading is missing, when one is
    trace: dict[str, Any] = field(default_factory=dict)  # every reading, the doubts, and any disagreement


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
            risk_level=risk_of([Intent.NO_CONTENT]),
            primary_theme=Theme.NO_TEXT,
            intents=[Intent.NO_CONTENT],
            reason=f"Rating only ({rating} stars, no text), so there is nothing to interpret",
            decided_by="rules",
        )
    signals = find_signals(text)
    cache = {} if cache is None else cache
    first = second = failure = None
    doubts: list[str] = []
    try:
        first, reused = _read(gateway, "classify_review", business, rating, text, context, cache)
        if doubts := find_doubts(first, signals, rating, text):
            second, reused = _read(gateway, "second_opinion", business, rating, text, context, cache)
    except LlmFailure as error:
        failure, reused = error.kind, False
    result = _decide(rating, text, signals, first, second, failure)
    result.reused = reused
    readings = [("classify_review", first), ("second_opinion", second)]
    result.trace |= {
        "readings": [_describe(gateway, task, reading) for task, reading in readings if reading],
        "doubts": doubts,
        "failure": failure,
    }
    if used := result.trace["readings"]:
        result.model, result.prompt_version = used[-1]["model"], used[-1]["prompt_version"]
    return result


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


def _describe(gateway: Gateway, task: str, reading: Reading) -> dict[str, Any]:
    return {
        "task": task,
        "model": gateway.model_for(task),
        "prompt_version": load_prompt(PROMPT).version,
        "decision": policy(reading.intents) if reading.intents else None,
        **reading.model_dump(mode="json", exclude={"primary_theme", "language"}),
    }


# --- Doubts ---------------------------------------------------------------------------------------


def _squash(value: str) -> str:
    return re.sub(r"\s+", " ", clean(value)).casefold()


def missing_evidence(reading: Reading, text: str) -> str | None:
    """What is wrong with the quotes, if anything. A serious claim needs words of its own from the review."""
    if not reading.intents or reading.intents == [Intent.NO_CONTENT]:
        return None
    if not reading.evidence:
        return "nothing in the review was quoted"
    if any(_squash(item.quote) not in _squash(text) for item in reading.evidence):
        return "a quote was not in the review"
    quoted = {item.intent for item in reading.evidence if _squash(item.quote)}
    serious = (Decision.ESCALATE_NOW, Decision.FLAG_FAKE)
    if bare := [intent for intent in reading.intents if policy([intent]) in serious and intent not in quoted]:
        return f"no quote supports {_labels(bare)}"
    return None


def find_doubts(reading: Reading, signals: list[Signal], rating: int, text: str) -> list[str]:
    """Reasons to read it again, more carefully. Empty means the first reading stands."""
    doubts = []
    if reading.certainty == "unclear":
        doubts.append("the first reading was unsure")
    if not reading.intents:
        doubts.append("no intent was found")
    if gap := missing_evidence(reading, text):
        doubts.append(gap)
    if missed := [s.intent for s in signals if s.intent not in reading.intents]:
        doubts.append(f"rules saw {_labels(missed)}")
    if (rating >= 4 and reading.tone == "negative") or (rating <= 2 and reading.tone == "positive"):
        doubts.append("the rating and the words disagree")
    return doubts


# --- The written policy ---------------------------------------------------------------------------


def policy(intents: list[Intent]) -> Decision:
    table = load_config("review_policy")["decisions"]
    return min((Decision(table[intent]) for intent in intents), key=lambda d: d.rank, default=Decision.NEEDS_HUMAN)


def risk_of(intents: list[Intent]) -> RiskLevel:
    """The most serious of the events in the review. Not knowing what it is about is never low risk."""
    table = load_config("review_policy")["risk"]
    return min((RiskLevel(table[intent]) for intent in intents), key=lambda r: r.rank, default=RiskLevel.MEDIUM)


def main_theme(intents: list[Intent], suggested: Theme) -> Theme:
    table = load_config("review_policy")["themes"]
    return next((Theme(theme) for intent, theme in table.items() if intent in intents), suggested)


HARMLESS = {Intent.PRAISE, Intent.MILD_COMPLAINT}


def overruled(
    rating: int, text: str, signals: list[Signal], first: Reading | None, second: Reading | None
) -> list[Signal]:
    """Strong words that are harmless here, as in 'the flavours exploded'. All of them, or none.

    Both readings have to be sure that a good rating is sincere praise, and both have to quote every one of the words.
    A reading that says nothing about a word may have missed it, and then the rule stands.
    """
    strong = [s for s in signals if s.strength == "strong"]
    steering = may_speak_to_the_system(text) or any(s.intent is Intent.MANIPULATION_ATTEMPT for s in signals)
    if not strong or steering or rating < 4:
        return []
    for reading in (first, second):
        if reading is None or reading.certainty != "clear" or reading.tone != "positive":
            return []
        if not reading.intents or not HARMLESS.issuperset(reading.intents) or missing_evidence(reading, text):
            return []
        if not _quotes_every_strong_word(reading, text):
            return []
    return strong


def _quotes_every_strong_word(reading: Reading, text: str) -> bool:
    plain = _squash(text)
    quotes = [_squash(item.quote) for item in reading.evidence]
    # A quote counts for the first place it fits, so for a word that comes twice the bare word is not enough.
    quoted = [(start := plain.find(quote), start + len(quote)) for quote in quotes]
    return all(any(a <= start and end <= b for a, b in quoted) for start, end in strong_places(plain))


def _decide(
    rating: int, text: str, signals: list[Signal], first: Reading | None, second: Reading | None, failure: str | None
) -> Analysis:
    """Rules and both readings can raise the decision. Only `overruled` can take a rule back."""
    final = second or first
    harmless = [] if failure else overruled(rating, text, signals, first, second)
    strong = [s.intent for s in signals if s.strength == "strong" and s not in harmless]
    views = [reading for reading in (first, second) if reading and reading.intents]
    conflict = len({policy(reading.intents) for reading in views}) > 1
    seen = final.intents if final else [s.intent for s in signals if s.strength == "weak"]
    intents = list(dict.fromkeys([*seen, *strong, *(first.intents if conflict and first else [])]))
    # Without any reading a weak signal is only a hint, so it is shown but does not decide.
    decision = policy(intents if final else strong)

    notes, trace = [], {"conflict": None}
    if conflict:
        named = " and ".join(policy(reading.intents).label for reading in views)
        trace["conflict"] = f"The two readings disagree: {named}. The more cautious one counts"
        notes.append(f"needs review: two readings disagree ({named})")
    elif second and (second.certainty == "unclear" or missing_evidence(second, text)):
        doubt = second.uncertainty_reason or missing_evidence(second, text) or "the meaning is unclear"
        notes.append(f"needs review: {doubt}")
    elif final and not final.intents:
        notes.append("needs review: no clear intent was found")
    if failure:
        missing = "a second reading did not run" if final else "the AI could not read this review"
        notes.append(f"needs review: {missing} ({explain(failure)})")
    risk = risk_of(intents)
    if notes:  # up to here every note is a reason for doubt
        decision = min(decision, Decision.NEEDS_HUMAN, key=lambda d: d.rank)
        risk = min(risk, RiskLevel.MEDIUM, key=lambda r: r.rank)
    if final and (unseen := [s for s in signals if s.strength == "strong" and s.intent not in final.intents]):
        words = ", ".join(f"'{s.matched}'" for s in unseen)
        notes.append(
            f"a rule knows {words}, and both readings found it harmless" if harmless else f"rule matched: {words}"
        )

    said = [f"{_labels(intents).capitalize()}. {final.summary.strip()}"] if final else []
    reason = " ".join([*said, f"({'; '.join(notes)})"] if notes and said else said or ["; ".join(notes).capitalize()])
    return Analysis(
        decision=decision,
        risk_level=risk,
        primary_theme=main_theme(intents, final.primary_theme if final else Theme.GENERAL),
        intents=intents,
        reason=reason,
        decided_by="failure" if failure else "second_opinion" if second else "first_reading",
        language=final.language if final else "none",
        evidence=[item.model_dump(mode="json") for item in final.evidence] if final else [],
        signals=[signal.as_dict() for signal in signals],
        failure=failure,
        trace=trace,
    )


def _labels(intents: list[Intent]) -> str:
    return ", ".join(intent.value.replace("_", " ") for intent in intents) or "unclear"
