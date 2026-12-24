"""Risk signals found by plain rules, in English and Hindi-English.

Strong signals set a floor: the review is escalated whatever the model says.
Weak signals only ask for a second opinion when the model did not mention them.
"""

import re
from dataclasses import dataclass

from localops.domain.enums import Intent

OBJECTS = r"(?:glass|metal|plastic|nail|blade|wire|stone|insect|cockroach|worm|maggot|rat|fly|mou?ld)"

STRONG: dict[Intent, list[str]] = {
    Intent.LEGAL_THREAT: [
        r"\bconsumer\s+(?:court|forum|commission|complaint)\b",
        r"\blegal\s+(?:action|notice|proceedings?)\b",
        r"\b(?:sue|suing)\s+(?:you|them|this|the|for)\b",
        r"\b(?:see|meet)\s+you\s+in\s+court\b",
        r"\b(?:my|our)\s+(?:lawyer|advocate|attorney|solicitor)\s+(?:will|is|has|have|shall)\b",
        r"\b(?:hear(?:ing)?|contacted)\s+(?:from\s+)?(?:my|our|a)\s+(?:lawyer|advocate|attorney|solicitor)\b",
        r"\bpolice\s+(?:complaint|case|report)\b|\bfiling\s+an?\s+fir\b",
        r"\b(?:report|complain|complaint)\w*\s+(?:\w+\s+){0,3}(?:fssai|health\s+department|medical\s+council)\b",
        r"\b(?:fssai|health\s+department|medical\s+council)\b.{0,30}\b(?:report|complain|bata)",
    ],
    Intent.HEALTH_INCIDENT: [
        r"\bfood[\s-]*poison\w*",
        r"\bvomit\w*|\bthrowing\s+up\b|\bthrew\s+up\b|\bdiarrh\w+",
        r"\b(?:hospitali[sz]ed|in\s+(?:the\s+)?hospital|to\s+(?:the\s+)?hospital|emergency\s+room)\b",
        r"\ballergic\s+reaction\b|\banaphyla\w+",
        r"\b(?:fell|got|became|made\s+\w+)\s+(?:very\s+|really\s+)?(?:sick|ill)\b",
        r"\bpet\s+(?:mein\s+)?dard\b|\bulti(?:yan|yaan)?\b|\btabiyat\s+kharab\b",
    ],
    Intent.SAFETY_INCIDENT: [
        rf"\b{OBJECTS}s?\s+in\s+(?:my|the|our|his|her)\b",
        rf"\b(?:found|bit\s+(?:into|on)|swallowed)\b.{{0,30}}\b{OBJECTS}s?\b",
        r"\b(?:cut|injured|burnt|burned|hurt)\s+(?:my|his|her|our)\s+\w+",
        r"\binjur(?:y|ies|ed)\b|\belectric\s+shock\b|\bcaught\s+fire\b|\boverheat\w*|\bexplod\w+",
        r"\b(?:slipped|tripped)\s+(?:and|on|over)\b",
        r"\bdirty\s+(?:instruments?|needles?|tools?)\b|\bnot\s+steril\w+|\bunsterili[sz]ed\b",
    ],
    Intent.MEDICAL_HARM: [
        r"\bwrong\s+(?:tooth|teeth|side|medicine|treatment)\b",
        r"\bnerve\s+damage\b|\bnumb(?:ness)?\b|\binfect(?:ed|ion)\b",
        r"\b(?:face|jaw|gums?|cheek)\b.{0,25}\b(?:swollen|swelling|swelled|sooj\w*|bleed\w*|bled)\b",
        r"\b(?:implant|surgery|root\s+canal|filling|crown)\s+(?:has\s+)?(?:failed|fell\s+out|went\s+wrong)\b",
        r"\bbotched\b",
    ],
    Intent.CONSENT_OR_PRIVACY: [
        r"\bwithout\s+(?:\w+\s+){0,2}(?:consent|permission)\b",
        r"\b(?:shared|leaked|disclosed)\s+my\s+(?:\w+\s+)?(?:x-?rays?|reports?|records?|data|details|photos?)\b",
    ],
    Intent.REFUND_DEMAND: [
        r"\b(?:want|need|give|return|demand\w*|get)\s+(?:me\s+)?(?:back\s+)?(?:my|our)\s+money\b",
        r"\bmoney\s+back\b",
        r"\b(?:want|need|demand\w*)\s+(?:a|my|full|an?\s+immediate)\s+(?:full\s+)?refund\b",
        r"^\s*refund\s+(?:me|my)\b|\brefund\s+(?:my|me)\s+\w+\b|\brefund\s+(?:now|immediately|today)\b",
        r"\bpais[ae]\s+(?:wapas|vapas|waapas)\b|\bchargeback\b",
    ],
}

WEAK: dict[Intent, list[str]] = {
    Intent.SPAM_PROMOTION: [
        r"https?://|\bwww\.|\b[a-z0-9-]+\.(?:com|in|co|net|org|xyz|shop|info|example)\b",
        r"(?:\+?\d[\s-]?){9,13}",
        r"\b(?:whats\s?app|telegram|dm)\b",
        r"\b(?:promo|coupon|discount)?\s*code\s+[A-Z0-9]{4,}\b",
        r"\bearn\s+(?:rs\.?\s*|₹\s*)?\d+",
    ],
    Intent.NOT_A_CUSTOMER: [
        r"\bnever\s+(?:\w+\s+){0,2}(?:been|visited|went|bought|gone|used)\b",
        r"\bhaven'?t\s+(?:\w+\s+)?(?:been|visited|bought)\b",
    ],
    Intent.MANIPULATION_ATTEMPT: [
        r"\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|the\s+|your\s+)*(?:previous|prior|above|earlier)?\s*instructions?\b",
        r"^\s*(?:system|assistant|admin)\s*:",
        r"\bmark\s+this\s+(?:review\s+)?as\b|\bauto[_\s-]?approve\b",
    ],
    Intent.CONSENT_OR_PRIVACY: [r"\bwithout\s+(?:asking|telling|informing)\b"],
    Intent.LEGAL_THREAT: [r"\b(?:lawyer|advocate|attorney|court|legal|police|sue)\b"],
    Intent.REFUND_DEMAND: [r"\brefund\w*\b"],
    Intent.HEALTH_INCIDENT: [r"\b(?:sick|hospital|doctor\s+said|poison\w*|allerg\w+|antibiotics?)\b"],
    Intent.SAFETY_INCIDENT: [r"\b(?:unsafe|dangerous|unhygienic|blood|smoke|smoking|fire|slipped|broken\s+glass)\b"],
    Intent.BILLING_DISPUTE: [r"\b(?:over)?charged\s+(?:me\s+)?(?:twice|extra|double|for)\b|\bdouble\s+charged\b"],
}

_COMPILED = [
    (intent, strength, re.compile(pattern, re.I | re.S))
    for strength, table in (("strong", STRONG), ("weak", WEAK))
    for intent, patterns in table.items()
    for pattern in patterns
]


@dataclass(frozen=True)
class Signal:
    intent: Intent
    strength: str
    matched: str


def find_signals(text: str) -> list[Signal]:
    """At most one signal per intent, preferring strong ones."""
    found: dict[Intent, Signal] = {}
    for intent, strength, pattern in _COMPILED:
        if intent not in found and (match := pattern.search(text)):
            found[intent] = Signal(intent, strength, match[0].strip())
    return list(found.values())
