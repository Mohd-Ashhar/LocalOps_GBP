"""Turns differently formatted values into comparable ones. Meaningful differences must survive."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qsl, urlsplit

from localops.domain.models import DAYS
from localops.settings import load_config

PIN_CODE = re.compile(r"\b([1-9]\d{5})\b")
SPLIT_PIN_CODE = re.compile(r"\b([1-9]\d{2}) (\d{3})\W*$")  # '560 011', at the end: '120 100 Feet Road' is a street
HOUSE_NUMBER = re.compile(r"\W*\d+\s*[a-z]?(?:\s*[/-]\s*\w{1,3})*\W*", re.I)
NUMBER_WORD = re.compile(r"\b(?:door\s+)?(?:no|number)\b\.?\s*(?=\d)", re.I)
FLOOR = re.compile(r"\W*(?:(?:\w+\s+)?floor|(?:level|floor)\s+\w+|basement)\W*", re.I)
LANDMARK = re.compile(r"\W*(?:near|nr|opp|opposite|behind|beside|next\s+to|above|below|landmark)\b", re.I)
EXTENSION = re.compile(r"\s*(?:ext|extn|extension|x)\.?\s*\d+\s*$", re.I)
INDEX_PAGE = re.compile(r"/(?:index|home|default)(?:\.\w+)?$")
TRACKING = re.compile(r"utm_|gclid$|fbclid$|gad_|y_source$|ref$")
TIME_RANGE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def words(value: str) -> list[str]:
    """Lower-case words without punctuation, with agreed spellings and abbreviations applied."""
    config = load_config("matching")
    synonyms = config["spelling_variants"] | config["abbreviations"]
    plain = _without_accents(unicodedata.normalize("NFKC", value).casefold()).replace("&", " and ")
    plain = re.sub(r"['’`]", "", plain)  # "Mark's" and "Marks"
    plain = re.sub(r"(?<![^\W_])([^\W\d_])[. ](?=[^\W\d_](?![^\W_]))", r"\1", plain)  # 'J.P.' and 'J P' are 'JP'
    return [synonyms.get(word, word) for word in re.findall(r"[^\W_]+", plain)]


def _without_accents(text: str) -> str:
    """'café' is 'cafe'. The signs of Indian scripts change the word, so they stay."""
    split = unicodedata.normalize("NFD", text)
    return unicodedata.normalize("NFC", "".join(sign for sign in split if not "\u0300" <= sign <= "\u036f"))


def phone_digits(value: str) -> str:
    """The 10-digit national number, so '+91 80 ...' equals '080-...'. An extension reaches the same place."""
    digits = re.sub(r"\D", "", EXTENSION.sub("", value))
    return digits[-10:] if len(digits) >= 10 else digits


def all_phones(value: str) -> list[str]:
    """Some listings show two numbers: '080 4100 1002 / 98450 12345'."""
    numbers = [phone_digits(part) for part in re.split(r"[/,;|]|\bor\b", value)]
    return numbers if all(len(number) == 10 for number in numbers) else [phone_digits(value)]


def website_key(value: str) -> tuple[str, str]:
    """The page, without what only counts visits. '?store=12' stays, because it can choose the page."""
    url = value.strip() if "://" in value else f"https://{value.strip()}"
    parts = urlsplit(url)
    path = INDEX_PAGE.sub("", parts.path.casefold()).rstrip("/")
    chosen = sorted((k, v) for k, v in parse_qsl(parts.query.casefold()) if not TRACKING.match(k))
    return parts.netloc.casefold().removeprefix("www."), path + "".join(f"?{k}={v}" for k, v in chosen)


@dataclass(frozen=True)
class Address:
    street: tuple[str, ...]
    area: tuple[str, ...]
    city: tuple[str, ...]
    pin_code: str
    floor: tuple[str, ...] = ()  # extra detail: only wrong when both sides give one and they differ

    def __str__(self) -> str:
        return ", ".join(filter(None, (*(" ".join(p) for p in (self.street, self.area, self.city)), self.pin_code)))


def parse_address(value: str) -> Address:
    """Reads 'number street, area, city PIN'. Extra middle parts are kept with the area.

    A state, a country or a landmark helps to find the place, but says nothing about which place it is.
    """
    region = load_config("matching")["not_part_of_an_address"]
    trailing = re.compile(rf"(?:(?:^|[\s,.-]+)(?:{'|'.join(region)}))+\.?\s*$", re.I)
    value = trailing.sub("", value.strip())
    pin = PIN_CODE.search(value)
    if pin:
        code, rest = pin[1], PIN_CODE.sub("", value)
    else:
        split = SPLIT_PIN_CODE.search(value)
        code, rest = (split[1] + split[2] if split else ""), SPLIT_PIN_CODE.sub("", value)
    parts = [part for part in NUMBER_WORD.sub("", rest).split(",") if words(part)]
    if len(parts) > 2:
        last = trailing.sub("", parts[-1].strip(" .-"))
        parts = [*parts[:-1], last] if words(last) else parts[:-1]
    floors = [part for part in parts if FLOOR.fullmatch(part)]
    parts = [part for part in parts if part not in floors and not LANDMARK.match(part)] or parts
    if len(parts) > 1 and HOUSE_NUMBER.fullmatch(parts[0]):
        parts = [" ".join(parts[:2]), *parts[2:]]  # '13, CMH Road'
    street = parts[0] if parts else ""
    city = parts[-1] if len(parts) > 1 else ""
    area = " ".join(parts[1:-1])
    floor = tuple(words(" ".join(floors)))
    return Address(tuple(words(street)), tuple(words(area)), tuple(words(city)), code, floor)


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
        if first not in DAYS or last not in DAYS or not is_readable_hours(value):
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
        if not is_readable_hours(value):
            return None
        found[parsed] = value
    return found or None
