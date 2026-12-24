"""Dates and days the way people write them. Values in the CSVs keep their exact form."""

import re
from datetime import date

DAY_NAMES = {
    "mon": "Monday",
    "tue": "Tuesday",
    "wed": "Wednesday",
    "thu": "Thursday",
    "fri": "Friday",
    "sat": "Saturday",
    "sun": "Sunday",
}
_ISO_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2}) ")
_DAY = re.compile(rf"\b({'|'.join(DAY_NAMES)})\b")


def spoken_date(day: date) -> str:
    return f"{day.day} {day:%B}"


def full_date(day: date) -> str:
    return f"{spoken_date(day)} {day.year}"


def spoken_hours(hours: str) -> str:
    """'mon-fri 08:00-22:00' becomes 'Mon-Fri 08:00-22:00', and dates are written out."""
    written = _ISO_DATE.sub(lambda m: f"{full_date(date.fromisoformat(m[1]))}, ", hours)
    return _DAY.sub(lambda m: m[1].capitalize(), written)
