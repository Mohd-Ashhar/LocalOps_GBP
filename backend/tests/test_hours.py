"""Opening hours and statuses, in the many ways a source can write them."""

import pytest

from localops.domain.hours import ALL_DAY, tidy_dates, tidy_hours, tidy_status, tidy_week
from tests.factories import HOURS, listing, location


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("08:00-22:00", "08:00-22:00"),
        ("8:00 – 22:00", "08:00-22:00"),
        ("08:00 to 22:00", "08:00-22:00"),
        ("8 AM - 10 PM", "08:00-22:00"),
        ("8 a.m. – 10 p.m.", "08:00-22:00"),
        ("8.30am-10pm", "08:30-22:00"),
        ("noon to midnight", "12:00-00:00"),
        ("18:00-24:00", "18:00-00:00"),
        ("09:00-13:00, 17:00-22:00", "09:00-13:00 and 17:00-22:00"),
        ("9 am - 1 pm & 5 pm - 10 pm", "09:00-13:00 and 17:00-22:00"),
        ("Closed", "closed"),
        ("CLOSED ALL DAY", "closed"),
        ("24 hours", ALL_DAY),
        ("Open 24/7", ALL_DAY),
    ],
)
def test_the_same_hours_are_read_the_same_way(written, read):
    assert tidy_hours(written) == read


@pytest.mark.parametrize(
    "written", ["9-6", "nine to five", "25:00-26:00", "08:00", "13 pm - 15 pm", "09:00-18:75", ""]
)
def test_hours_that_can_mean_two_things_are_never_guessed(written):
    assert tidy_hours(written) == written


def test_days_can_have_long_names_and_ranges():
    week = tidy_week({"Monday": "9 am - 6 pm", "Tue-Thu": "09:00-18:00", "Fri to Sun": "Closed", "Easter": "closed"})
    assert week == {day: "09:00-18:00" for day in ("mon", "tue", "wed", "thu")} | {
        day: "closed" for day in ("fri", "sat", "sun")
    } | {"Easter": "closed"}


@pytest.mark.parametrize("day", ["2027-01-05", "05/01/2027", "05-01-2027", "5 Jan 2027", "5 January 2027"])
def test_holiday_dates_are_read_day_first(day):
    assert tidy_dates({day: "10 AM - 6 PM"}) == {"2027-01-05": "10:00-18:00"}


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("Open", "open"),
        ("OPERATIONAL", "open"),
        ("permanently_closed", "closed"),
        ("Closed Permanently", "closed"),
        ("Temporarily closed", "temporarily_closed"),
        ("Relocated", "relocated"),
    ],
)
def test_only_known_words_decide_whether_a_place_is_open(written, read):
    place = location(status=written)
    assert tidy_status(written) == read == place.status
    assert (place.is_open, place.is_closed) == (read == "open", read in ("closed", "temporarily_closed"))


def test_a_listing_reads_the_same_however_its_hours_are_written():
    loose = listing(hours={"Mon-Sun": "9:00 AM – 6:00 PM"}, holiday_hours={"01/01/2027": "10:00 to 18:00"})
    assert (loose.hours, loose.holiday_hours) == (HOURS, {"2027-01-01": "10:00-18:00"})
