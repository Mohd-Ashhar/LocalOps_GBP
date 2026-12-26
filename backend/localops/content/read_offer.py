"""A second reading of each offer by a small model, compared with what the code parsed.

Differences become a question for the client. The parsed version is always the one used.
"""

from typing import Literal

from pydantic import BaseModel

from localops.content.offers import WEEKDAYS, WEEKEND
from localops.domain.enums import OfferKind
from localops.domain.models import DAYS, OfferSpec
from localops.llm.gateway import CallContext, Gateway
from localops.llm.prompts import data_block, load_prompt

PROMPT = "extract_offer.v1"


class OfferReading(BaseModel):
    kind: OfferKind
    days: Literal["every_day", "weekdays_only", "weekends_only", "other"]
    conditions: list[str]


def compare(spec: OfferSpec, reading: OfferReading) -> list[str]:
    differences = []
    if reading.kind is not spec.kind:
        differences.append(f"Our type is '{_words(spec.kind)}', but it could also be '{_words(reading.kind)}'.")
    known = {tuple(WEEKDAYS): "weekdays_only", tuple(WEEKEND): "weekends_only", DAYS: "every_day"}
    parsed = known.get(tuple(spec.allowed_days), "other")
    if reading.days != parsed and spec.kind is not OfferKind.HOURS_NOTICE:
        differences.append(f"We plan posts for {_words(parsed)}, but the wording may mean {_words(reading.days)}.")
    # Conditions are quoted from the offer. Anything the offer does not say is ignored.
    for quote in reading.conditions:
        if quote.casefold() in spec.terms.casefold() and "only" in quote.casefold() and parsed == "every_day":
            differences.append(f"The condition '{quote}' may limit who or when, and the schedule does not use it.")
    return differences


def cross_check(spec: OfferSpec, gateway: Gateway, context: CallContext) -> list[str]:
    offer = {"title": spec.title, "details": spec.terms}
    reading = gateway.ask("extract_offer", load_prompt(PROMPT), data_block("offer", offer), OfferReading, context)
    return compare(spec, reading)


def _words(value: str) -> str:
    return value.replace("_", " ")
