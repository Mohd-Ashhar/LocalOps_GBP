from datetime import date

import pytest

from localops.domain.enums import IssueType, MatchOutcome
from localops.listings.audit import audit
from localops.listings.compare import (
    compare_address,
    compare_hours,
    compare_name,
    compare_phone,
    compare_website,
)
from localops.listings.match import match_all, match_listing
from localops.listings.normalize import describe_hours, phone_digits
from tests.factories import AS_OF, HOURS, listing, location, other_location, review

NEW_YEAR = date(2027, 1, 1)
BOTH = [location(), other_location()]


def issues(listings, locations=BOTH, special=None, reviews=()):
    return audit(listings, locations, list(reviews), special or {}, AS_OF).findings


def field_issues(one_listing, special=None):
    """Findings for one listing, ignoring the second location that has none."""
    return [f for f in issues([one_listing], special=special) if f.listing_id]


# --- Normalisation: formatting must not look like an error ----------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Teal Bakery - Riverside"},
        {"name": "TEAL BAKERY Riverside"},
        {"address": "10 90 Feet Rd, Riverside, Bengaluru 560901"},
        {"address": "10 90 Feet Rd., Riverside, Bangalore - 560901"},
        {"phone": "080-5550-0001"},
        {"phone": "(080) 5550 0001"},
        {"website": "http://www.tealbakery.example/riverside/"},
        {"categories": ["Cafe", "Bakery"]},
        {"name": "Teal Bakery (Riverside)"},
        {"name": "Téal Bakery, Riverside"},
        {"address": "No. 10, 90 Feet Road, Riverside, Bengaluru, Karnataka 560 901, India"},
        {"address": "#10, 90 Ft. Rd, Riverside, Bangalore-560901"},
        {"address": "Ground Floor, 10 90 Feet Road, Near City Mall, Riverside, Bengaluru 560901"},
        {"phone": "0091 80 5550 0001"},
        {"phone": "080-55500001 ext. 12"},
        {"phone": "+91 80 5550 0001 / +91 98450 12345"},
        {"website": "https://tealbakery.example/riverside?utm_source=google&utm_medium=gbp"},
        {"website": "https://tealbakery.example/riverside/index.html"},
        {"categories": ["CAFE ", "bakery"]},
        {"hours": {"Mon-Sun": "9 AM – 6 PM"}},
    ],
)
def test_formatting_differences_are_not_issues(change):
    assert field_issues(listing(**change)) == []


def test_accepted_differences_say_why():
    result = compare_address(listing(address="10 90 Feet Rd, Riverside, Bengaluru 560901"), location())
    assert result.verdict == "equivalent"
    assert result.reason


def test_harbour_and_harbor_are_the_same_word():
    official = location(name="Harbor Bakery – Riverside")
    assert compare_name(listing(name="Harbour Bakery Riverside"), official).verdict == "equivalent"


# --- Real differences must survive normalisation --------------------------------------------------


@pytest.mark.parametrize(
    "phone",
    ["+91 80 5550 0010", "+91 80 5550 001", "+91 80 5550 0002", "+91 98450 12345 / +91 80 5550 0001"],
)
def test_a_close_phone_number_is_still_wrong(phone):
    assert compare_phone(listing(phone=phone), location()).verdict == "different"


def test_phone_digits_ignores_country_and_trunk_prefix():
    assert phone_digits("+91 80 5550 0001") == phone_digits("080-5550-0001") == "8055500001"


def test_a_missing_word_in_the_name_is_an_issue():
    official = [location(name="Teal Bakery Outlet – Riverside"), other_location()]
    (finding,) = [f for f in issues([listing()], official) if f.listing_id]
    assert finding.issue_type is IssueType.NAME
    assert "outlet" in finding.suggested_fix.casefold()


def test_keywords_added_to_the_name_are_flagged_for_confirmation():
    (finding,) = field_issues(listing(name="Teal Bakery – Riverside | Best Birthday Cakes"))
    assert finding.issue_type is IssueType.NAME
    assert finding.confirm_with_client
    assert "best birthday cakes" in finding.suggested_fix


@pytest.mark.parametrize(
    ("address", "part"),
    [
        ("11 90 Feet Road, Riverside, Bengaluru 560901", "street"),
        ("10 90 Feet Road, Hilltop, Bengaluru 560901", "area"),
        ("10 90 Feet Road, Riverside, Bengaluru 560999", "PIN code"),
    ],
)
def test_each_part_of_an_address_is_checked(address, part):
    result = compare_address(listing(address=address), location())
    assert result.verdict == "different"
    assert part in result.reason


