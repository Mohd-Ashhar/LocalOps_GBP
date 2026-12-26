"""Turns free-text offers into checkable fields. Code only: nothing here is guessed."""

import re
from datetime import date, timedelta

from localops.domain.enums import OfferKind
from localops.domain.hours import RANGE, days_between, plain_times, read_range
from localops.domain.models import DAYS, Offer, OfferSpec
from localops.settings import load_config
from localops.validation.text import instruction_in

WEEKDAYS, WEEKEND = list(DAYS[:5]), list(DAYS[5:])
MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1
    )
}

# --- What kind of offer it is ---------------------------------------------------------------------

_AMOUNT = r"(?:rs\.?|inr|₹)\s*\d[\d,]*"
DISCOUNT = re.compile(
    rf"\d\s*(?:%|per\s?cent)\s*(?:off|discount|cash\s?back)|{_AMOUNT}(?:/-)?\s*off|\b(?:at|for|just|only)\s+{_AMOUNT}"
    r"|\bhalf[\s-](?:price|off)\b|\bbuy\s+(?:\d|one|two|any)\b.{0,40}\bget\b|\b(?:\d|one|two)[\s-]for[\s-](?:\d|one)\b"
    r"|\b\d\s*\+\s*\d\b|\bbogo\b|\bcash\s?back\b|\bdiscount(?:s|ed)?\b|\bcomplimentary\b"
    r"|(?<![-\w])(?<!sugar )(?<!gluten )(?<!dairy )(?<!feel )free\b",
    re.I,
)
PRODUCT = re.compile(r"\bnew\b(?!\s+year)|\b(?:launch|range|arrivals?)\b", re.I)
EVENT = re.compile(r"\b(camp|event|workshop|walk-ins?|open day)\b", re.I)
# These words are also used for other things, so they only count when the offer names no discount.
MAYBE_EVENT = re.compile(
    r"(?<!first )(?<!world )(?<!first-)(?<!world-)\bclass(?:es)?\b"
    r"|\b(?:masterclass|tasting|concert|gig|open\s+mic|quiz|screening|exhibition|meet-?up|webinar|contest|competition|live\s+(?:music|band))\b",
    re.I,
)
HOURS_TITLE = re.compile(r"(?<!happy )\bhours\b|\btimings?\b|\bclosed\b|\bclosure\b", re.I)

# --- Opening hours for single dates ---------------------------------------------------------------

_MONTH = rf"(?P<month>{'|'.join(MONTHS)})[a-z]*\.?"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_SEVERAL = rf"{_DAY}(?:\s*(?:,|&|and|-|–|to)\s*{_DAY})*"
DATES = re.compile(
    rf"\b(?P<before>{_SEVERAL})\s+(?:of\s+)?{_MONTH}(?![a-z])"
    rf"|\b{_MONTH.replace('month', 'month2')}\s+(?P<after>{_SEVERAL})\b(?!:)"
)
OPENS = re.compile(r"\b(?:open|hours|timings?|working)\b")
SHUT = re.compile(r"\b(?:closed|shut)\b")


def parse_special_hours(offer: Offer) -> dict[str, str]:
    """Reads 'All stores open 10:00-18:00 on 1 Jan' as {'2027-01-01': '10:00-18:00'}, and 'Closed on 26 January' too.

    Only a sentence with one meaning counts. Anything else is left for a person to ask about.
    """
    if EVENT.search(f"{offer.title}. {offer.details}") and not HOURS_TITLE.search(offer.title):
        return {}  # the times of an event are not the opening hours of the store
    found: dict[str, str] = {}
    about_hours = bool(HOURS_TITLE.search(offer.title))
    for sentence in [offer.title, *re.split(r"\.(?!\d)|[;\n]", plain_times(offer.details))]:
        text = plain_times(sentence)
        ranges = {read_range(match) for match in RANGE.finditer(_without_dates(text))}
        shut = bool(SHUT.search(text))
        if shut == bool(ranges) or len(ranges) > 1 or None in ranges:
            continue
        if not (shut or about_hours or OPENS.search(text)):
            continue
        days = _dates_in(text, offer)
        if not days and offer.start_date == offer.end_date and not DATES.search(text):
            days = [offer.start_date]
        for day in days:
            found[day.isoformat()] = "closed" if shut else next(iter(ranges))
    return found


def _without_dates(text: str) -> str:
    """'10 to 15 Jan' is no opening time."""
    return DATES.sub(" ", text)


def _dates_in(text: str, offer: Offer) -> list[date]:
    """Every date named in the text that falls inside the offer. The year comes from the offer."""
    named: list[tuple[int, int]] = []
    for match in DATES.finditer(text):
        month = MONTHS[(match["month"] or match["month2"])[:3]]
        numbers = re.findall(r"\d+|-|–|\bto\b", match["before"] or match["after"])
        for position, number in enumerate(numbers):
            if not number.isdigit():
                continue
            first = int(number)
            if position >= 2 and not numbers[position - 1].isdigit():
                named += [(month, day) for day in range(int(numbers[position - 2]), first)]
            named.append((month, first))
    simple = re.sub(r"['’]", "", text)
    for day, name in load_config("calendar")["holidays"].items():
        if re.sub(r"['’]", "", name).casefold() in simple:
            named.append((day.month, day.day))
    length = (offer.end_date - offer.start_date).days + 1
    inside = [offer.start_date + timedelta(days=n) for n in range(length)]
    return [day for day in inside if (day.month, day.day) in named]


