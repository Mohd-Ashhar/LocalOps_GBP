"""One way of writing each word, so that a hidden character or a different keyboard cannot get past a rule."""

import re
import unicodedata

DEVANAGARI = r"[\u0900-\u097f]"
# Curly quotes become straight, the dot below a Hindi letter goes, and both nasal signs become one.
_FOLD = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u093c": None, "\u0901": "\u0902"}
)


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
