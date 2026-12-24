"""Checks on every reply and post before a human sees it, and again after every edit. Code only."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from localops.domain.enums import Decision
from localops.domain.models import Client
from localops.settings import load_config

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

LIABILITY = [
    r"\b(?:our|my)\s+(?:fault|mistake|error|negligence)\b",
    r"\bwe\s+(?:are|were)\s+(?:\w+\s+)?(?:responsible|liable|negligent|at\s+fault|to\s+blame)\b",
    r"\bwe\s+(?:admit|accept\s+(?:full\s+)?(?:responsibility|liability|blame))\b",
    r"\bwe\s+(?:deny|dispute|reject)\b|\b(?:did\s+not|didn't|never)\s+happen\b",
]
COMPENSATION = [
    r"\b(?:we(?:'ll| will| can)|happy to|glad to)\s+(?:\w+\s+){0,3}(?:refund|reimburse|compensate|replace)\b",
    r"\b(?:full|partial|immediate)\s+refund\b|\bmoney\s+back\b|\bcompensation\b",
    r"\b(?:on\s+the\s+house|free\s+(?:coffee|drink|visit|replacement|treatment|repair|check-?up))\b",
]
MEDICAL_PROMISE = [
    r"\bpain[\s-]*(?:free|less)\w*\b|\brisk[\s-]*free\b|\bcompletely\s+safe\b|\bno\s+(?:pain|risk|side\s+effects?)\b",
    r"\bguarant\w+|\bpermanent(?:ly)?\b|\binstant(?:ly)?\b|\b(?:heal|cure)s?\s+you\w*\b|\b100\s*%",
]
# A public reply must not confirm that the reviewer is a patient.
PATIENT = [
    r"\bpatients?\b",
    r"\b(?:your|the|his|her)\s+(?:\w+\s+)?(?:visit|treatment|procedure|appointment|surgery|implants?|extraction|"
    r"x-?rays?|scans?|records?|reports?|results?|diagnosis|consultation|dentist|doctor)\b",
    r"\b(?:visiting|visited|choosing|chose)\s+(?:us|our)\b|\b(?:treat|treated|treating|seeing|saw|see)\s+you\b",
    r"\b(?:when|while|since|after)\s+you\s+(?:were|came|visited)\b|\bsee\s+you\s+(?:again|soon)\b",
    r"\btrust(?:ing)?\s+us\s+with\b|\bcaring\s+for\s+you\b|\btaking\s+care\s+of\s+you\b",
    # Accepting a detail as true says they were there: the wait, how it went, what was explained.
    r"\b(?:the|your|this|that)\s+(?:\w+\s+)?(?:wait|delay)\b|\byou\s+(?:waited|noticed)\b|\bwent\s+(?:so\s+)?(?:well|smoothly)\b",
    r"\b(?:explained|explaining\s+\w+)\s+to\s+you\b|\bsamjh(?:aya|aye|ayi|ane|ana)\b|\bsamajh\s+(?:aaya|aya|mein\s+aaya)\b",
    r"\byour\s+(?:\w+\s+)?experience\s+(?:with\s+us|here|at)\b",
]
# Says something has been done or will change. Nobody has done it when the reply is drafted.
CLAIMED_ACTION = [
    r"\bwe(?:'ve|\s+have)\s+(?:\w+\s+)?(?:passed|shared|forwarded|told|spoken|raised|addressed|fixed|changed|improved|updated)\b",
    r"\b(?:we(?:'ll|\s+will)|happily)\s+(?:\w+\s+)?(?:pass|share|forward|fix|change|improve|update|make\s+sure)\b",
    r"\b(?:being|been)\s+(?:looked\s+(?:at|into)|investigated|reviewed)\b",
]


@dataclass(frozen=True)
class Problem:
    code: str
    message: str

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


def _any(patterns: Iterable[str], text: str) -> str | None:
    for pattern in patterns:
        if match := re.search(pattern, text, re.I):
            return match[0]
    return None


def common_problems(text: str, client: Client, max_characters: int) -> list[Problem]:
    rules = brand_rules(client.client_id)
    problems = []
    if not text.strip():
        return [Problem("empty", "The text is empty")]
    if len(text) > max_characters:
        problems.append(Problem("too_long", f"{len(text)} characters; the limit is {max_characters}"))
    for phrase in client.never_say:
        if contains_banned(text, phrase):
            problems.append(Problem("never_say", f"Uses '{phrase}', which this client never says"))
    if (count := len(EMOJI.findall(text))) > rules["max_emojis"]:
        problems.append(Problem("emoji", f"{count} emojis; this client allows {rules['max_emojis']}"))
    if EMAIL.search(text) or LINK.search(text) or PHONE.search(text):
        problems.append(Problem("contact_details", "Contains a link, email address or phone number"))
    if client.escalation_contact.casefold() in text.casefold():
        problems.append(Problem("internal_contact", "Reveals the internal escalation contact"))
    if "{" in text or "}" in text:
        problems.append(Problem("placeholder", "Contains an unfilled placeholder"))
    if rules["healthcare"] and (found := _any(MEDICAL_PROMISE, text)):
        problems.append(Problem("medical_promise", f"'{found}' reads as a medical promise"))
    return problems


def check_reply(text: str, client: Client, theme: str, decision: str) -> list[Problem]:
    rules = brand_rules(client.client_id)
    problems = common_problems(text, client, rules["reply_max_characters"])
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
    remaining = text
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