# --- Days of the week -----------------------------------------------------------------------------

_FULL = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
_ANY = rf"(?:{_FULL}|mon|tues?|wed|thur?s?|fri|sat|sun)"
_AND = r"\s*(?:,|&|/|\band\b)\s*"
_SPAN = rf"\b(?P<first>{_ANY})\s*(?:-|–|\bto\b|\bthrough\b)\s*(?P<last>{_ANY})\b"
_LIST = rf"\b{_ANY}(?:{_AND}{_ANY})+\b|\b{_ANY}(?=\s+only\b)|\b{_FULL}\b|\bweekdays?\b|\bweekends?\b"
DAYS_NAMED = re.compile(rf"{_SPAN}|{_LIST}")
NOT_A_LIMIT = re.compile(
    rf"\b(?:black|good|cyber|easter)\s+{_FULL}\b"  # the name of a holiday
    rf"|\b{_ANY},?\s+(?:the\s+)?{_DAY}\s+(?:of\s+)?(?:{'|'.join(MONTHS)})[a-z]*"  # 'Friday 9 January' is one date
    rf"|\b(?:from|until|till|by|before|starting|starts|ends|this|next)\s+(?:on\s+)?{_FULL}\b(?!\s*(?:-|–|to|through)\s)"
    r"|\b(?:including|even\s+on|also\s+on|as\s+well\s+as)\s+"
    rf"(?:{_SPAN.replace('first', 'x').replace('last', 'y')}|{_LIST})"
)
LEFT_OUT = re.compile(
    rf"\b(?:except|excluding|excludes|not\s+(?:valid\s+)?(?:on|for))\s+(?:on\s+|for\s+)?(?P<days>(?:{_LIST}))"
)


def parse_allowed_days(text: str) -> list[str]:
    """The days of the week that the wording limits the offer to: 'Mon-Thu', 'every Friday', 'except weekends'."""
    text = NOT_A_LIMIT.sub(" ", re.sub(r"\s+", " ", text.casefold()))
    left_out = {day for match in LEFT_OUT.finditer(text) for day in _days_of(match["days"])}
    text = LEFT_OUT.sub(" ", text)
    named = set()
    for match in DAYS_NAMED.finditer(text):
        named |= set(days_between(match["first"][:3], match["last"][:3]) if match["first"] else _days_of(match[0]))
    return [day for day in DAYS if day in (named or set(DAYS)) - left_out] or list(DAYS)


def _days_of(words: str) -> list[str]:
    if "weekday" in words:
        return WEEKDAYS
    if "weekend" in words:
        return WEEKEND
    return [match[0][:3] for match in re.finditer(rf"\b{_ANY}\b", words)]


# --- The whole offer ------------------------------------------------------------------------------


def parse_offer(offer: Offer) -> OfferSpec:
    text = f"{offer.title}. {offer.details}"
    notes: list[str] = []
    special_hours = parse_special_hours(offer)
    start, end, allowed = offer.start_date, offer.end_date, parse_allowed_days(text)
    # 'Closed on 26 January' in an entry that ends before that day still needs an answer from the client.
    closes_a_day = SHUT.search(text.casefold()) and DATES.search(text.casefold()) and not EVENT.search(text)
    about_hours = special_hours or HOURS_TITLE.search(offer.title) or closes_a_day
    if about_hours and not DISCOUNT.search(offer.details):
        kind, allowed = OfferKind.HOURS_NOTICE, list(DAYS)
        if special_hours:
            # The notice is about these days, however long it stands in the calendar.
            start, end = date.fromisoformat(min(special_hours)), date.fromisoformat(max(special_hours))
        else:
            notes.append("This looks like an hours notice, but the times could not be read. Check it by hand.")
    elif EVENT.search(text):
        kind = OfferKind.EVENT
    elif DISCOUNT.search(text):
        kind = OfferKind.PROMOTION
    elif MAYBE_EVENT.search(text):
        kind = OfferKind.EVENT
    elif PRODUCT.search(text):
        kind = OfferKind.PRODUCT
    else:
        kind = OfferKind.GENERAL
    return OfferSpec(
        offer_id=offer.offer_id,
        client_id=offer.client_id,
        kind=kind,
        title=offer.title,
        terms=offer.details,
        allowed_days=allowed,
        special_hours=special_hours,
        start_date=start,
        end_date=end,
        location_ids=offer.location_ids,
        notes=notes,
    )


def missing_details(spec: OfferSpec) -> list[str]:
    """What the client still has to tell us before this offer can be promoted. We never fill it in ourselves."""
    missing = []
    if not spec.title.strip():
        missing.append("a title")
    if not spec.terms.strip():
        missing.append("the offer details")
    if not spec.location_ids:
        missing.append("the locations it applies to")
    if spec.kind is OfferKind.HOURS_NOTICE and not spec.special_hours:
        missing.append("the opening times and their date")
    return missing


def words_for_an_ai(spec: OfferSpec) -> str | None:
    """Whoever can edit the client's calendar can type anything. An offer that gives an AI orders is not used."""
    return instruction_in(f"{spec.title}\n{spec.terms}")


def expected_special_hours(specs: list[OfferSpec]) -> dict[str, dict[date, str]]:
    """Location -> date -> hours the client says the listing should show."""
    expected: dict[str, dict[date, str]] = {}
    for spec in specs:
        for location_id in spec.location_ids:
            for day, hours in spec.special_hours.items():
                expected.setdefault(location_id, {})[date.fromisoformat(day)] = hours
    return expected
