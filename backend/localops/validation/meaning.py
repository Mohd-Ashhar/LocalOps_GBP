"""A second look by a small model for problems that word rules cannot see."""

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel

from localops.domain.enums import CheckState
from localops.domain.models import Client
from localops.llm.gateway import CallContext, Gateway, LlmFailure, explain
from localops.llm.prompts import data_block, load_prompt
from localops.settings import load_config
from localops.validation.text import Problem, brand_rules

TASK, PROMPT = "check_meaning", "check_meaning.v2"
BATCH = 10
Kind = Literal["banned_meaning", "unsupported_claim", "promise", "fault", "medical", "mismatch"]
# Problems that only this check reports. A text whose problems are all of these kinds has been read.
KINDS = {*get_args(Kind), "meaning"}
NOT_CHECKED = "not_checked"


class Verdict(BaseModel):
    id: int
    ok: bool
    kind: Kind | None
    what_to_change: str | None


class Verdicts(BaseModel):
    verdicts: list[Verdict]


def check_meaning(
    items: dict[str, dict[str, str]], client: Client, gateway: Gateway, context: CallContext
) -> dict[str, list[Problem]]:
    """`items` maps a key to {"text": ..., "source" or "review": ...}. Raises LlmFailure if it cannot check."""
    rules = brand_rules(client.client_id)
    results: dict[str, list[Problem]] = {}
    keys = list(items)
    for start in range(0, len(keys), BATCH):
        batch = keys[start : start + BATCH]
        payload = {
            "business_type": rules["business_type"],
            "healthcare": rules["healthcare"],
            "never_say": client.never_say,
            "items": [{"id": number, **items[key]} for number, key in enumerate(batch, start=1)],
        }
        answer = gateway.ask(TASK, load_prompt(PROMPT), data_block("items", payload), Verdicts, context)
        numbers = range(1, len(batch) + 1)
        # A number we never gave means that the answers may belong to other texts, so none of them count.
        lost = any(verdict.id not in numbers for verdict in answer.verdicts)
        for number, key in zip(numbers, batch, strict=True):
            results[key] = _read([] if lost else [verdict for verdict in answer.verdicts if verdict.id == number])
    return results


def _read(verdicts: list[Verdict]) -> list[Problem]:
    """A text passes on one clear answer only. An objection counts even when the same answer also says "ok"."""
    found = {
        verdict.kind or "meaning": verdict.what_to_change or "Needs a second look"
        for verdict in verdicts
        if verdict.kind or verdict.what_to_change or not verdict.ok
    }
    if found:
        return [Problem(kind, message) for kind, message in found.items()]
    return [] if len(verdicts) == 1 else [Problem(NOT_CHECKED, "The AI check gave no clear answer for this text")]


def unchecked(failure: LlmFailure) -> Problem:
    """A check that did not run is a problem to resolve, never a pass."""
    return Problem(NOT_CHECKED, f"The AI check for meaning did not run: {explain(failure.kind)}", failure.kind)


# --- What a saved text remembers about its check --------------------------------------------------


def state_of(problems: Iterable[dict[str, str]]) -> CheckState:
    codes = {problem["code"] for problem in problems}
    if not codes:
        return CheckState.PASSED
    return CheckState.NOT_CHECKED if codes == {NOT_CHECKED} else CheckState.FAILED


def rules_version(client: Client) -> str:
    """Changes with anything that could change the verdict on the same text: brand rules, prompt and model."""
    rules = [client.never_say, brand_rules(client.client_id), load_prompt(PROMPT).version, _model()]
    return _digest(rules)


def facts_version(question: dict[str, str]) -> str:
    """Changes with the review or the offer that the text was compared with."""
    return _digest({name: value for name, value in question.items() if name != "text"})


def checked_with(client: Client, question: dict[str, str], problems: Iterable[dict[str, str]]) -> dict[str, Any]:
    """Saved with the text, so that a later change to the rules cannot pass unnoticed."""
    known = {"rules": rules_version(client), "facts": facts_version(question), "at": datetime.now(UTC).isoformat()}
    if read_by_ai(problems):
        known |= {"model": _model(), "prompt": load_prompt(PROMPT).version}
    return known


def read_by_ai(problems: Iterable[dict[str, str]]) -> bool:
    """The AI only reads a text that broke no rule in code, so any other kind of problem means that it did not."""
    return all(problem["code"] in KINDS for problem in problems)


def _model() -> str:
    return load_config("models")["tasks"][TASK]["model"]


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
