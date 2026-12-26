"""Performance on Google: code does the sums, and a figure that Google does not have is never shown as 0."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from localops.db.models import GoogleMetric
from localops.domain.enums import RunStatus
from localops.google.translate import to_figures
from tests.google_world import HILLTOP, RIVERSIDE, add_hilltop, decide, profiles, read_from_google
from tests.people import browser, sign_in

pytestmark = pytest.mark.db
LAST = date(2026, 12, 24)  # four days before the clock of these tests, because Google's figures come late
VIEWS = [f"BUSINESS_IMPRESSIONS_{device}_{place}" for device in ("DESKTOP", "MOBILE") for place in ("MAPS", "SEARCH")]


def days(value, number: int = 56, last: date = LAST) -> dict[str, int]:
    return {(last - timedelta(days=n)).isoformat(): value for n in range(number)}


@pytest.fixture
def shop(connected, google, later):
    google.clock = later
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    return google.places["accounts/1"][RIVERSIDE]


def shown(db) -> dict:
    """What a viewer sees after a new reading: the figures of each location."""
    assert read_from_google(db)[0] is RunStatus.SUCCEEDED
    return performance()


def performance() -> dict:
    answer = sign_in("viewer").get("/api/v1/performance", params={"client_id": "T1"}).json()
    return {"until": answer["until"]} | {one["location_id"]: one["figures"] for one in answer["locations"]}


def test_a_zero_and_a_missing_figure_are_not_the_same():
    """Google leaves out the number of a day with zero, and leaves out a day that it knows nothing about."""
    first, third = {"year": 2026, "month": 12, "day": 1}, {"year": 2026, "month": 12, "day": 3}
    values = [{"date": first, "value": "7"}, {"date": third}]
    series = [
        {"dailyMetric": "CALL_CLICKS", "timeSeries": {"datedValues": values}},
        {"dailyMetric": "WEBSITE_CLICKS"},
    ]
    found = to_figures({"multiDailyMetricTimeSeries": [{"dailyMetricTimeSeries": series}]})
    assert [(one["metric"], one["day"].day, one["value"]) for one in found] == [
        ("CALL_CLICKS", 1, 7),
        ("CALL_CLICKS", 3, 0),
    ]
    assert to_figures({}) == []


def test_the_sums_of_four_weeks_and_the_four_before(connected, shop):
    shop.metrics = {"CALL_CLICKS": days(2) | days(3, 28), "WEBSITE_CLICKS": days(0)}
    for name in VIEWS:
        shop.metrics[name] = days(5)
    seen = shown(connected)
    assert seen["until"] == "2026-12-24"
    here = seen["T1-01"]
    assert here["calls"] == {"value": 84, "days": 28, "before": 56}
    assert here["website_clicks"] == {"value": 0, "days": 28, "before": 0}  # really none
    assert here["bookings"] == {"value": None, "days": 0, "before": None}  # Google does not say
    assert here["impressions"] == {"value": 4 * 5 * 28, "days": 28, "before": 4 * 5 * 28}


def test_a_gap_is_told_and_never_compared(connected, shop):
    calls = days(1)
    for day in ("2026-12-10", "2026-12-11"):
        del calls[day]
    shop.metrics = {"CALL_CLICKS": calls, "BUSINESS_DIRECTION_REQUESTS": days(1, 40)}
    here = shown(connected)["T1-01"]
    assert here["calls"] == {"value": 26, "days": 26, "before": None}
    assert here["directions"] == {"value": 28, "days": 28, "before": None}


def test_a_day_with_only_some_of_its_impressions_does_not_count(connected, shop):
    shop.metrics = {name: days(5) for name in VIEWS}
    del shop.metrics[VIEWS[0]]["2026-12-20"]
    assert shown(connected)["T1-01"]["impressions"] == {"value": 4 * 5 * 27, "days": 27, "before": None}
    del shop.metrics[VIEWS[0]]
    with connected() as session:
        session.query(GoogleMetric).delete()
    assert shown(connected)["T1-01"]["impressions"] == {"value": None, "days": 0, "before": None}


def test_google_can_correct_a_figure_later(connected, shop):
    shop.metrics = {"CALL_CLICKS": days(1)}
    shown(connected)
    shop.metrics["CALL_CLICKS"]["2026-12-24"] = 11
    assert shown(connected)["T1-01"]["calls"]["value"] == 38
    with connected() as session:
        rows = session.scalars(select(GoogleMetric)).all()
    assert len(rows) == 56  # corrected, and not added a second time


def test_two_profiles_of_one_location_count_together(connected, google, shop):
    add_hilltop(google).metrics = {"CALL_CLICKS": days(2)}
    shop.metrics = {"CALL_CLICKS": days(1)}
    read_from_google(connected)
    decide(connected, HILLTOP, "T1-01")
    assert shown(connected)["T1-01"]["calls"] == {"value": 84, "days": 28, "before": 84}
    with connected() as session:
        session.query(GoogleMetric).filter_by(day=LAST, value=2).delete()
    assert performance()["T1-01"]["calls"] == {"value": 81, "days": 27, "before": None}


def test_before_anything_is_read_there_is_nothing_to_show(connected, google, shop):
    everything = shown(connected)
    assert everything["until"] is None
    assert {figure["value"] for figure in everything["T1-01"].values()} == {None}


def test_figures_that_cannot_be_read_do_not_stop_the_rest(connected, google, shop):
    google.fail("fetchMultiDailyMetrics", 500, times=99)
    status, _ = read_from_google(connected)
    assert status is RunStatus.PARTIAL
    place = profiles(connected)[RIVERSIDE]
    assert place.synced_at and "busy" in place.problem


def test_only_people_of_this_client_see_its_figures(connected):
    ask = {"client_id": "T2"}
    assert browser().get("/api/v1/performance", params=ask).status_code == 401
    assert sign_in("viewer").get("/api/v1/performance", params=ask).status_code == 404
