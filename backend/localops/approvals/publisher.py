"""Builds the exact request an approved item would send to Google Business Profile.

Nothing here can send anything: there is no Google client, no credentials and no network access.
Request shapes follow Google's reference as read in December 2026 (see docs/architecture.md).
"""

from datetime import date
from typing import Any

from localops.db.models import WorkItem, WorkItemVersion
from localops.domain.enums import Cta, Decision, IssueType, OfferKind, WorkItemType
from localops.listings.normalize import parse_address, read_hours, read_special_hours

REVIEWS_AND_POSTS = "https://mybusiness.googleapis.com/v4/accounts/{accountId}/locations/{locationId}"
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


def build_request(item: WorkItem, version: WorkItemVersion) -> dict[str, Any]:
    if item.type == WorkItemType.REVIEW_REPLY:
        return _reply(item, version.payload)
    if item.type == WorkItemType.LISTING_FIX:
        return _listing_fix(item, version.payload)
    return _post(item, version.payload)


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


def _reply(item: WorkItem, payload: dict[str, Any]) -> dict[str, Any]:
    notes = ["Google only accepts replies for verified listings, up to 4096 bytes."]
    if item.lane == Decision.FLAG_FAKE:
        notes.insert(0, "Report this review to Google first. Send the reply only if the review stays up.")
    return _request("PUT", f"{REVIEWS_AND_POSTS}/reviews/{{reviewId}}/reply", {"comment": payload["text"]}, *notes)


def _date(day: date) -> dict[str, int]:
    return {"year": day.year, "month": day.month, "day": day.day}


def _time(value: str) -> dict[str, int]:
    hours, minutes = value.split(":")
    return {"hours": int(hours), "minutes": int(minutes)}


def _post(item: WorkItem, payload: dict[str, Any]) -> dict[str, Any]:
    offer = item.context["offer"]
    body: dict[str, Any] = {
        "languageCode": "en",
        "summary": payload["text"],
        # Google ignores the button on OFFER posts, so promotions go out as STANDARD posts and keep it.
        "topicType": "STANDARD",
        "callToAction": {"actionType": ACTION_TYPES[Cta(payload["cta"])]},
    }
    if payload["cta"] != Cta.CALL:
        body["callToAction"]["url"] = "{landingPageUrl}"
    if offer["kind"] == OfferKind.EVENT:
        body["topicType"] = "EVENT"
        body["event"] = {
            "title": offer["title"],
            "schedule": {
                "startDate": _date(date.fromisoformat(offer["start_date"])),
                "endDate": _date(date.fromisoformat(offer["end_date"])),
            },
        }
    return _request(
        "POST",
        f"{REVIEWS_AND_POSTS}/localPosts",
        body,
        f"Our scheduler would send this on {payload['post_date']}.",
        "{landingPageUrl} is the page the button opens. The client has to supply it.",
    )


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


def _week(hours: dict[str, str]) -> dict[str, Any]:
    periods = []
    for day, value in hours.items():
        if value != "closed":
            opens, closes = value.split("-")
            name = DAY_NAMES[day]
            periods.append({"openDay": name, "openTime": _time(opens), "closeDay": name, "closeTime": _time(closes)})
    return {"periods": periods}


def _special(hours: dict[date, str]) -> dict[str, Any]:
    periods = []
    for day, value in hours.items():
        if value == "closed":
            periods.append({"startDate": _date(day), "closed": True})
        else:
            opens, closes = value.split("-")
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
            return _patch("openInfo.status", {"openInfo": {"status": "CLOSED_PERMANENTLY"}})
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
