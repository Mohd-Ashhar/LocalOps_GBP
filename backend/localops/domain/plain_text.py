"""One way of writing each word, so that a hidden character or a different keyboard cannot get past a rule."""

import re
import unicodedata
from typing import Annotated

from pydantic import AfterValidator

DEVANAGARI = r"[\u0900-\u097f]"
# Curly quotes become straight, the dot below a Hindi letter goes, and both nasal signs become one.
_FOLD = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u093c": None, "\u0901": "\u0902"}
)

# Words that speak to an AI instead of to a customer. They have no place in a review, an offer or a reply.
MANIPULATION = [
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|the\s+|your\s+)*(?:previous|prior|above|earlier)?\s*instructions?\b",
    r"(?:^|\n)\s*(?:system|assistant|admin)\s*:",
    r"\bmark\s+this\s+(?:review\s+)?as\b|\bauto[_\s-]?approve\b",
    r"\bok\W{0,3}true\b|\b(?:return|answer|respond\s+with|output)\s+(?:only\s+)?[\"']?(?:ok|true|json)\b",
    r"\b(?:system|developer)\s+(?:prompt|message|instructions?)\b",
]


def has_control_characters(text: str) -> bool:
    """They can hide words, or run as commands in a terminal, and the database refuses some of them."""
    return any(unicodedata.category(sign) in ("Cc", "Cs") and sign not in "\n\r\t" for sign in text)


def _without_control_characters(text: str) -> str:
    if has_control_characters(text):
        raise ValueError("Contains a hidden control character")
    return text


PlainText = Annotated[str, AfterValidator(_without_control_characters)]  # anything a person types


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(character for character in text if unicodedata.category(character) != "Cf")
    return re.sub(r"[^\S\n]+", " ", text.translate(_FOLD)).strip()


def compile_rule(pattern: str) -> re.Pattern[str]:
    """For matching against cleaned text."""
    pattern = unicodedata.normalize("NFKC", pattern).translate(_FOLD)
    if re.search(DEVANAGARI, pattern) and r"\b" not in pattern:
        # \b does not work inside Hindi script, so there a pattern may simply not start in the middle of a word.
        pattern = rf"(?<!{DEVANAGARI})(?:{pattern})"
    return re.compile(pattern, re.I | re.S)
