"""Turns differently formatted values into comparable ones. Meaningful differences must survive."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from localops.domain.models import DAYS
from localops.settings import load_config

PIN_CODE = re.compile(r"\b(\d{6})\b")
TIME_RANGE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def words(value: str) -> list[str]:
    """Lower-case words without punctuation, with agreed spellings and abbreviations applied."""
    config = load_config("matching")
    synonyms = config["spelling_variants"] | config["abbreviations"]
    plain = unicodedata.normalize("NFKC", value).casefold()
    return [synonyms.get(word, word) for word in re.findall(r"[^\W_]+", plain)]


def phone_digits(value: str) -> str:
    """The 10-digit national number, so '+91 80 ...' equals '080-...'."""
    digits = re.sub(r"\D", "", value)
    return digits[-10:] if len(digits) >= 10 else digits


def website_key(value: str) -> tuple[str, str]:
    url = value.strip() if "://" in value else f"https://{value.strip()}"
    parts = urlsplit(url)
    return parts.netloc.casefold().removeprefix("www."), parts.path.rstrip("/").casefold()


@dataclass(frozen=True)
class Address:
    street: tuple[str, ...]
    area: tuple[str, ...]
    city: tuple[str, ...]
    pin_code: str

    def __str__(self) -> str:
        return ", ".join(filter(None, (*(" ".join(p) for p in (self.street, self.area, self.city)), self.pin_code)))


def parse_address(value: str) -> Address:
    """Reads 'number street, area, city PIN'. Extra middle parts are kept with the area."""
    pin = PIN_CODE.search(value)
    parts = [part for part in PIN_CODE.sub("", value).split(",") if part.strip()]
    street = parts[0] if parts else ""
    city = parts[-1] if len(parts) > 1 else ""
    area = " ".join(parts[1:-1])
    return Address(tuple(words(street)), tuple(words(area)), tuple(words(city)), pin[1] if pin else "")


def is_valid_hours(value: str) -> bool:
    return value == "closed" or bool(TIME_RANGE.match(value))


def is_readable_hours(value: str) -> bool:
    """Google also has days with a break: '09:00-13:00 and 17:00-22:00'."""
    return all(is_valid_hours(part) for part in value.split(" and "))


def describe_hours(hours: dict[str, str], days: list[str] | None = None) -> str:
    """'mon-fri 08:00-22:00, sat-sun 09:00-23:00', limited to the given days."""
    selected = [day for day in DAYS if days is None or day in days]
    groups: list[tuple[list[str], str]] = []
    for day in selected:
        value = hours.get(day, "not set")
        follows_on = groups and DAYS.index(groups[-1][0][-1]) + 1 == DAYS.index(day)
        if follows_on and groups[-1][1] == value:
            groups[-1][0].append(day)
        else:
            groups.append(([day], value))
    return ", ".join(f"{d[0]}-{d[-1]} {v}" if len(d) > 1 else f"{d[0]} {v}" for d, v in groups)


def read_hours(text: str) -> dict[str, str] | None:
    """The reverse of describe_hours: 'mon-fri 08:00-22:00' becomes one entry per day. None if unreadable."""
    found: dict[str, str] = {}
    for part in filter(None, (piece.strip().casefold() for piece in text.split(","))):
        days, _, value = part.partition(" ")
        first, _, last = days.partition("-")
        last = last or first
        if first not in DAYS or last not in DAYS or not is_valid_hours(value):
            return None
        if DAYS.index(first) > DAYS.index(last):
            return None
        found |= dict.fromkeys(DAYS[DAYS.index(first) : DAYS.index(last) + 1], value)
    return found or None


def read_special_hours(text: str) -> dict[date, str] | None:
    """Reads '2027-01-01 10:00-18:00' as a date and its hours. None if unreadable."""
    found: dict[date, str] = {}
    for part in filter(None, (piece.strip().casefold() for piece in text.split(","))):
        day, _, value = part.partition(" ")
        try:
            parsed = date.fromisoformat(day)
        except ValueError:
            return None
        if not is_valid_hours(value):
            return None
        found[parsed] = value
    return found or None
