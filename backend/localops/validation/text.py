"""Checks on every reply and post before a human sees it, and again after every edit. Code only."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from localops.domain.enums import Decision
from localops.domain.models import Client, Location
from localops.domain.plain_text import clean
from localops.settings import load_config
from localops.validation.patterns import (
    AI_TALK,
    CHEERFUL,
    CLAIMED_ACTION,
    COMPENSATION,
    INVITES_CONTACT,
    INVITES_VISIT,
    LIABILITY,
    MEDICAL_PROMISE,
    PATIENT,
)

_PICTURE = (
    "[\U0001f300-\U0001f3fa\U0001f400-\U0001faff\U00002600-\U000027bf\U00002b00-\U00002bff\U0000231a-\U000023ff]"
)
_STYLE = "[\U0001f3fb-\U0001f3ff\ufe0f]*"
# Skin tones, joined pictures and flags each count as one emoji.
EMOJI = re.compile(f"[\U0001f1e6-\U0001f1ff]{{2}}|{_PICTURE}{_STYLE}(?:\u200d{_PICTURE}{_STYLE})*")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w+")
LINK = re.compile(r"https?://\S+|\bwww\.\S+|\b[a-z0-9-]+\.(?:com|in|co|net|org|shop|info|xyz|example)\b\S*", re.I)
PHONE = re.compile(r"(?:\+?\d[\s().-]?){7,}")
NUMBER = re.compile(r"\d[\d,.:%-]*(?:-?[a-z]+)?", re.I)


@dataclass(frozen=True)
class Problem:
    code: str
    message: str
    cause: str | None = field(default=None, compare=False)  # the kind of AI failure behind it. Not saved

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def brand_rules(client_id: str) -> dict[str, Any]:
    config = load_config("brands")
    return config["default"] | (config.get(client_id) or {})


# --- Banned phrases -------------------------------------------------------------------------------


def _forms(word: str) -> str:
    """Matches a word and its ordinary endings: guarantee -> guaranteed, guarantees, guaranteeing.

    Only whole words match, so 'cure' does not match 'secure', 'curated' or 'accurate'.
    """
    base = re.escape(word)
    options = [rf"{base}(?:s|es|d|ed|r|er|est|st|ly|ing)?"]
    if word.endswith("ed") and len(word) > 4:
        options += [rf"{re.escape(word[:-1])}(?:s|d)?", rf"{re.escape(word[:-2])}(?:s|ing)?"]
    if word.endswith("e"):
        options.append(rf"{re.escape(word[:-1])}ing")
    if word.endswith("ist"):
        options.append(rf"{re.escape(word[:-3])}(?:al|istry)")
    return rf"\b(?:{'|'.join(options)})\b"


@lru_cache
def _banned_patterns(phrase: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(_forms(word), re.I) for word in re.findall(r"[\w-]+", phrase.casefold()))


def contains_banned(text: str, phrase: str, window: int = 5) -> bool:
    """True when every word of the phrase appears close together, in any order."""
    patterns = _banned_patterns(phrase)
    for sentence in re.split(r"[.!?\n]+", text):
        tokens = re.findall(r"[\w'-]+", sentence)
        for start in range(len(tokens)):
            nearby = tokens[start : start + max(window, len(patterns))]
            if all(any(p.fullmatch(token) for token in nearby) for p in patterns):
                return True
    return False


# --- Shared checks --------------------------------------------------------------------------------


def _any(patterns: Iterable[re.Pattern[str]], text: str) -> str | None:
    for pattern in patterns:
        if match := pattern.search(text):
            return match[0]
    return None


def instruction_in(text: str) -> str | None:
    """The first words that speak to an AI instead of to a customer."""
    found = _any(AI_TALK, clean(text))
    return found.strip() if found else None


def _without_phone(text: str, phone: str | None) -> str:
    """Takes out the location's own number, however it is written. Any other number stays and is reported."""
    if not phone:
        return text

    def own(match: re.Match[str]) -> str:
        found, official = (re.sub(r"\D", "", number)[-10:] for number in (match[0], phone))
        return " " if found == official else match[0]

    return PHONE.sub(own, text)


