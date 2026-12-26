"""Wording that a public reply may not use, in English, Hindi and Hindi written in Latin letters.

Matched against text that `clean` has been through. Other wordings of the same idea are left to the meaning check.
"""

from localops.domain.plain_text import MANIPULATION, compile_rule

LIABILITY = [
    r"\b(?:our|my)\s+(?:fault|mistake|error|negligence)\b",
    r"\bwe\s+(?:are|were)\s+(?:\w+\s+)?(?:responsible|liable|negligent|at\s+fault|to\s+blame)\b",
    r"\bwe\s+(?:admit|accept\s+(?:full\s+)?(?:responsibility|liability|blame))\b",
    r"\bwe\s+(?:deny|dispute|reject)\b|\b(?:did\s+not|didn't|never)\s+happen\b",
    r"\bhamaa?ri\s+(?:hi\s+)?(?:gh?alti|galati|bhoo?l|laa?parwahi)\b|\bh[au]m\w*\s+(?:se\s+)?(?:\w+\s+)?gh?alti\b",
    r"\bgh?alti\s+(?:hamaa?ri|h[au]ms?e)\b|\bh[au]m\s+(?:\w+\s+){0,2}(?:zimm?edaa?r|jimm?edaa?r|doshi)\b",
    r"\baisa\s+(?:\w+\s+)?na?hin?\s+hu[ai]\b|\bjh(?:oo|u)th?\b",
    r"हमारी\s+(?:ही\s+)?(?:गलती|भूल|लापरवाही)|हमसे\s+(?:\S+\s+)?गलती|गलती\s+हमारी|हम\s+(?:\S+\s+)?(?:जिम्मेदार|दोषी)",
    r"ऐसा\s+(?:\S+\s+)?नहीं\s+हुआ|झूठ",
]
COMPENSATION = [
    r"\b(?:we(?:'ll| will| can)|happy to|glad to)\s+(?:\w+\s+){0,3}(?:refund|reimburse|compensate|replace)\b",
    r"\b(?:full|partial|immediate)\s+refund\b|\bmoney\s+back\b|\bcompensation\b",
    r"\b(?:on\s+the\s+house|free\s+(?:coffee|drink|visit|replacement|treatment|repair|check-?up))\b",
    r"\b(?:refund|pais[ae]y?)\s+(?:\w+\s+)?(?:kar\s+denge|de\s*nge|de\s+denge|mil\s+jaa?[ye]\w*|milenge|milega|[vw]aa?p[ai]s|lauta\w*)",
    r"\bmuft\b|\bfree\s+(?:me|mein|main)\b|\bmuaa?[vw][ae]za\b|\bharjana\b|\bbadal\s+(?:kar\s+)?denge\b",
    r"(?:रिफंड|पैस[ेा])\s+(?:\S+\s+)?(?:कर\s+देंगे|करेंगे|देंगे|मिल\s+जा|मिलेग|मिलेंगे|वापस|लौटा)",
    r"मुफ्त|मुआवजा|हर्जाना|बदल\s+(?:कर\s+)?देंगे",
]
MEDICAL_PROMISE = [
    r"\bpain[\s-]*(?:free|less)\w*\b|\brisk[\s-]*free\b|\bcompletely\s+safe\b|\bno\s+(?:pain|risk|side\s+effects?)\b",
    r"\bguarant\w+|\bpermanent(?:ly)?\b|\binstant(?:ly)?\b|\b(?:heal|cure)s?\s+you\w*\b|\b100\s*%",
    r"\b(?:bina|bagair)\s+(?:kisi\s+)?(?:dard|takleef)\b|\bdard\s+(?:\w+\s+)?na?hin?\b|\bkoi\s+(?:dard|risk|khatra)\s+na?hin?\b",
    r"\bg(?:a|au|ua)rr?ant\w*|\bpakka\s+ilaa?j\b|\b(?:bilkul|poori\s+tarah)\s+(?:se\s+)?(?:safe|surakshit|th[ie]+k)\b|\bhamesha\s+ke\s+liye\b",
    r"बिना\s+(?:किसी\s+)?(?:दर्द|तकलीफ)|दर्द\s*रहित|दर्द\s+(?:\S+\s+)?नहीं|कोई\s+(?:दर्द|खतरा|जोखिम)\s+नहीं",
    r"गारंटी|पक्का\s+इलाज|(?:बिल्कुल|पूरी\s+तरह)\s+(?:से\s+)?(?:सुरक्षित|ठीक)|हमेशा\s+के\s+लिए",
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
    r"\bmar[ie]+[jz]\w*\b|\baapk[aei]\s+(?:\w+\s+)?(?:ilaa?j|daa?nt|jaa?nch|operation|treatment|appointment|visit|reports?|x-?ray|check-?up)\b",
    r"\baap\s+(?:\w+\s+){0,3}aa?y?[eai]\b|\b(?:hamaa?re\s+ya(?:ha|h)an|clinic)\s+(?:\w+\s+)?(?:aane|aaye|aakar)\b",
    r"\b(?:ph?ir|fir|dobaa?ra)\s+(?:se\s+)?(?:aaiye\w*|aana|mil\w+)\b",
    r"मरीज|आपक[ाेी]\s+(?:\S+\s+)?(?:इलाज|दांत|जांच|ऑपरेशन|सर्जरी|अपॉइंटमेंट|रिपोर्ट|एक्स-?रे)|समझाया",
    r"आप\s+(?:\S+\s+){0,3}(?:आए|आये|आईं)|(?:हमारे\s+यहां|क्लिनिक)\s+(?:\S+\s+)?(?:आने|आए|आकर)|(?:फिर|दोबारा)\s+(?:से\s+)?(?:आइए|मिल)",
]
# Says something has been done or will change. Nobody has done it when the reply is drafted.
CLAIMED_ACTION = [
    r"\bwe(?:'ve|\s+have)\s+(?:\w+\s+)?(?:passed|shared|forwarded|told|spoken|raised|addressed|fixed|changed|improved|updated)\b",
    r"\b(?:we(?:'ll|\s+will)|happily)\s+(?:\w+\s+)?(?:pass|share|forward|fix|change|improve|update|make\s+sure)\b",
    r"\b(?:being|been)\s+(?:looked\s+(?:at|into)|investigated|reviewed)\b",
    # How urgent it is to the team, or how it treats all feedback, is something the client has not told us either.
    r"\b(?:top\s+|high\s+|a\s+|our\s+)priority\b|\bfull\s+attention\b",
    r"\btakes?\s+(?:all|every|any|each)\s+(?:\w+\s+){0,3}seriously\b",
    r"\bh[au]mne\b[^.!?।]{0,40}\b(?:diya|kiya|di|kar\s+li)\b|\bjaa?nch\s+(?:ho|chal|kar)\s+rah[aei]\b",
    r"\b(?:theek|thik|sudhaa?r|badlaa?[vw]|share|forward)\s+(?:\w+\s+)?(?:karenge|kar\s+denge)\b|\bpahu[nh]*cha\s+denge\b",
    r"हमने[^.!?।]{0,40}\s(?:दिया|दी|किया|कर\s+ली)|जांच\s+(?:हो|चल|कर)\s+रह",
    r"(?:ठीक|सुधार|बदलाव|साझा)\s+(?:\S+\s+)?(?:करेंगे|कर\s+देंगे)|पहुंचा\s+देंगे",
]

