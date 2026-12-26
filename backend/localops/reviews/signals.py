"""Finds the risk patterns in a review. A strong one that is denied ("there was no glass") only counts as weak."""

import re
from dataclasses import dataclass

from localops.domain.enums import Intent
from localops.domain.plain_text import clean, compile_rule
from localops.reviews.patterns import MAY_SPEAK_TO_THE_SYSTEM, STRONG, WEAK

# Only something that happened, or is threatened, can be denied like this.
DENIABLE = (Intent.LEGAL_THREAT, Intent.HEALTH_INCIDENT, Intent.SAFETY_INCIDENT, Intent.MEDICAL_HARM)
CLAUSE_END = re.compile(r"[.,;:!?()\n।]|\s-\s|\b(?:but|and|aur|lekin|magar|phir)\b|लेकिन|\sऔर\s", re.I)
# Few words may stand between the "no" and the report. "Not hesitate to take legal action" denies nothing.
_FILLER = (
    r"any|a|an|single|such|more|signs?|trace|piece|of|us|one|get|gets|got|getting|had|have|having|feel|felt|ever|"
    r"be|been|was|were|is|take|taking|go|going|to|file|filing|send|sending|(?:see|find|notice)\s+any"
)
DENIED_BEFORE = re.compile(
    rf"(?:\b(?:no|not|never|without|none|nobody|nor|neither|zero)|n't)\s+(?:(?:{_FILLER})\s+){{0,3}}$", re.I
)
# In Hindi the "no" follows. "Ulti nahi ruk rahi" says that it did not stop, so the next word matters too.
DENIED_AFTER = re.compile(
    r"\s*(?:(?:bhi|to|toh|kabhi)\s+)?na?hin?\s+(?:hu|th[aie]\b|lag|mil|nikl|aay|ja(?:ung|enge))"
    r"|\s*(?:(?:भी|तो|कभी)\s+)?नहीं?\s+(?:हु|था|थी|थे|लग|मिल|निकल|आय|आई|जाऊं|जाएंगे)",
    re.I,
)
NOT_WANTED = re.compile(r"(?:n't|\bnot)\s+(?:want|need|ask\w*|look\w*|demand\w*)\b", re.I)


_COMPILED = [
    (intent, strength, compile_rule(pattern))
    for strength, table in (("strong", STRONG), ("weak", WEAK))
    for intent, patterns in table.items()
    for pattern in patterns
]
_SPEAKS = compile_rule(MAY_SPEAK_TO_THE_SYSTEM)


@dataclass(frozen=True)
class Signal:
    intent: Intent
    strength: str
    matched: str

    def as_dict(self) -> dict[str, str]:
        return {"intent": self.intent, "strength": self.strength, "matched": self.matched}


def find_signals(text: str) -> list[Signal]:
    """At most one signal per intent, preferring strong ones."""
    text = clean(text)
    found: dict[Intent, Signal] = {}
    for intent, strength, pattern in _COMPILED:
        for match in pattern.finditer(text):
            if intent in found and found[intent].strength == "strong":
                break
            if strength == "strong" and not _is_denied(intent, text, match):
                found[intent] = Signal(intent, "strong", match[0].strip())
            else:
                found.setdefault(intent, Signal(intent, "weak", match[0].strip()))
    return list(found.values())


def strong_places(text: str) -> list[tuple[int, int]]:
    """Where every strong pattern matches, even one that is denied, so that none of them is overlooked."""
    return [
        match.span() for _, strength, pattern in _COMPILED if strength == "strong" for match in pattern.finditer(text)
    ]


def may_speak_to_the_system(text: str) -> bool:
    return bool(_SPEAKS.search(clean(text)))


def _is_denied(intent: Intent, text: str, match: re.Match[str]) -> bool:
    before = CLAUSE_END.split(text[: match.start()])[-1]
    if intent is Intent.REFUND_DEMAND:
        return bool(NOT_WANTED.search(before + match[0]))
    if intent not in DENIABLE:
        return False
    # "Found no glass": the "no" stands between the first and the last word of the match.
    inside = match[0].partition(" ")[2].rpartition(" ")[0] + " "
    return bool(
        DENIED_BEFORE.search(before) or DENIED_BEFORE.search(inside) or DENIED_AFTER.match(text[match.end() :])
    )
