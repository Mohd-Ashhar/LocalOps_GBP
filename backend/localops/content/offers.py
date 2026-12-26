"""Turns free-text offers into checkable fields. Code only: nothing here is guessed."""

import re
from datetime import date

from localops.domain.enums import OfferKind
from localops.domain.models import DAYS, Offer, OfferSpec
from localops.validation.text import instruction_in

WEEKDAYS, WEEKEND = list(DAYS[:5]), list(DAYS[5:])
MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1
    )
}

OPENING_TIMES = re.compile(
    r"\bopen\s+(?P<hours>\d{2}:\d{2}\s*[-–]\s*\d{2}:\d{2})"
    r"\s+on\s+(?P<day>\d{1,2})\s+(?P<month>[a-z]{3})",
    re.I,
)
DISCOUNT = re.compile(r"\d{1,3}\s*% off\b|\bfree\b|\bdiscount\b", re.I)
PRODUCT = re.compile(r"\b(new|launch|range|arrival)\b", re.I)
EVENT = re.compile(r"\b(camp|event|workshop|walk-ins?|open day)\b", re.I)


def parse_special_hours(offer: Offer) -> dict[str, str]:
    """Reads 'All stores open 10:00-18:00 on 1 Jan' as {'2027-01-01': '10:00-18:00'}."""
    found = {}
    for match in OPENING_TIMES.finditer(offer.details):
        month = MONTHS.get(match["month"].casefold())
        if month is None:
            continue
        hours = re.sub(r"\s*[-–]\s*", "-", match["hours"])
        for year in range(offer.start_date.year, offer.end_date.year + 1):
            try:
                day = date(year, month, int(match["day"]))
            except ValueError:
                continue
            if offer.start_date <= day <= offer.end_date:
                found[day.isoformat()] = hours
    return found


def parse_allowed_days(text: str) -> list[str]:
    lowered = text.casefold()
    if re.search(r"\bweekdays?\s+only\b|\bonly\s+on\s+weekdays\b", lowered):
        return WEEKDAYS
    if re.search(r"\bweekends?\s+only\b|\bonly\s+on\s+weekends\b", lowered):
        return WEEKEND
    return list(DAYS)


def parse_offer(offer: Offer) -> OfferSpec:
    text = f"{offer.title}. {offer.details}"
    special_hours = parse_special_hours(offer)
    notes = []
    if special_hours:
        kind = OfferKind.HOURS_NOTICE
    elif re.search(r"\bhours\b", offer.title, re.I):
        kind = OfferKind.HOURS_NOTICE
        notes.append("This looks like an hours notice, but the times could not be read. Check it by hand.")
    elif EVENT.search(text):
        kind = OfferKind.EVENT
    elif DISCOUNT.search(offer.details):
        kind = OfferKind.PROMOTION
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
        allowed_days=parse_allowed_days(offer.details),
        special_hours=special_hours,
        start_date=offer.start_date,
        end_date=offer.end_date,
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