def common_problems(text: str, client: Client, max_characters: int, phone: str | None = None) -> list[Problem]:
    """`phone` is the one number the text may give: the location's own, in a reply."""
    rules = brand_rules(client.client_id)
    problems = []
    if not text.strip():
        return [Problem("empty", "The text is empty")]
    if len(text) > max_characters:
        problems.append(Problem("too_long", f"{len(text)} characters; the limit is {max_characters}"))
    emojis = len(EMOJI.findall(text))
    text = clean(text)  # after counting emojis, because hidden characters hold joined pictures together
    for phrase in client.never_say:
        if contains_banned(text, phrase):
            problems.append(Problem("never_say", f"Uses '{phrase}', which this client never says"))
    if emojis > rules["max_emojis"]:
        problems.append(Problem("emoji", f"{emojis} emojis; this client allows {rules['max_emojis']}"))
    if EMAIL.search(text) or LINK.search(text) or PHONE.search(_without_phone(text, phone)):
        allowed = f". The only number to give here is {phone}" if phone else ""
        problems.append(Problem("contact_details", f"Contains a link, email address or phone number{allowed}"))
    if client.escalation_contact.casefold() in text.casefold():
        problems.append(Problem("internal_contact", "Reveals the internal escalation contact"))
    if "{" in text or "}" in text:
        problems.append(Problem("placeholder", "Contains an unfilled placeholder"))
    if found := instruction_in(text):
        problems.append(Problem("instructions", f"'{found}' reads as an instruction to an AI"))
    if rules["healthcare"] and (found := _any(MEDICAL_PROMISE, text)):
        problems.append(Problem("medical_promise", f"'{found}' reads as a medical promise"))
    return problems


def public_phone(place: Location) -> str | None:
    """The official number, not the one on Google, which may be wrong. A closed location has none to give."""
    return place.phone if place.is_open and place.phone else None


def check_reply(text: str, client: Client, theme: str, decision: str, place: Location) -> list[Problem]:
    """`place` is the reviewed location."""
    phone = public_phone(place)
    rules = brand_rules(client.client_id)
    problems = common_problems(text, client, rules["reply_max_characters"], phone)
    text = clean(text)
    without_phone = _without_phone(text, phone)
    if without_phone == text and _any(INVITES_CONTACT, text):
        how = f"Add {phone}" if phone else "There is no number to give for this location. Leave it out"
        problems.append(Problem("no_contact", f"Asks the customer to get in touch without saying how. {how}"))
    if not place.is_open and (found := _any(INVITES_VISIT, text)):
        problems.append(Problem("closed", f"'{found}' invites the customer to a location that is closed"))
    if decision != Decision.AUTO_APPROVE and (found := _any(CHEERFUL, text)):
        problems.append(Problem("tone", f"'{found}' is too cheerful for a serious or suspicious review"))
    if found := _any(LIABILITY, text):
        problems.append(Problem("liability", f"'{found}' admits or denies fault"))
    if found := _any(COMPENSATION, text):
        problems.append(Problem("compensation", f"'{found}' offers something nobody has approved"))
    if found := _any(CLAIMED_ACTION, text):
        problems.append(Problem("claimed_action", f"'{found}' claims an action that nobody has confirmed"))
    if decision != Decision.AUTO_APPROVE and rules["max_emojis"] and EMOJI.search(text):
        problems.append(Problem("emoji", "Uses an emoji in a reply to a serious or suspicious review"))
    if rules["healthcare"] and (found := _any(PATIENT, text)):
        problems.append(Problem("patient_privacy", f"'{found}' could confirm that the reviewer is a patient"))
    for topic, themes in rules["topics_only_when_relevant"].items():
        if topic in text.casefold() and theme not in themes:
            problems.append(Problem("off_topic", f"Mentions the {topic}, which this review is not about"))
    remaining = without_phone
    for allowed in rules["allowed_numbers"]:
        remaining = remaining.replace(allowed, "")
    if found := NUMBER.search(remaining):
        problems.append(Problem("number", f"States a figure ('{found[0]}') that has not been checked"))
    return problems


# --- Repetition -----------------------------------------------------------------------------------


def _trigrams(text: str) -> set[str]:
    plain = " ".join(re.findall(r"[^\W_]+", text.casefold()))
    return {plain[i : i + 3] for i in range(max(1, len(plain) - 2))}


def similarity(first: str, second: str) -> float:
    """Share of three-letter sequences two texts have in common, from 0 to 1."""
    a, b = _trigrams(first), _trigrams(second)
    return len(a & b) / len(a | b)


def find_repeats(texts: dict[str, str], ignore: Iterable[str] = (), limit: float = 0.75) -> dict[str, str]:
    """Maps each repeated item to the earlier item it copies. `ignore` hides words such as area names."""
    hidden = [re.compile(rf"\b{re.escape(word)}\b", re.I) for word in sorted(ignore, key=len, reverse=True) if word]
    seen: dict[str, str] = {}
    repeats = {}
    for key, text in texts.items():
        for pattern in hidden:
            text = pattern.sub(" ", text)
        match = next((other for other, earlier in seen.items() if similarity(text, earlier) >= limit), None)
        if match is None:
            seen[key] = text
        else:
            repeats[key] = match
    return repeats
