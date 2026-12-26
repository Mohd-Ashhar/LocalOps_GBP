"""The facts a post may state, and the check that it states them correctly. Code only.

The same check runs on text from the model and on text a person has edited.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from localops.content.offers import words_for_an_ai
from localops.content.schedule import posting_days, validity_text
from localops.domain.enums import OfferKind
from localops.domain.models import Client, Location, OfferSpec
from localops.domain.wording import full_date, spoken_date
from localops.settings import load_config
from localops.validation.text import Problem, brand_rules, common_problems

MONTH = "january|february|march|april|may|june|july|august|september|october|november|december"
WEEKDAY = "mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?"
# "may" is left out on its own, because it is also an ordinary verb.
LOOSE_DATE = re.compile(
    rf"\b(?:{MONTH.replace('may|', '')}|{WEEKDAY}|today|tonight|tomorrow|yesterday"
    r"|(?:this|next|coming)\s+(?:week|weekend|month|year)|last\s+(?:day|chance|few\s+days))\b",
    re.I,
)
INVENTED_TERMS = re.compile(
    r"\bwhile\s+(?:stocks?|supplies|it)\s+lasts?\b|\blimited[\s-]+(?:time|stock|seats|slots|period|edition)\b"
    r"|\bfirst\s+come\b|\blowest\s+prices?\b|\bno\s+(?:minimum|conditions|strings)\b|\bstore-?wide\b|\beverything\b",
    re.I,
)
OFFER_WORDS = re.compile(
    r"(?<!feel )\bfree\b|\bdiscount\w*|\bsale\b|\bsav(?:e|ings?)\b|\bcomplimentary\b|\d\s*%", re.I
)
DIGITS = re.compile(r"\d+(?:[.:,]\d+)*")
# An offer that fits no other kind may have conditions we do not recognise, so it gets the client's exact words too.
NEEDS_TERMS = (OfferKind.PROMOTION, OfferKind.EVENT, OfferKind.GENERAL)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().rstrip(".").casefold()


@dataclass(frozen=True)
class Facts:
    """Ready-to-print facts. Code fills these in, so the model never writes a date, time or discount."""

    area: str
    offer_terms: str
    dates: str | None  # None for a product: its dates say when to promote it, not when it stops being sold
    end_date: str | None
    hours: str | None

    def placeholders(self) -> dict[str, str]:
        names = ("area", "offer_terms", "dates", "end_date", "hours")
        return {name: value for name in names if (value := getattr(self, name))}

    def fill(self, template: str) -> str:
        for name, value in self.placeholders().items():
            # Avoid a double full stop when the client's wording already ends with one.
            if value.endswith("."):
                template = template.replace(f"{{{name}}}.", value)
            template = template.replace(f"{{{name}}}", value)
        return template.strip()


def facts_for(spec: OfferSpec, location: Location, special: dict[date, str]) -> Facts:
    dated = spec.kind is not OfferKind.PRODUCT
    hours = _one_answer(spec, special) if spec.kind is OfferKind.HOURS_NOTICE else None
    if spec.kind is OfferKind.HOURS_NOTICE and hours is None:
        dated = False  # different hours on different days, or closed: only the client's own words say it right
    return Facts(
        area=location.area,
        offer_terms=spec.terms,
        dates=validity_text(spec, location, special) if dated else None,
        end_date=spoken_date(spec.end_date) if dated else None,
        hours=hours,
    )


def _one_answer(spec: OfferSpec, special: dict[date, str]) -> str | None:
    """'10:00 to 18:00' when the notice gives the same opening times for every one of its days."""
    length = (spec.end_date - spec.start_date).days + 1
    times = {special.get(spec.start_date + timedelta(days=n)) for n in range(length)}
    only = times.pop() if len(times) == 1 else None
    return only.replace("-", " to ") if only and only != "closed" else None


def check_post(text: str, client: Client, spec: OfferSpec, facts: Facts) -> list[Problem]:
    problems = common_problems(text, client, load_config("content")["post_max_characters"])
    if not text.strip():
        return problems
    plain = _plain(text)
    source = f"{spec.title} {spec.terms}"

    if facts.area.casefold() not in plain:
        problems.append(Problem("area", f"Does not mention {facts.area}"))
    if spec.kind in NEEDS_TERMS and _plain(facts.offer_terms) not in plain:
        problems.append(Problem("offer_terms", f"Must include the offer wording exactly: '{facts.offer_terms}'"))
    if spec.kind in NEEDS_TERMS and not _any_in(plain, facts.dates, facts.end_date):
        problems.append(Problem("dates", f"Must say when it applies: '{facts.dates}' or '{facts.end_date}'"))
    if spec.kind is OfferKind.HOURS_NOTICE and not facts.hours and _plain(facts.offer_terms) not in plain:
        problems.append(Problem("offer_terms", f"Must give the client's wording exactly: '{facts.offer_terms}'"))
    if spec.kind is OfferKind.HOURS_NOTICE and facts.hours and not _all_in(plain, facts.hours, facts.dates):
        problems.append(Problem("hours", f"Must state the hours and date: '{facts.hours}', '{facts.dates}'"))

    one_day = facts.dates if facts.dates and " to " not in facts.dates else None
    if one_day and (
        found := re.search(rf"\b(?:from|until|till|by|before|starting)\s+{re.escape(_plain(one_day))}", plain)
    ):
        problems.append(Problem("one_day", f"'{found[0]}' sounds longer than one day. Say 'on {one_day}'"))

    if facts.dates and " to " in facts.dates and f"between {_plain(facts.dates)}" in plain:
        problems.append(Problem("dates_wording", f"Say 'from {facts.dates}', not 'between {facts.dates}'"))

    if facts.end_date and re.search(rf"\bbefore\s+{re.escape(_plain(facts.end_date))}", plain) and not one_day:
        problems.append(Problem("last_day", f"The offer still runs on {facts.end_date}. Say 'until' or 'ends on'"))

    # Take out the approved facts. Whatever is left must not add a figure, a date or a condition.
    rest = plain
    for fact in sorted((v for v in facts.placeholders().values() if v), key=len, reverse=True):
        rest = rest.replace(_plain(fact), " ")
    allowed = set() if spec.kind in NEEDS_TERMS else set(DIGITS.findall(source))
    if unknown := [number for number in DIGITS.findall(rest) if number not in allowed]:
        problems.append(Problem("number", f"States a figure that is not in the offer: {', '.join(unknown)}"))
    if found := LOOSE_DATE.search(rest):
        problems.append(Problem("loose_date", f"'{found[0]}' is a date we have not checked. Use the offer dates"))
    if (found := INVENTED_TERMS.search(rest)) and found[0] not in source.casefold():
        problems.append(Problem("invented_terms", f"'{found[0]}' is not part of the offer"))
    if (found := OFFER_WORDS.search(rest)) and not OFFER_WORDS.search(source):
        problems.append(Problem("invented_offer", f"'{found[0]}' suggests a deal the offer does not include"))
    for topic in brand_rules(client.client_id)["topics_only_when_relevant"]:
        if topic in plain and topic not in source.casefold():
            problems.append(Problem("off_topic", f"Mentions the {topic}, which this offer is not about"))
    return problems


def check_post_date(day: date, spec: OfferSpec, location: Location, special: dict[date, str]) -> list[Problem]:
    if day in posting_days(spec, location, special):
        return []
    return [Problem("post_date", f"{full_date(day)} does not suit this offer, or {location.name} is closed that day")]


def check_still_offered(planned: OfferSpec, now: OfferSpec | None, location: Location) -> list[Problem]:
    """The calendar and the locations can change after a post was planned. The post was written for the old facts."""
    problems = []
    if not location.is_open:
        problems.append(
            Problem("location_closed", f"{location.name} is {location.status_words} in the client record")
        )
    if found := words_for_an_ai(planned):
        problems.append(Problem("instructions", f"'{found}' in the offer reads as an instruction to an AI"))
    if now is None:
        return [*problems, Problem("offer_withdrawn", "The client has withdrawn this offer. Reject this post")]
    names = {"title": "title", "terms": "wording", "start_date": "start date", "end_date": "end date"}
    if changed := [words for name, words in names.items() if getattr(planned, name) != getattr(now, name)]:
        message = f"The client has changed this offer ({', '.join(changed)}). Run the post plan again"
        problems.append(Problem("offer_changed", message))
    if location.location_id not in now.location_ids:
        problems.append(Problem("offer_location", f"The offer no longer includes {location.name}"))
    return problems


def _any_in(text: str, *facts: str | None) -> bool:
    return any(_plain(fact) in text for fact in facts if fact)


def _all_in(text: str, *facts: str | None) -> bool:
    return all(fact and _plain(fact) in text for fact in facts)
