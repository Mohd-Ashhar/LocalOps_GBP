"""Compares one listing with one official location, field by field."""

from collections import Counter
from datetime import date

from localops.domain.models import DAYS, FieldComparison, Listing, Location
from localops.domain.wording import DAY_NAMES, full_date
from localops.listings.normalize import (
    all_phones,
    describe_hours,
    is_readable_hours,
    parse_address,
    website_key,
    words,
)


def _result(
    field: str, listing: str, official: str, problem: str | None, equivalent: str, plain: tuple[str, str] = ("", "")
) -> FieldComparison:
    if not official.strip():
        return FieldComparison(
            field=field,
            verdict="not_applicable",
            listing_value=listing,
            official_value="",
            reason="The client record does not say",
        )
    if not listing.strip():
        return FieldComparison(
            field=field, verdict="missing", listing_value="", official_value=official, reason="Not set"
        )
    if problem:
        verdict, reason = "different", problem
    elif listing == official:
        verdict, reason = "same", ""
    else:
        verdict, reason = "equivalent", equivalent
    return FieldComparison(
        field=field,
        verdict=verdict,
        listing_value=listing,
        official_value=official,
        reason=reason,
        listing_plain=plain[0],
        official_plain=plain[1],
    )


def compare_name(listing: Listing, location: Location) -> FieldComparison:
    shown, official = Counter(words(listing.name)), Counter(words(location.name))
    missing, added = list((official - shown).elements()), list((shown - official).elements())
    notes = []
    if missing:
        notes.append(f"missing: {' '.join(missing)}")
    if added:
        notes.append(f"added: {' '.join(added)}")
    same = "Same words. Only punctuation or an accepted spelling differs"
    plain = (" ".join(words(listing.name)), " ".join(words(location.name)))
    return _result("name", listing.name, location.name, "; ".join(notes) or None, same, plain)


def compare_address(listing: Listing, location: Location) -> FieldComparison:
    if not location.address:
        return FieldComparison(
            field="address",
            verdict="not_applicable",
            listing_value=listing.address,
            official_value="",
            reason="This business serves customers without a public address",
        )
    shown, official = parse_address(listing.address), parse_address(location.address)
    parts = {"street": "street", "area": "area", "city": "city", "pin_code": "PIN code"}
    wrong = [label for part, label in parts.items() if getattr(shown, part) != getattr(official, part)]
    if shown.floor and official.floor and shown.floor != official.floor:
        wrong.append("floor")
    problem = f"different {', '.join(wrong)}" if wrong else None
    plain = (str(shown), str(official))
    return _result(
        "address", listing.address, location.address, problem, "Same address, abbreviated differently", plain
    )


def compare_phone(listing: Listing, location: Location) -> FieldComparison:
    """Exact digits only. A number that is 'close' reaches the wrong person."""
    shown, official = all_phones(listing.phone), all_phones(location.phone)
    problem = None if shown[0] in official else "different number"
    same = "Same number, formatted differently"
    if len(shown) > 1:
        same = "The first number is the right one. The listing also shows a second number"
    return _result("phone", listing.phone, location.phone, problem, same, (shown[0], official[0]))


def compare_website(listing: Listing, location: Location) -> FieldComparison:
    (shown_host, shown_path), (host, path) = website_key(listing.website), website_key(location.website)
    problem = None
    if shown_host != host:
        problem = f"different domain: {shown_host}"
    elif shown_path != path:
        problem = "same domain, different page"
    plain = (shown_host + shown_path, host + path)
    return _result("website", listing.website, location.website, problem, "Same page, written differently", plain)


def compare_hours(listing: Listing, location: Location) -> FieldComparison:
    # A day that nobody mentions is a closed day, on Google too.
    wrong = [day for day in DAYS if listing.hours.get(day, "closed") != location.hours.get(day, "closed")]
    invalid = [day for day in wrong if day in listing.hours and not is_readable_hours(listing.hours[day])]
    problem = None
    if wrong:
        problem = f"differs on {', '.join(DAY_NAMES[day] for day in wrong)}"
        if invalid:
            problem += f"; unreadable on {', '.join(DAY_NAMES[day] for day in invalid)}"
    days = wrong or None
    shown = describe_hours(listing.hours, days) if listing.hours else ""
    official = describe_hours(location.hours, days) if location.hours else ""
    return _result("hours", shown, official, problem, "Same hours. A day that is not mentioned is closed")


def compare_categories(listing: Listing, location: Location) -> FieldComparison:
    shown = {tuple(words(c)): c for c in listing.categories}
    official = {tuple(words(c)): c for c in location.categories}
    notes = []
    if missing := [c for key, c in official.items() if key not in shown]:
        notes.append(f"missing: {', '.join(missing)}")
    if added := [c for key, c in shown.items() if key not in official]:
        notes.append(f"added: {', '.join(added)}")
    return _result(
        "categories",
        ", ".join(listing.categories),
        ", ".join(location.categories),
        "; ".join(notes) or None,
        "Same categories, listed in a different order",
    )


def compare_holiday_hours(listing: Listing, expected: dict[date, str]) -> FieldComparison:
    """Only dates the client has told us about can be right or wrong."""
    if not expected:
        shown = ", ".join(f"{d} {h}" for d, h in sorted((listing.holiday_hours or {}).items()))
        return FieldComparison(
            field="holiday_hours",
            verdict="not_applicable",
            listing_value=shown,
            official_value="",
            reason="The client's calendar gives no special hours for this location",
        )
    shown = {d: (listing.holiday_hours or {}).get(d.isoformat()) for d in sorted(expected)}
    official = ", ".join(f"{d} {hours}" for d, hours in sorted(expected.items()))
    current = ", ".join(f"{d} {hours}" for d, hours in shown.items() if hours)
    wrong = [d for d, hours in shown.items() if hours != expected[d]]
    problem = f"differs on {', '.join(full_date(d) for d in wrong)}" if wrong else None
    return _result("holiday_hours", current, official, problem, "")


def compare_all(listing: Listing, location: Location, expected: dict[date, str]) -> list[FieldComparison]:
    return [
        compare_name(listing, location),
        compare_address(listing, location),
        compare_phone(listing, location),
        compare_website(listing, location),
        compare_hours(listing, location),
        compare_categories(listing, location),
        compare_holiday_hours(listing, expected),
    ]
