import re
from pathlib import Path

import pytest

import localops
from localops.approvals.publisher import build_request
from localops.approvals.target import Target
from localops.db.models import WorkItem, WorkItemVersion
from localops.domain.enums import IssueType
from localops.listings.normalize import describe_hours, read_hours, read_special_hours
from mock_google.world import check_post
from tests.factories import HOURS, location

HERE = Target(website="https://tealbakery.example/riverside")
OFFICIAL = location().model_dump(include={"name", "address", "phone", "website", "hours", "categories"})


def fix(issue, value, **evidence):
    context = {"issue_type": issue, "official": OFFICIAL, "evidence": evidence}
    item = WorkItem(type="listing_fix", context=context, lane="high")
    return build_request(item, WorkItemVersion(payload={"correct_value": value, "suggested_fix": "Do this"}), HERE)


def post(kind, cta="Shop"):
    offer = {"kind": kind, "title": "Rye week", "start_date": "2026-12-28", "end_date": "2027-01-10"}
    item = WorkItem(type="post", context={"offer": offer}, lane="ready")
    payload = {"text": "Hello", "cta": cta, "post_date": "2026-12-28"}
    return build_request(item, WorkItemVersion(payload=payload), HERE)["body"]


def test_every_issue_type_has_a_next_step():
    values = {
        IssueType.HOURS: "mon-fri 08:00-22:00",
        IssueType.HOLIDAY_HOURS: "2027-01-01 10:00-18:00",
        IssueType.MISSING_HOLIDAY_HOURS: "2027-01-01 closed",
        IssueType.ADDRESS: OFFICIAL["address"],
    }
    for issue in IssueType:
        request = fix(issue, values.get(issue, "value"))
        assert (request["method"] and request["body"]) or request["steps"], issue


def test_changed_days_are_merged_into_the_full_week():
    periods = fix(IssueType.HOURS, "mon-tue 08:00-22:00, sun closed")["body"]["regularHours"]["periods"]
    assert len(periods) == 6
    assert periods[0] == {
        "openDay": "MONDAY",
        "openTime": {"hours": 8, "minutes": 0},
        "closeDay": "MONDAY",
        "closeTime": {"hours": 22, "minutes": 0},
    }
    assert periods[2]["openTime"] == {"hours": 9, "minutes": 0}


def test_a_day_with_a_break_becomes_two_periods():
    hours = fix(IssueType.HOURS, "mon 09:00-13:00 and 17:00-22:00")["body"]["regularHours"]["periods"]
    monday = [(p["openTime"]["hours"], p["closeTime"]["hours"]) for p in hours if p["openDay"] == "MONDAY"]
    assert monday == [(9, 13), (17, 22)]
    special = fix(IssueType.HOLIDAY_HOURS, "2027-01-01 09:00-13:00 and 17:00-22:00")["body"]["specialHours"]
    assert len(special["specialHourPeriods"]) == 2


@pytest.mark.parametrize(
    ("status", "sent"), [("closed", "CLOSED_PERMANENTLY"), ("temporarily_closed", "CLOSED_TEMPORARILY")]
)
def test_a_closure_is_sent_as_what_it_is(status, sent):
    request = fix(IssueType.CLOSED_STILL_LISTED, "closed", official_status=status)
    assert request["body"] == {"openInfo": {"status": sent}}


def test_addresses_are_split_the_way_google_wants():
    address = fix(IssueType.ADDRESS, OFFICIAL["address"])["body"]["storefrontAddress"]
    assert address == {
        "regionCode": "IN",
        "postalCode": "560901",
        "locality": "Bengaluru",
        "addressLines": ["10 90 Feet Road", "Riverside"],
    }


def test_promotions_keep_their_button():
    body = post("promotion")
    assert body["topicType"] == "STANDARD"  # Google ignores the button on OFFER posts
    assert body["callToAction"]["actionType"] == "SHOP"
    assert "url" not in post("general", "Call now")["callToAction"]


@pytest.mark.parametrize("kind", ["promotion", "product", "event", "hours_notice", "general"])
@pytest.mark.parametrize("cta", ["Shop", "Call now", "Order online", "Learn more", "Book"])
def test_every_post_keeps_to_the_rules_in_googles_reference(kind, cta):
    check_post(post(kind, cta))


def test_an_event_covers_whole_days_because_an_offer_has_no_times():
    assert post("event")["event"]["schedule"] == {
        "startDate": {"year": 2026, "month": 12, "day": 28},
        "startTime": {"hours": 0, "minutes": 0},
        "endDate": {"year": 2027, "month": 1, "day": 10},
        "endTime": {"hours": 23, "minutes": 59},
    }


def test_the_request_names_the_real_place_once_it_is_known():
    here = Target("https://x.example", "live", "accounts/1", "locations/2", "locations/2/reviews/3")
    reply = WorkItem(type="review_reply", context={}, lane="auto_approve")
    request = build_request(reply, WorkItemVersion(payload={"text": "Thanks"}), here)
    assert request["url"] == "https://mybusiness.googleapis.com/v4/accounts/1/locations/2/reviews/3/reply"
    assert not any("{accountId}" in note for note in request["notes"])


@pytest.mark.parametrize("hours", [HOURS, HOURS | {"sun": "closed"}, HOURS | {"wed": "10:00-12:00"}])
def test_hours_survive_being_written_and_read(hours):
    assert read_hours(describe_hours(hours)) == hours


@pytest.mark.parametrize("text", ["", "always open", "mon 25:00-26:00", "fri-mon 09:00-10:00", "xyz 09:00-10:00"])
def test_unreadable_hours_are_rejected(text):
    assert read_hours(text) is None
    assert read_special_hours(text) is None


def test_only_one_module_can_reach_google():
    """The AI gateway uses Anthropic's library, google/client.py calls Google and alerts.py sends emails with Resend.
    Nothing else uses the network.

    mcp/bridge.py uses the same library, but only to call our own API inside its process."""
    root = Path(localops.__file__).parent
    network = re.compile(
        r"^\s*(?:import|from)\s+(?:requests|httpx|urllib\.request|aiohttp|googleapiclient|google)\b", re.M
    )
    users = {str(path.relative_to(root)) for path in root.rglob("*.py") if network.search(path.read_text())}
    assert users == {"google/client.py", "mcp/bridge.py", "alerts.py"}
    sender = (root / "alerts.py").read_text()
    assert re.findall(r"http\.(\w+)\((\w+)", sender) == [("post", "URL")]
    assert re.findall(r"https?://\S+", sender) == ['https://api.resend.com/emails"']
    bridge = (root / "mcp" / "bridge.py").read_text()
    assert bridge.count("httpx.") == 2 and "httpx.AsyncClient(transport=inside" in bridge


def test_only_the_publisher_changes_anything_on_google():
    root = Path(localops.__file__).parent
    changing = re.compile(r"\.(?:reply|create_post)\(")
    users = {str(path.relative_to(root)) for path in root.rglob("*.py") if changing.search(path.read_text())}
    assert users == {"google/publish.py"}
