"""Builds the exact request for an approved item, for the preview and for google/publish.py, which sends it.

Nothing here can send anything: there is no Google client, no credentials and no network access.
Request shapes follow Google's reference as read in December 2026 (see docs/architecture.md).
"""

from datetime import date
from typing import Any

from localops.approvals.target import SIMULATED, Target
from localops.db.models import WorkItem, WorkItemVersion
from localops.domain.enums import Cta, Decision, IssueType, OfferKind, WorkItemType
from localops.domain.hours import CLOSED_FOR_NOW
from localops.listings.normalize import is_readable_hours, parse_address, read_hours, read_special_hours

REVIEWS_AND_POSTS = "https://mybusiness.googleapis.com/v4"
LISTINGS = "https://mybusinessbusinessinformation.googleapis.com/v1"
VERIFICATIONS = "https://mybusinessverifications.googleapis.com/v1"
IDS_NOTE = "{accountId} and {locationId} are Google's own IDs. They become known when the account is connected."

DAY_NAMES = {
    "mon": "MONDAY",
    "tue": "TUESDAY",
    "wed": "WEDNESDAY",
    "thu": "THURSDAY",
    "fri": "FRIDAY",
    "sat": "SATURDAY",
    "sun": "SUNDAY",
}
ACTION_TYPES = {
    Cta.LEARN_MORE: "LEARN_MORE",
    Cta.BOOK: "BOOK",
    Cta.SHOP: "SHOP",
    Cta.ORDER: "ORDER",
    Cta.CALL: "CALL",
}


def build_request(item: WorkItem, version: WorkItemVersion, target: Target) -> dict[str, Any]:
    if item.type == WorkItemType.LISTING_FIX:
        return _listing_fix(item, version.payload)
    build = _reply if item.type == WorkItemType.REVIEW_REPLY else _post
    request = build(item, version.payload, target)
    if target.mode != SIMULATED:
        request["notes"].remove(IDS_NOTE)
    return request


def _request(method: str, url: str, body: dict[str, Any], *notes: str) -> dict[str, Any]:
    return {"kind": "api", "method": method, "url": url, "body": body, "steps": [], "notes": [*notes, IDS_NOTE]}


def _by_hand(*steps: str) -> dict[str, Any]:
    return {
        "kind": "manual",
        "method": None,
        "url": None,
        "body": None,
        "steps": list(steps),
        "notes": ["Google's API does not cover this, so a person does it in Business Profile Manager."],
    }


def _reply(item: WorkItem, payload: dict[str, Any], target: Target) -> dict[str, Any]:
    notes = ["Google only accepts replies for verified listings, up to 4096 bytes."]
    if item.lane == Decision.FLAG_FAKE:
        notes.insert(0, "Report this review to Google first. Send the reply only if the review stays up.")
    url = f"{REVIEWS_AND_POSTS}/{target.account}/{target.review}/reply"
    return _request("PUT", url, {"comment": payload["text"]}, *notes)


def _date(day: date) -> dict[str, int]:
    return {"year": day.year, "month": day.month, "day": day.day}


def _time(value: str) -> dict[str, int]:
    hours, minutes = value.split(":")
    return {"hours": int(hours), "minutes": int(minutes)}


def _post(item: WorkItem, payload: dict[str, Any], target: Target) -> dict[str, Any]:
    offer = item.context["offer"]
    body: dict[str, Any] = {
        "languageCode": "en",
        "summary": payload["text"],
        # Google ignores the button on OFFER posts, so promotions go out as STANDARD posts and keep it.
        "topicType": "STANDARD",
        "callToAction": {"actionType": ACTION_TYPES[Cta(payload["cta"])]},
    }
    if payload["cta"] != Cta.CALL:
        body["callToAction"]["url"] = target.website
    if offer["kind"] == OfferKind.EVENT:
        body["topicType"] = "EVENT"
        body["event"] = {
            "title": offer["title"],
            "schedule": {
                "startDate": _date(date.fromisoformat(offer["start_date"])),
                "startTime": _time("00:00"),
                "endDate": _date(date.fromisoformat(offer["end_date"])),
                "endTime": _time("23:59"),
            },
        }
    notes = [f"This goes out on {payload['post_date']}."]
    if payload["cta"] != Cta.CALL:
        notes.append("The button opens the location's own page from the client's records.")
    if offer["kind"] == OfferKind.EVENT:
        notes.append("Google needs times for an event. The offer has only dates, so these cover whole days.")
    return _request("POST", f"{REVIEWS_AND_POSTS}/{target.parent}/localPosts", body, *notes)


def _patch(mask: str, body: dict[str, Any], *notes: str) -> dict[str, Any]:
    return _request("PATCH", f"{LISTINGS}/locations/{{locationId}}?updateMask={mask}", body, *notes)


