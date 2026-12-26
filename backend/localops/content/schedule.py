"""Decides which posts may exist, where and when. Dates and eligibility never come from a model."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from localops.content.offers import missing_details, words_for_an_ai
from localops.domain.enums import MatchOutcome, OfferKind
from localops.domain.models import (
    DAYS,
    Advisory,
    Exclusion,
    ListingMatch,
    Location,
    OfferSpec,
    PostSlot,
)
from localops.domain.wording import full_date, spoken_date
from localops.settings import load_config

MAX_DAYS_NAMED = 3  # an event with more days is given as "from ... to ..."


@dataclass
class Plan:
    slots: list[PostSlot] = field(default_factory=list)
    exclusions: list[Exclusion] = field(default_factory=list)
    advisories: list[Advisory] = field(default_factory=list)


def weeks_from(as_of: date) -> list[list[date]]:
    count = load_config("content")["weeks"]
    return [[as_of + timedelta(days=7 * week + day) for day in range(7)] for week in range(count)]


def weekday(day: date) -> str:
    return DAYS[day.weekday()]


def is_open_on(location: Location, day: date, special_hours: dict[date, str]) -> bool:
    hours = special_hours.get(day, location.hours.get(weekday(day), "closed"))
    return location.is_open and hours != "closed"


def valid_days(spec: OfferSpec, location: Location, days: list[date], special_hours: dict[date, str]) -> list[date]:
    """Inside the offer dates, on an allowed weekday, with the location open."""
    return [
        day
        for day in days
        if spec.start_date <= day <= spec.end_date
        and (
            spec.kind is not OfferKind.HOURS_NOTICE or not spec.special_hours or day.isoformat() in spec.special_hours
        )
        and weekday(day) in spec.allowed_days
        and is_open_on(location, day, special_hours)
    ]


def _without_uncertain_holidays(days: list[date], special_hours: dict[date, str]) -> list[date]:
    """Avoids public holidays whose hours we do not know, unless there is no other day."""
    holidays = load_config("calendar")["holidays"]
    certain = [day for day in days if day not in holidays or day in special_hours]
    return certain or days


def offer_days(spec: OfferSpec) -> list[date]:
    length = (spec.end_date - spec.start_date).days + 1
    return [spec.start_date + timedelta(days=n) for n in range(length)]


def notice_days(spec: OfferSpec) -> list[date]:
    """The days before opening hours change or an event starts. A post on the day itself comes too late."""
    ahead = load_config("content")["notice_days"].get(spec.kind.value, 0)
    return [spec.start_date - timedelta(days=n) for n in range(ahead, 0, -1)]


def posting_days(spec: OfferSpec, location: Location, special_hours: dict[date, str]) -> list[date]:
    """Every day a post for this offer may go out. News can be shared on a day the location is closed."""
    ahead = notice_days(spec) if location.is_open else []
    return ahead + valid_days(spec, location, offer_days(spec), special_hours)


def build_plan(
    client_id: str,
    specs: list[OfferSpec],
    locations: list[Location],
    matches: list[ListingMatch],
    special_hours: dict[str, dict[date, str]],
    as_of: date,
) -> Plan:
    plan = Plan()
    weeks = weeks_from(as_of)
    window = [day for week in weeks for day in week]
    by_id = {loc.location_id: loc for loc in locations if loc.client_id == client_id}
    listing_for = {m.location_id: m.listing_id for m in matches if m.is_primary and m.location_id}
    uncertain = {m.location_id for m in matches if m.outcome is MatchOutcome.AMBIGUOUS}
    specs = [spec for spec in specs if spec.client_id == client_id]

    live: list[tuple[OfferSpec, Location]] = []
    for spec in specs:
        if reason := _offer_is_outside(spec, window):
            plan.exclusions.append(Exclusion(client_id=client_id, offer_id=spec.offer_id, location_id=None, **reason))
            continue
        if question := _why_not_usable(spec):
            _ask_the_client(plan, spec, **question)
            continue
        for location_id in spec.location_ids:
            location = by_id[location_id]
            if reason := _location_is_ineligible(location, listing_for, uncertain):
                plan.exclusions.append(
                    Exclusion(client_id=client_id, offer_id=spec.offer_id, location_id=location_id, **reason)
                )
            else:
                live.append((spec, location))

    _place_posts(plan, live, weeks, listing_for, special_hours)
    _explain_gaps(plan, client_id, specs, weeks)
    plan.advisories += _closed_during_event(live, special_hours)
    plan.advisories += _unknown_holiday_hours(client_id, by_id, special_hours, window)
    plan.advisories += _competing_promotions(live)
    plan.slots.sort(key=lambda slot: (slot.post_date, slot.location_id, slot.offer_id))
    return plan


def _why_not_usable(spec: OfferSpec) -> dict[str, str] | None:
    name = f"'{spec.title.strip() or spec.offer_id}'"
    if missing := " and ".join(missing_details(spec)):
        return {
            "reason_code": "incomplete_offer",
            "reason": f"The offer does not give {missing}. No post was written, and nothing was made up",
            "topic": "incomplete offer",
            "observation": f"{name} is in the calendar but cannot be promoted yet.",
            "question": f"Can you send us {missing} for {name}?",
        }
    if found := words_for_an_ai(spec):
        return {
            "reason_code": "instructions_in_offer",
            "reason": f"'{found}' reads as an instruction to an AI. The offer was not sent to Claude",
            "topic": "offer wording",
            "observation": f"{name} contains '{found}', which does not belong in an offer.",
            "question": "Who wrote this, and can you send us new wording for the offer?",
        }
    return None


def _ask_the_client(
    plan: Plan, spec: OfferSpec, reason_code: str, reason: str, topic: str, observation: str, question: str
) -> None:
    ours = {"client_id": spec.client_id}
    plan.exclusions.append(
        Exclusion(**ours, offer_id=spec.offer_id, location_id=None, reason_code=reason_code, reason=reason)
    )
    plan.advisories.append(Advisory(**ours, topic=topic, observation=observation, question=question))


def _offer_is_outside(spec: OfferSpec, window: list[date]) -> dict[str, str] | None:
    if spec.end_date < window[0]:
        return {"reason_code": "expired", "reason": f"The offer ended on {full_date(spec.end_date)}"}
    if min([spec.start_date, *notice_days(spec)]) > window[-1]:
        starts = full_date(spec.start_date)
        return {"reason_code": "after_window", "reason": f"The offer starts on {starts}, after this plan"}
    return None


def _location_is_ineligible(
    location: Location, listing_for: dict[str, str], uncertain: set[str | None]
) -> dict[str, str] | None:
    if not location.is_open:
        return {
            "reason_code": "location_closed",
            "reason": f"{location.name} is {location.status_words} in the client record,"
            " although the offer includes it",
        }
    if location.location_id in listing_for or load_config("content")["include_locations_without_listing"]:
        return None
    if location.location_id in uncertain:
        return {"reason_code": "listing_uncertain", "reason": "It is not certain which listing belongs here"}
    return {
        "reason_code": "no_listing",
        "reason": f"{location.name} has no Google listing to post on. Create the listing first",
    }


def _place_posts(
    plan: Plan,
    live: list[tuple[OfferSpec, Location]],
    weeks: list[list[date]],
    listing_for: dict[str, str],
    special_hours: dict[str, dict[date, str]],
) -> None:
    """One post per offer, per location, per week. News comes first, then posts with the fewest possible days.

    When there is still time to announce something, that post takes the place of the one in the week it starts.
    """
    window = [day for week in weeks for day in week]
    wanted = []
    position: dict[str, int] = defaultdict(int)
    for spec, location in live:
        order = position[spec.offer_id]
        position[spec.offer_id] += 1
        special = special_hours.get(location.location_id, {})
        options = {
            number: days
            for number, week in enumerate(weeks, start=1)
            if (days := _without_uncertain_holidays(valid_days(spec, location, week, special), special))
        }
        ahead = [day for day in notice_days(spec) if day in window]
        starts = window.index(spec.start_date) // 7 + 1 if ahead and spec.start_date in window else None
        for number, week in enumerate(weeks, start=1):
            running = any(spec.start_date <= day <= spec.end_date for day in week)
            if running and number not in options and number != starts:
                plan.exclusions.append(
                    Exclusion(
                        client_id=spec.client_id,
                        offer_id=spec.offer_id,
                        location_id=location.location_id,
                        week=number,
                        reason_code="no_open_day",
                        reason="The offer runs this week, but only on days this location is closed or not included",
                    )
                )
        choices = [days for number, days in options.items() if number != starts]
        if ahead:
            choices.insert(0, ahead)
        for index, days in enumerate(choices):
            is_news = bool(ahead) and index == 0
            rank = (not is_news, len(days), days[0], order)
            wanted.append((rank, index, len(choices), spec, location, days))

    taken: dict[str, list[date]] = defaultdict(list)
    for (*_, order), index, total, spec, location, days in sorted(wanted, key=lambda w: w[0]):
        busy = taken[location.location_id]
        # Announce early. After that, spread locations over the week.
        preferred = days if index == 0 else days[order % len(days) :] + days[: order % len(days)]
        day = max(preferred, key=lambda d: min([3, *(abs((d - other).days) for other in busy)]))
        busy.append(day)
        plan.slots.append(
            PostSlot(
                client_id=spec.client_id,
                location_id=location.location_id,
                listing_id=listing_for.get(location.location_id, ""),
                offer_id=spec.offer_id,
                kind=spec.kind,
                week=window.index(day) // 7 + 1,
                post_date=day,
                angle=_angle(spec.kind, index, total, days_left=(spec.end_date - day).days),
                needs_confirmation=_confirmation(spec, location, special_hours.get(location.location_id, {})),
            )
        )


def _angle(kind: OfferKind, index: int, total: int, days_left: int) -> str:
    config = load_config("content")
    angles = config["angles"]
    if total == 1:
        return angles["only"]
    if index == 0:
        return angles["first"]
    if index == total - 1 and days_left <= config["ending_soon_days"]:
        # A new product does not end when its campaign does.
        return angles["last_product" if kind is OfferKind.PRODUCT else "last"]
    return angles["middle"][(index - 1) % len(angles["middle"])]


def _event_days(spec: OfferSpec) -> list[date]:
    return [day for day in offer_days(spec) if weekday(day) in spec.allowed_days]


def closed_event_days(spec: OfferSpec, location: Location, special: dict[date, str]) -> list[date]:
    if spec.kind is not OfferKind.EVENT:
        return []
    return [day for day in _event_days(spec) if not is_open_on(location, day, special)]


def _confirmation(spec: OfferSpec, location: Location, special: dict[date, str]) -> str | None:
    closed = closed_event_days(spec, location, special)
    if not closed:
        return None
    dates = ", ".join(f"{day:%A} {day.day} {day:%B}" for day in closed)
    return f"The offer also runs on {dates}, when this location is normally closed. The post leaves that day out."


def _explain_gaps(plan: Plan, client_id: str, specs: list[OfferSpec], weeks: list[list[date]]) -> None:
    for number, week in enumerate(weeks, start=1):
        if not any(spec.start_date <= day <= spec.end_date for spec in specs for day in week):
            plan.exclusions.append(
                Exclusion(
                    client_id=client_id,
                    offer_id=None,
                    location_id=None,
                    week=number,
                    reason_code="no_offer_this_week",
                    reason=(
                        f"The calendar has nothing between {full_date(week[0])} and {full_date(week[-1])}."
                        " No content was invented"
                    ),
                )
            )


def _closed_during_event(
    live: list[tuple[OfferSpec, Location]], special_hours: dict[str, dict[date, str]]
) -> list[Advisory]:
    found = []
    for spec, location in live:
        for day in closed_event_days(spec, location, special_hours.get(location.location_id, {})):
            found.append(
                Advisory(
                    client_id=spec.client_id,
                    location_id=location.location_id,
                    topic="event on a closed day",
                    observation=f"'{spec.title}' runs on {day:%A} {full_date(day)}, when this location is closed.",
                    question="Will it open that day? If so, special hours are needed on the listing.",
                )
            )
    return found


def _unknown_holiday_hours(
    client_id: str, locations: dict[str, Location], special_hours: dict[str, dict[date, str]], window: list[date]
) -> list[Advisory]:
    unknown = []
    for day, name in load_config("calendar")["holidays"].items():
        affected = [
            loc for loc in locations.values() if loc.is_open and day not in special_hours.get(loc.location_id, {})
        ]
        if day in window and affected:
            unknown.append(f"{name} ({full_date(day)})")
    if not unknown:
        return []
    return [
        Advisory(
            client_id=client_id,
            topic="holiday hours not supplied",
            observation=f"No special hours are given for {' or '.join(unknown)}.",
            question="Are the locations open as normal on these days? If not, what are the hours?",
        )
    ]


def _competing_promotions(live: list[tuple[OfferSpec, Location]]) -> list[Advisory]:
    found = []
    promotions = [(spec, location) for spec, location in live if spec.kind is OfferKind.PROMOTION]
    for index, (first, location) in enumerate(promotions):
        for second, other in promotions[index + 1 :]:
            overlap = first.start_date <= second.end_date and second.start_date <= first.end_date
            if location.location_id == other.location_id and overlap:
                found.append(
                    Advisory(
                        client_id=first.client_id,
                        location_id=location.location_id,
                        topic="overlapping promotions",
                        observation=f"'{first.title}' and '{second.title}' run at the same time here.",
                        question="Can customers combine these offers?",
                    )
                )
    return found


def validity_text(spec: OfferSpec, location: Location, special: dict[date, str]) -> str:
    """The dates as a reader should see them. Used to fill the {dates} placeholder."""
    if spec.kind is OfferKind.EVENT:
        days = [day for day in _event_days(spec) if is_open_on(location, day, special)]
        if len(days) <= MAX_DAYS_NAMED:
            return " and ".join(f"{day:%A} {spoken_date(day)}" for day in days)
    if spec.start_date == spec.end_date:
        return spoken_date(spec.start_date)
    return f"{spoken_date(spec.start_date)} to {spoken_date(spec.end_date)}"
