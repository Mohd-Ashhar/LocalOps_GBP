"""Google's format, turned into ours. Code only: nothing is guessed, and a value that is missing stays empty."""

import hashlib
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from localops.domain.models import DAYS, Listing

GOOGLE_DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
WHOLE_DAY = 24 * 60
# The first part of a name in Google's list of changed fields, and what we call it.
FIELDS = {
    "title": "name",
    "storefrontAddress": "address",
    "phoneNumbers": "phone",
    "websiteUri": "website",
    "categories": "categories",
    "regularHours": "hours",
    "specialHours": "holiday_hours",
    "openInfo": "status",
}


def listing_id(name: str) -> str:
    """locations/123 becomes G-123. Only a name for the row: it says nothing about whose location this is."""
    return f"G-{name.removeprefix('locations/')}"


def to_listing(data: dict[str, Any], photos: Iterable[dict[str, Any]] = ()) -> Listing:
    categories = data.get("categories") or {}
    named = [categories.get("primaryCategory"), *(categories.get("additionalCategories") or [])]
    added = [photo["createTime"] for photo in photos if photo.get("mediaFormat") == "PHOTO"]
    return Listing(
        listing_id=listing_id(data["name"]),
        name=data.get("title", ""),
        address=address(data.get("storefrontAddress")),
        phone=(data.get("phoneNumbers") or {}).get("primaryPhone", ""),
        hours=weekly_hours(data.get("regularHours")),
        holiday_hours=special_hours(data.get("specialHours")),
        categories=[one["displayName"] for one in named if one and one.get("displayName")],
        website=data.get("websiteUri", ""),
        photo_count=len(added),
        last_photo_date=moment(max(added)).date() if added else None,
        # Google calls it "voice of merchant": the owner is verified and decides what the profile says.
        verified=bool((data.get("metadata") or {}).get("hasVoiceOfMerchant")),
        open_status=(data.get("openInfo") or {}).get("status"),
    )


STARS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5}


def without_account(full: str) -> str:
    """accounts/1/locations/2/reviews/3 without its account: another manager of the same location sees another one."""
    return full[full.index("locations/") :]


def to_review(data: dict[str, Any]) -> dict[str, Any]:
    """One row for the reviews table. The text is copied as it is: it is data, and never an instruction."""
    name, reviewer = without_account(data["name"]), data.get("reviewer") or {}
    reply = data.get("reviewReply") or {}
    return {
        "review_id": f"G-{hashlib.sha256(name.encode()).hexdigest()[:16]}",
        "listing_id": listing_id(name.split("/reviews/")[0]),
        "rating": STARS[data["starRating"]],
        "text": data.get("comment", ""),  # a rating without words has no comment
        "author": "" if reviewer.get("isAnonymous") else reviewer.get("displayName", ""),
        "posted_at": moment(data["createTime"]),
        # Customers do not see a reply that Google has refused, so the review still needs one.
        "replied": bool(reply) and reply.get("reviewReplyState") != "REJECTED",
        "google_name": name,
        "changed_at": moment(data["updateTime"]),
        "reply_text": reply.get("comment"),
        "reply_state": reply.get("reviewReplyState"),
        "reply_changed_at": moment(reply["updateTime"]) if reply.get("updateTime") else None,
    }


def to_figures(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """Google leaves the number out when it is zero, and leaves the whole day out when it has no figure."""
    return [
        {
            "metric": series["dailyMetric"],
            "day": date(**{part: entry["date"][part] for part in ("year", "month", "day")}),
            "value": int(entry.get("value", 0)),
        }
        for one in answer.get("multiDailyMetricTimeSeries", [])
        for series in one.get("dailyMetricTimeSeries", [])
        for entry in (series.get("timeSeries") or {}).get("datedValues", [])
    ]


def changed_by_google(diff_mask: str) -> list[str]:
    """'phoneNumbers.primaryPhone,title' becomes ['name', 'phone']."""
    parts = {part.strip().split(".")[0] for part in diff_mask.split(",")}
    return sorted(FIELDS[part] for part in parts if part in FIELDS)


def moment(value: str) -> datetime:
    return datetime.fromisoformat(value)


def address(parts: dict[str, Any] | None) -> str:
    """'number street, area, city PIN', as in the client's records. The state is left out, as it is there."""
    if not parts:
        return ""
    city = parts.get("locality") or parts.get("administrativeArea") or ""
    lines = [*(parts.get("addressLines") or []), parts.get("sublocality") or ""]
    return ", ".join(filter(None, [*lines, f"{city} {parts.get('postalCode', '')}".strip()]))


# --- Opening hours --------------------------------------------------------------------------------


def _minutes(time: dict[str, int] | None) -> int:
    """Google leaves zeros out, so midnight is an empty object. A day can end at 24:00."""
    return 60 * (time or {}).get("hours", 0) + (time or {}).get("minutes", 0)


def _clock(minutes: int) -> str:
    """24:00 is written 00:00, so a place that never closes has 00:00-00:00."""
    return f"{minutes // 60 % 24:02}:{minutes % 60:02}"


def _joined(ranges: list[tuple[int, int]]) -> str:
    """A day with a break has two parts: '09:00-13:00 and 17:00-22:00'."""
    return " and ".join(f"{_clock(opens)}-{_clock(closes)}" for opens, closes in sorted(ranges))


def weekly_hours(regular: dict[str, Any] | None) -> dict[str, str]:
    """One entry for each day. A day that Google does not name is closed. No hours at all is an empty answer."""
    periods = (regular or {}).get("periods") or []
    if not periods:
        return {}
    found: dict[int, list[tuple[int, int]]] = {day: [] for day in range(7)}
    for period in periods:
        first, last = GOOGLE_DAYS.index(period["openDay"]), GOOGLE_DAYS.index(period["closeDay"])
        opens, closes = _minutes(period.get("openTime")), _minutes(period.get("closeTime"))
        days = (last - first) % 7
        if days == 0 and closes <= opens:
            days = 7  # round the week and back to the same day
        if days == 0 or (days == 1 and closes <= opens):
            found[first].append((opens, closes))  # one evening that ends after midnight belongs to its first day
            continue
        found[first].append((opens, WHOLE_DAY))
        for day in range(first + 1, first + days):
            found[day % 7].append((0, WHOLE_DAY))
        if closes and days < 7:
            found[last].append((0, closes))
    return {DAYS[day]: _joined(ranges) or "closed" for day, ranges in found.items()}


def special_hours(special: dict[str, Any] | None) -> dict[str, str] | None:
    """Hours for single dates, such as a holiday."""
    found: dict[str, list[tuple[int, int]]] = {}
    for period in (special or {}).get("specialHourPeriods") or []:
        day = _date(period["startDate"]).isoformat()
        ranges = found.setdefault(day, [])
        if not period.get("closed"):
            ranges.append((_minutes(period.get("openTime")), _minutes(period.get("closeTime"))))
    return {day: _joined(ranges) or "closed" for day, ranges in sorted(found.items())} or None


def _date(parts: dict[str, int]) -> date:
    return date(parts["year"], parts["month"], parts["day"])
