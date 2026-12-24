from datetime import date

import pytest

from localops.content.offers import expected_special_hours, parse_offer
from localops.content.schedule import build_plan, validity_text
from localops.domain.enums import OfferKind
from localops.listings.match import match_all
from tests.factories import AS_OF, HOURS, listing, location, offer, other_location


def plan(offers, locations=None, listings=None):
    locations = locations or [location()]
    specs = [parse_offer(o) for o in offers]
    special = expected_special_hours(specs)
    matches = match_all([listing()] if listings is None else listings, locations, special)
    return build_plan("T1", specs, locations, matches, special, AS_OF)


@pytest.mark.parametrize(
    ("title", "details", "kind"),
    [
        ("Rye week", "Up to 30% off selected rye loaves.", OfferKind.PROMOTION),
        ("Two for one", "Buy one bun, get one free.", OfferKind.PROMOTION),
        ("Spring range", "New lemon tart.", OfferKind.PRODUCT),
        ("Baking workshop", "Free to join, walk-ins welcome.", OfferKind.EVENT),
        ("New Year hours", "All shops open 10:00-14:00 on 1 Jan.", OfferKind.HOURS_NOTICE),
        ("Hello", "We love our regulars.", OfferKind.GENERAL),
    ],
)
def test_offer_kinds(title, details, kind):
    assert parse_offer(offer(title=title, details=details)).kind is kind


def test_special_hours_take_their_year_from_the_offer_dates():
    notice = offer(
        title="New Year hours",
        details="All shops open 10:00-14:00 on 1 Jan.",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 1),
    )
    assert expected_special_hours([parse_offer(notice)]) == {"T1-01": {date(2027, 1, 1): "10:00-14:00"}}


def test_an_hours_notice_we_cannot_read_is_flagged_not_guessed():
    spec = parse_offer(offer(title="Festive hours", details="Shorter day on the 1st."))
    assert spec.kind is OfferKind.HOURS_NOTICE
    assert spec.special_hours == {}
    assert spec.notes


def test_every_post_is_inside_the_offer_and_the_window():
    result = plan([offer()])
    assert [slot.week for slot in result.slots] == [1, 2, 3]
    for slot in result.slots:
        assert date(2026, 12, 28) <= slot.post_date <= date(2027, 1, 10)


def test_weekday_limits_in_the_text_are_respected():
    result = plan([offer(details="Buy one bun, get one free. Weekdays only.")])
    assert result.slots
    assert all(slot.post_date.weekday() < 5 for slot in result.slots)


def test_no_posts_on_days_the_location_is_closed():
    shut = location(hours=HOURS | {day: "closed" for day in ("mon", "tue", "wed", "thu", "fri", "sun")})
    result = plan([offer()], [shut])
    assert {slot.post_date.weekday() for slot in result.slots} == {5}


def test_closed_and_unlisted_locations_are_excluded_with_a_reason():
    both = offer(location_ids=["T1-01", "T1-02"])
    closed = plan([both], [location(), other_location(status="closed")])
    unlisted = plan([both], [location(), other_location()])
    assert [e.reason_code for e in closed.exclusions if e.location_id == "T1-02"] == ["location_closed"]
    assert [e.reason_code for e in unlisted.exclusions if e.location_id == "T1-02"] == ["no_listing"]
    assert {s.location_id for s in closed.slots + unlisted.slots} == {"T1-01"}


@pytest.mark.parametrize(
    ("start", "end", "code"),
    [
        (date(2026, 11, 1), date(2026, 12, 23), "expired"),
        (date(2027, 1, 21), date(2027, 2, 1), "after_window"),
    ],
)
def test_expired_and_far_future_offers_produce_nothing(start, end, code):
    result = plan([offer(start_date=start, end_date=end)])
    assert result.slots == []
    assert code in {e.reason_code for e in result.exclusions}


def test_weeks_without_offers_are_reported_not_filled():
    result = plan([offer(start_date=date(2027, 1, 1), end_date=date(2027, 1, 20))])
    assert [(e.week, e.reason_code) for e in result.exclusions] == [(1, "no_offer_this_week")]


def test_an_event_on_a_closed_day_is_left_out_and_raised_with_the_client():
    sunday_closed = location(hours=HOURS | {"sun": "closed"})
    event = offer(
        title="Bread camp",
        details="Free tasting, walk-ins welcome.",
        start_date=date(2027, 1, 9),
        end_date=date(2027, 1, 10),
    )
    result = plan([event], [sunday_closed])
    (slot,) = result.slots
    assert slot.post_date == date(2027, 1, 9)
    assert "Sunday 10 January" in slot.needs_confirmation
    assert "event on a closed day" in {a.topic for a in result.advisories}
    assert validity_text(parse_offer(event), sunday_closed, {}) == "Saturday 9 January"


def test_ending_soon_is_only_said_when_it_is_true():
    long_offer = plan([offer(start_date=date(2027, 1, 1), end_date=date(2027, 1, 31))])
    short_offer = plan([offer(start_date=date(2027, 1, 1), end_date=date(2027, 1, 16))])
    assert "ending" not in long_offer.slots[-1].angle
    assert "ending" in short_offer.slots[-1].angle


def test_public_holidays_with_unknown_hours_are_avoided():
    result = plan([offer(start_date=date(2027, 1, 1), end_date=date(2027, 1, 20))])
    assert date(2027, 1, 1) not in {slot.post_date for slot in result.slots}


def test_a_location_never_gets_two_posts_on_one_day():
    offers = [offer(offer_id=f"of-{n}") for n in range(3)]
    dates = [slot.post_date for slot in plan(offers).slots]
    assert len(dates) == len(set(dates))