def test_the_floor_only_counts_when_both_name_one():
    second = location(address=f"2nd Floor, {location().address}")
    assert compare_address(listing(), second).verdict == "equivalent"
    assert compare_address(listing(address=f"Third Floor, {location().address}"), second).verdict == "different"


def test_a_split_pin_code_still_has_to_be_right():
    assert compare_address(listing(address="10 90 Feet Road, Riverside, Bengaluru 560 902"), location()).is_problem


def test_address_mismatch_asks_the_client_before_changing_anything():
    (finding,) = field_issues(listing(address="7 Mill Road, Hilltop, Bengaluru 560937"))
    assert finding.issue_type is IssueType.ADDRESS
    assert finding.confirm_with_client


def test_website_on_another_domain():
    result = compare_website(listing(website="https://teal.example/riverside"), location())
    assert "different domain" in result.reason


# --- Hours ----------------------------------------------------------------------------------------


def test_the_part_of_a_web_address_that_picks_the_branch_counts():
    official = location(website="https://tealbakery.example/stores?store=riverside")
    other = listing(website="https://tealbakery.example/stores?store=hilltop&utm_source=google")
    assert compare_website(other, official).is_problem
    right = listing(website="https://tealbakery.example/stores?utm_source=google&store=riverside")
    assert not compare_website(right, official).is_problem


def test_a_day_that_is_not_mentioned_is_a_closed_day():
    six_days = {day: hours for day, hours in HOURS.items() if day != "sun"}
    closed_sundays = location(hours=six_days | {"sun": "closed"})
    assert not compare_hours(listing(hours=six_days), closed_sundays).is_problem
    assert compare_hours(listing(hours=six_days), location()).is_problem


def test_hours_nobody_can_read_are_an_issue_and_not_a_guess():
    (finding,) = field_issues(listing(hours=HOURS | {"mon": "9-6"}))
    assert finding.issue_type is IssueType.HOURS
    assert "unreadable on Monday" in finding.method


def test_hours_report_only_the_days_that_differ():
    wrong = HOURS | {day: "09:00-17:00" for day in ("mon", "tue", "wed", "thu", "fri")}
    (finding,) = field_issues(listing(hours=wrong))
    assert finding.issue_type is IssueType.HOURS
    assert finding.current_value == "mon-fri 09:00-17:00"
    assert finding.correct_value == "mon-fri 09:00-18:00"


def test_a_day_wrongly_shown_as_closed_needs_confirmation():
    (finding,) = field_issues(listing(hours=HOURS | {"sun": "closed"}))
    assert finding.current_value == "sun closed"
    assert finding.confirm_with_client


def test_describe_hours_does_not_join_days_that_are_not_neighbours():
    assert describe_hours(HOURS, ["mon", "wed", "thu"]) == "mon 09:00-18:00, wed-thu 09:00-18:00"


def test_missing_holiday_hours_only_matter_when_the_client_gave_some():
    assert field_issues(listing(holiday_hours=None)) == []
    special = {"T1-01": {NEW_YEAR: "10:00-14:00"}}
    (finding,) = field_issues(listing(holiday_hours=None), special)
    assert finding.issue_type is IssueType.MISSING_HOLIDAY_HOURS
    assert finding.correct_value == "2027-01-01 10:00-14:00"


def test_wrong_holiday_hours():
    special = {"T1-01": {NEW_YEAR: "10:00-14:00"}}
    (finding,) = field_issues(listing(holiday_hours={"2027-01-01": "closed"}), special)
    assert finding.issue_type is IssueType.HOLIDAY_HOURS


# --- Photos and verification ----------------------------------------------------------------------


@pytest.mark.parametrize(("last_photo", "stale"), [(date(2026, 9, 25), False), (date(2026, 9, 24), True)])
def test_photos_are_stale_after_exactly_90_days(last_photo, stale):
    found = field_issues(listing(last_photo_date=last_photo))
    assert [f.issue_type for f in found] == ([IssueType.STALE_PHOTOS] if stale else [])


def test_unverified_listing():
    (finding,) = field_issues(listing(verified=False))
    assert finding.issue_type is IssueType.UNVERIFIED


# --- Matching -------------------------------------------------------------------------------------