def _categories(names: list[str]) -> dict[str, Any]:
    first, *others = [{"displayName": name, "name": "{categoryId}"} for name in names]
    return {"primaryCategory": first, "additionalCategories": others}


def _address(value: str) -> dict[str, Any]:
    pin_code = parse_address(value).pin_code
    lines = [part.strip() for part in value.replace(pin_code, "").split(",") if part.strip()]
    return {
        "regionCode": "IN",
        "postalCode": pin_code,
        "locality": lines[-1] if len(lines) > 1 else "",
        "addressLines": lines[:-1] if len(lines) > 1 else lines,
    }


def _ranges(value: str) -> list[tuple[str, str]]:
    """'09:00-13:00 and 17:00-22:00' has two. A closed day, or hours nobody can read, has none."""
    if value == "closed" or not is_readable_hours(value):
        return []
    return [tuple(part.split("-")) for part in value.split(" and ")]


def _week(hours: dict[str, str]) -> dict[str, Any]:
    periods = []
    for day, value in hours.items():
        for opens, closes in _ranges(value):
            name = DAY_NAMES[day]
            periods.append({"openDay": name, "openTime": _time(opens), "closeDay": name, "closeTime": _time(closes)})
    return {"periods": periods}


def _special(hours: dict[date, str]) -> dict[str, Any]:
    periods = []
    for day, value in hours.items():
        if value == "closed":
            periods.append({"startDate": _date(day), "closed": True})
        for opens, closes in _ranges(value):
            periods.append({"startDate": _date(day), "openTime": _time(opens), "closeTime": _time(closes)})
    return {"specialHourPeriods": periods}


def _listing_fix(item: WorkItem, payload: dict[str, Any]) -> dict[str, Any]:
    value, official = payload["correct_value"], item.context["official"]
    match item.context["issue_type"]:
        case IssueType.NAME:
            return _patch("title", {"title": value})
        case IssueType.ADDRESS:
            return _patch(
                "storefrontAddress", {"storefrontAddress": _address(value)}, "A move may need verifying again."
            )
        case IssueType.PHONE:
            return _patch("phoneNumbers", {"phoneNumbers": {"primaryPhone": value, "additionalPhones": []}})
        case IssueType.WEBSITE:
            return _patch("websiteUri", {"websiteUri": value})
        case IssueType.CATEGORY:
            names = [name.strip() for name in value.split(",") if name.strip()]
            note = "{categoryId} is looked up in Google's category list first."
            return _patch("categories", {"categories": _categories(names)}, note)
        case IssueType.HOURS:
            week = official["hours"] | (read_hours(value) or {})
            return _patch("regularHours", {"regularHours": _week(week)}, "Google replaces the whole week.")
        case IssueType.MISSING_HOLIDAY_HOURS | IssueType.HOLIDAY_HOURS:
            special = _special(read_special_hours(value) or {})
            return _patch("specialHours", {"specialHours": special}, "Existing special hours must be sent again too.")
        case IssueType.CLOSED_STILL_LISTED:
            for_now = item.context["evidence"].get("official_status") == CLOSED_FOR_NOW
            status = "CLOSED_TEMPORARILY" if for_now else "CLOSED_PERMANENTLY"
            return _patch("openInfo.status", {"openInfo": {"status": status}})
        case IssueType.SHOWN_AS_CLOSED:
            return _patch("openInfo.status", {"openInfo": {"status": "OPEN"}})
        case IssueType.MISSING_LISTING:
            body = {
                "title": official["name"],
                "languageCode": "en",
                "storefrontAddress": _address(official["address"]),
                "phoneNumbers": {"primaryPhone": official["phone"]},
                "websiteUri": official["website"],
                "categories": _categories(official["categories"]),
                "regularHours": _week(official["hours"]),
            }
            url = f"{LISTINGS}/accounts/{{accountId}}/locations?requestId={item.id}"
            return _request("POST", url, body, "The new listing then has to be verified before it can post or reply.")
        case IssueType.UNVERIFIED:
            url = f"{VERIFICATIONS}/locations/{{locationId}}:verify"
            note = "The owner picks a method that Google offers for this listing, then enters the code."
            return _request("POST", url, {"method": "{verificationMethod}", "languageCode": "en"}, note)
        case IssueType.DUPLICATE_LISTING:
            return _by_hand(
                "Check that both listings are in the same Business Profile account.",
                f"Ask Google support to {value}, so the reviews are kept.",
                "Confirm that the reviews have moved, then check the remaining listing.",
            )
        case IssueType.STALE_PHOTOS:
            return _by_hand("Ask the client for new photos.", "Upload them to the listing.")
        case _:
            return _by_hand(payload["suggested_fix"])
