"""One way of writing opening hours and an opening status, whatever the source wrote.

'8 AM – 10 PM', '08:00 to 22:00' and '08:00-22:00' all become '08:00-22:00'. What cannot be read stays as it was,
so that it shows up as unreadable and is never guessed.
"""

import re
from datetime import datetime
from typing import Any

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
ALL_DAY = "00:00-00:00"  # a place that never closes, as in our copy of Google's data

_DAY_NAMES = {
    name: day
    for day, names in {
        "mon": "mon monday",
        "tue": "tue tues tuesday",
        "wed": "wed weds wednesday",
        "thu": "thu thur thurs thursday",
        "fri": "fri friday",
        "sat": "sat saturday",
        "sun": "sun sunday",
    }.items()
    for name in names.split()
}
_CLOSED = re.compile(r"(?:closed|shut|not open)(?: all day)?|off|holiday")
_ALL_DAY = re.compile(r"(?:open )?(?:24 ?(?:hours?|hrs?|h)|24 ?[/x] ?7|all day)")
_TO = r"\s*(?:-|–|—|\bto\b|\btill?\b|\buntil\b)\s*"
_TIME = r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?"
RANGE = re.compile(rf"(?<![\d:.]){_TIME}{_TO}{_TIME}(?![\d:.])")
_NEXT_RANGE = re.compile(r"\s*(?:,|;|&|/|\band\b)\s*")

_OPEN_WORDS = {"open", "opened", "active", "operational"}
_CLOSED_WORDS = {"closed", "permanently closed", "closed permanently", "shut", "shut down", "inactive"}
_FOR_NOW_WORDS = {"temporarily closed", "closed temporarily", "under renovation"}
CLOSED_FOR_NOW = "temporarily_closed"


def plain_times(text: str) -> str:
    """Lower case, with 'a.m.', 'noon' and 'midnight' written as times."""
    text = re.sub(r"\s+", " ", text.casefold()).strip()
    text = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", text)
    text = re.sub(r"\b(?:12\s*)?noon\b", "12:00 pm", text)
    return re.sub(r"\b(?:12\s*)?midnight\b", "12:00 am", text)


def read_range(match: re.Match[str]) -> str | None:
    """'08:00-22:00' from a match of RANGE. None if it is unclear which half of the day is meant."""
    first, first_minutes, first_half, last, last_minutes, last_half = match.groups()
    opens, closes = _clock(first, first_minutes, first_half), _clock(last, last_minutes, last_half)
    if opens is None or closes is None:
        return None
    return f"{opens}-{'00:00' if closes in ('24:00', '23:59') else closes}"


def _clock(hours: str, minutes: str | None, half: str | None) -> str | None:
    hour, minute = int(hours), int(minutes or 0)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    elif minutes is None:
        return None  # '9-6' can mean two things
    if minute > 59 or hour > 24 or (hour == 24 and minute):
        return None
    return f"{hour:02}:{minute:02}"


def tidy_hours(value: str) -> str:
    """The hours of one day. A day with a break has two parts: '09:00-13:00 and 17:00-22:00'."""
    text = plain_times(value).rstrip(".")
    if _CLOSED.fullmatch(text):
        return "closed"
    if _ALL_DAY.fullmatch(text):
        return ALL_DAY
    found = []
    for part in _NEXT_RANGE.split(text):
        match = RANGE.fullmatch(part)
        if match is None or (hours := read_range(match)) is None:
            return value.strip()
        found.append(hours)
    return " and ".join(found)


def tidy_week(value: Any) -> Any:
    """'Monday' and 'Mon' become 'mon', and 'Mon-Fri' becomes five days. A day without a value is left out."""
    if not isinstance(value, dict):
        return value
    week = {}
    for name, hours in value.items():
        if hours is not None:
            tidy = tidy_hours(hours) if isinstance(hours, str) else hours
            week |= dict.fromkeys(_days(str(name)), tidy)
    return week


def tidy_dates(value: Any) -> Any:
    """Holiday hours by date. '1 Jan 2027' and '01/01/2027', day first, become '2027-01-01'."""
    if not isinstance(value, dict):
        return value
    return {
        _iso_date(str(day)): tidy_hours(hours) if isinstance(hours, str) else hours
        for day, hours in value.items()
        if hours is not None
    }


def _iso_date(value: str) -> str:
    for form in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value.strip(), form).date().isoformat()
        except ValueError:
            continue
    return value


def _days(name: str) -> list[str]:
    plain = name.strip().casefold()
    if plain in _DAY_NAMES:
        return [_DAY_NAMES[plain]]
    first, _, last = (part.strip() for part in re.sub(r"\s*(?:–|—|\bto\b)\s*", "-", plain).partition("-"))
    if first in _DAY_NAMES and last in _DAY_NAMES:
        return days_between(_DAY_NAMES[first], _DAY_NAMES[last])
    return [name]


def days_between(first: str, last: str) -> list[str]:
    """Both ends count. 'fri' to 'mon' goes over the weekend."""
    start = DAYS.index(first)
    return [DAYS[(start + step) % 7] for step in range((DAYS.index(last) - start) % 7 + 1)]


def tidy_status(value: str) -> str:
    """'open', 'closed' or 'temporarily_closed'. Any other word stays, and is asked about."""
    plain = re.sub(r"[\s_-]+", " ", value).strip().casefold()
    if plain in _OPEN_WORDS:
        return "open"
    if plain in _CLOSED_WORDS:
        return "closed"
    return CLOSED_FOR_NOW if plain in _FOR_NOW_WORDS else plain
