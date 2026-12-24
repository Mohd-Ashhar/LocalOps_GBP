"""A second look by a small model for problems that word rules cannot see."""

from typing import Literal, get_args

from pydantic import BaseModel

from localops.domain.models import Client
from localops.llm.gateway import CallContext, Gateway, LlmFailure, explain
from localops.llm.prompts import data_block, load_prompt
from localops.validation.text import Problem, brand_rules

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
        answer = gateway.ask(
            "check_meaning", load_prompt("check_meaning.v1"), data_block("items", payload), Verdicts, context
        )
        by_id = {verdict.id: verdict for verdict in answer.verdicts}
        for number, key in enumerate(batch, start=1):
            verdict = by_id.get(number)
            if verdict is None:
                results[key] = [Problem(NOT_CHECKED, "The AI check gave no answer for this text")]
            elif verdict.ok:
                results[key] = []
            else:
                results[key] = [Problem(verdict.kind or "meaning", verdict.what_to_change or "Needs a second look")]
    return results


def unchecked(failure: LlmFailure) -> Problem:
    """A check that did not run is a problem to resolve, never a pass."""
    return Problem(NOT_CHECKED, f"The AI check for meaning did not run: {explain(failure.kind)}", failure.kind)