def test_a_wrong_phone_does_not_stop_a_match_and_is_still_reported():
    wrong = listing(phone="+91 80 5550 0099")
    match = match_listing(wrong, BOTH)
    assert match.outcome is MatchOutcome.MATCHED
    assert match.disagreeing == ["phone"]
    assert [f.issue_type for f in field_issues(wrong)] == [IssueType.PHONE]


def test_two_agreeing_signals_are_not_enough():
    mixed = listing(phone="+91 80 5550 0099", website="https://elsewhere.example/")
    assert match_listing(mixed, BOTH).outcome is MatchOutcome.AMBIGUOUS
    (finding,) = field_issues(mixed)
    assert finding.issue_type is IssueType.UNCERTAIN_MATCH
    assert "needs review" in finding.correct_value


def test_a_listing_that_fits_two_locations_is_ambiguous():
    hilltop = other_location()
    mixed = listing(phone=hilltop.phone, website=hilltop.website)
    match = match_listing(mixed, BOTH)
    assert match.outcome is MatchOutcome.AMBIGUOUS
    assert set(match.candidates) == {"T1-01", "T1-02"}


def test_branches_may_share_a_name_and_a_website():
    shared = {"name": "Teal Bakery", "website": "https://tealbakery.example"}
    places = [location(**shared), other_location(**shared)]
    first = listing(**shared)
    second = listing(listing_id="b", **shared, address=places[1].address, phone=places[1].phone)
    assert [f for f in issues([first, second], places)] == []
    assert [m.location_id for m in match_all([first, second], places)] == ["T1-01", "T1-02"]
    nothing_else = match_listing(listing(**shared, address="", phone=""), places)
    assert nothing_else.outcome is MatchOutcome.AMBIGUOUS


def test_a_listing_that_fits_no_location_is_reported_and_never_dropped():
    branch = listing(
        listing_id="b",
        name="Teal Bakery – Seaside",
        address="1 Sea Road, Seaside, Bengaluru 560999",
        phone="+91 80 1111 1111",
        website="https://tealbakery.example/seaside",
    )
    (finding,) = [f for f in issues([listing(), branch], reviews=[review(listing_id="b")]) if f.listing_id]
    assert (finding.listing_id, finding.client_id) == ("b", "T1")
    assert finding.issue_type is IssueType.UNCERTAIN_MATCH
    assert finding.evidence["fits_no_location"]
    assert finding.confirm_with_client
    assert "1 reviews get no reply" in finding.suggested_fix


def test_an_unrelated_listing_is_unmatched():
    stranger = listing(
        name="Blue Garage", address="1 A St, Far, Mysuru 570001", phone="0821 000 1111", website="https://g.example"
    )
    assert match_listing(stranger, BOTH).outcome is MatchOutcome.UNMATCHED


def test_matching_ignores_listing_ids():
    misleading = listing(listing_id="L-T1-02")
    assert match_listing(misleading, BOTH).location_id == "T1-01"


def test_the_duplicate_is_the_listing_with_more_faults_even_when_verified():
    good = listing(listing_id="aaa", verified=False)
    copy = listing(listing_id="bbb", name="Teal Bakery Shop", photo_count=2, last_photo_date=date(2025, 1, 1))
    outcomes = {m.listing_id: m.outcome for m in match_all([copy, good], BOTH)}
    assert outcomes == {"aaa": MatchOutcome.MATCHED, "bbb": MatchOutcome.DUPLICATE_CANDIDATE}


def test_a_duplicate_with_other_faults_is_one_finding():
    good = listing(listing_id="aaa")
    copy = listing(listing_id="bbb", hours=HOURS | {"mon": "09:00-12:00"}, verified=False)
    found = [f for f in issues([good, copy], reviews=[review(listing_id="bbb")]) if f.listing_id]
    assert [(f.listing_id, f.issue_type) for f in found] == [("bbb", IssueType.DUPLICATE_LISTING)]
    assert "hours" in found[0].suggested_fix
    assert "1 reviews" in found[0].suggested_fix


# --- Closed and missing locations -----------------------------------------------------------------


def test_closed_location_reports_only_the_closure():
    closed = [location(status="closed"), other_location()]
    wrong = listing(phone="+91 80 5550 0099")
    found = [f for f in issues([wrong], closed) if f.listing_id]
    assert [f.issue_type for f in found] == [IssueType.CLOSED_STILL_LISTED]
    assert found[0].confirm_with_client