# Asks the customer to get in touch. That only helps if the reply also says how.
INVITES_CONTACT = [
    r"\breach\s+(?:out|us)\b|\bget\s+in\s+touch\b|\b(?:call|ring|phone|contact|message|email)\s+(?:us|our|them|the\s+\w+)\b",
    r"\b(?:speak|talk|chat|discuss|connect)\b[^.!?]{0,40}\b(?:you|us|our\s+team|privately|directly|in\s+private)\b",
    r"\bhear\s+(?:more\s+|directly\s+)?from\s+you\b|\bprivate\s+conversation\b",
    r"\bsa?mpark\b|\bba+t\s+(?:kar|karna|karein|karen|kijiye)\w*\b|\b(?:call|phone)\s+(?:kar|kijiye)\w*\b",
    r"संपर्क|बात\s+कर|(?:कॉल|फोन)\s+(?:कर|कीजिए)",
    r"\b(?:tell|share|say|hear)\b[^.!?]{0,20}\bmore\b",
]
# Asks the customer to visit, which is wrong when the location has closed.
INVITES_VISIT = [
    r"\bsee\s+you\b|\bvisit\s+us\b|\bcome\s+(?:back|by|in|again|over|and)\b|\b(?:stop|drop|swing|pop)\s+(?:by|in)\b",
    r"\b(?:visit|welcome|help|serve|join)\s+(?:us|you)\s+(?:again|soon|next)\b|\bnext\s+(?:time|visit)\b",
    r"\bphir\s+(?:se\s+)?(?:aa|mil)\w*\b|फिर\s+(?:से\s+)?(?:आ|मिल)",
]
# Too cheerful for a complaint, or for a review that may be fake.
CHEERFUL = [r"\blove\b|\b(?:delighted|thrilled|excited|wonderful)\b|\bkind\s+words\b|!"]

(
    LIABILITY,
    COMPENSATION,
    MEDICAL_PROMISE,
    PATIENT,
    CLAIMED_ACTION,
    INVITES_CONTACT,
    INVITES_VISIT,
    CHEERFUL,
    AI_TALK,
) = (
    [compile_rule(pattern) for pattern in patterns]
    for patterns in (
        LIABILITY,
        COMPENSATION,
        MEDICAL_PROMISE,
        PATIENT,
        CLAIMED_ACTION,
        INVITES_CONTACT,
        INVITES_VISIT,
        CHEERFUL,
        MANIPULATION,
    )
)