def test_a_place_that_is_closed_for_now_is_not_called_gone():
    (finding,) = issues([listing()], [location(status="Temporarily closed")])
    assert finding.issue_type is IssueType.CLOSED_STILL_LISTED
    assert "temporarily closed" in finding.suggested_fix
    assert "permanently" not in finding.suggested_fix + finding.correct_value


def test_an_unknown_status_becomes_a_question_and_the_listing_is_still_checked():
    result = audit([listing(phone="+91 80 5550 0099")], [location(status="relocated")], [], {}, AS_OF)
    assert [f.issue_type for f in result.findings] == [IssueType.PHONE]
    assert [a.topic for a in result.advisories] == ["unclear status"]


@pytest.mark.parametrize("gap", ["phone", "website", "hours", "categories"])
def test_what_the_client_record_does_not_say_is_asked_and_never_held_against_the_listing(gap):
    empty = {"hours": {}, "categories": []}.get(gap, "")
    result = audit([listing()], [location(**{gap: empty})], [], {}, AS_OF)
    assert result.findings == []
    assert result.scores[0].components[gap] is None
    (question,) = result.advisories
    assert question.topic == "incomplete client record"
    assert gap in question.observation


def test_a_closed_location_with_recent_reviews_raises_a_question():
    result = audit([listing()], [location(status="closed")], [review()], {}, AS_OF)
    assert [a.topic for a in result.advisories] == ["closed location still active"]


def test_open_location_without_a_listing_is_missing_but_a_closed_one_is_not():
    (finding,) = issues([], [location(), other_location(status="closed")])
    assert finding.issue_type is IssueType.MISSING_LISTING
    assert finding.listing_id is None
    assert "T1-01" in finding.correct_value


def test_values_keep_their_exact_form_and_sentences_read_naturally():
    hours = HOURS | {"mon": "10:00-18:00"}
    special = {"T1-01": {NEW_YEAR: "10:00-14:00"}}
    found = audit([listing(hours=hours)], [location()], [], special, AS_OF).findings
    wrong_hours, holiday = found
    assert (wrong_hours.current_value, wrong_hours.correct_value) == ("mon 10:00-18:00", "mon 09:00-18:00")
    assert wrong_hours.suggested_fix == "Change the hours to Mon 09:00-18:00."
    assert "differs on Monday" in wrong_hours.method
    assert holiday.correct_value == "2027-01-01 10:00-14:00"
    assert "Set special hours: 1 January 2027, 10:00-14:00 " in holiday.suggested_fix


# --- Score ----------------------------------------------------------------------------------------


def score(one_listing, special=None):
    return audit([one_listing], [location()], [], special or {}, AS_OF).scores[0]


def test_a_perfect_listing_scores_100_with_and_without_holiday_hours():
    assert score(listing()).score == 100
    assert score(listing()).applicable == 95
    special = {"T1-01": {NEW_YEAR: "10:00-14:00"}}
    with_hours = score(listing(holiday_hours={"2027-01-01": "10:00-14:00"}), special)
    assert (with_hours.score, with_hours.applicable) == (100, 100)


def test_wrong_scores_half_and_missing_scores_nothing():
    assert score(listing(phone="+91 80 5550 0099")).components["phone"] == 7.5
    assert score(listing(phone="")).components["phone"] == 0


def test_score_is_points_earned_over_points_applicable():
    result = score(listing(website="", categories=["Florist"]))
    assert result.earned == 80
    assert (result.score, result.capped_by) == (84, None)  # 80 / 95 = 84.2


@pytest.mark.parametrize(
    ("changes", "place", "fault"),
    [
        ({"phone": "+91 80 5550 0099"}, {}, "phone_mismatch"),
        ({"verified": False}, {}, "unverified"),
        ({}, {"status": "closed"}, "closed_still_listed"),
    ],
)
def test_a_serious_fault_holds_the_score_down_and_keeps_the_points(changes, place, fault):
    result = audit([listing(**changes)], [location(**place)], [], {}, AS_OF).scores[0]
    assert (result.score, result.capped_by) == (50, fault)
    assert result.earned / result.applicable > 0.85


def test_a_score_below_the_cap_is_left_alone():
    gaps = {"website": "", "hours": {}, "categories": [], "photo_count": 0, "last_photo_date": None}
    result = score(listing(**gaps, address="", verified=False))
    assert result.score < 50
    assert result.capped_by is None
