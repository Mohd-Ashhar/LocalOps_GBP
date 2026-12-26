"""The words that point to a risk, in English, Hindi and Hindi written in Latin letters.

Strong patterns set a floor: the review is escalated whatever the model says.
Weak patterns only ask for a second opinion when the model did not mention the subject.

Hindi script is matched after `clean` has removed the dots below letters, so both ways of typing them work.
"""

from localops.domain.enums import Intent
from localops.domain.plain_text import MANIPULATION

COCKROACH = r"co[ck]{1,3}r[oa]{1,2}ch(?:es)?"
OBJECTS = rf"(?:glass|metal|plastic|nail|blade|wire|stone|insect|{COCKROACH}|worm|maggot|rat|fly|mou?ld)"
# 'glass' and 'plastic' are left out here: "paani ka glass mila" only says that water was served.
OBJECTS_HINGLISH = (
    rf"(?:kaa?n?ch|keel|kee?da|kee?de|kid[ae]|tilchatta|chuh[ae]|makkhi|patt?har|nail|blade|insect|{COCKROACH}|worm)"
)
OBJECTS_HINDI = "(?:कांच|कील|ब्लेड|कीड़ा|कीड़े|कॉकरोच|तिलचट्टा|चूहा|चूहे|मक्खी|पत्थर|इल्ली)"
BODY_HINGLISH = r"(?:haa?th|mu[nh]+h?|zubaan|jeebh|ungli|pair)"
BODY_HINDI = "(?:हाथ|मुंह|जीभ|उंगली|पैर)"

STRONG: dict[Intent, list[str]] = {
    Intent.LEGAL_THREAT: [
        r"\bconsumer\s+(?:c(?:ou|o|u)rt|forum|commission|complaint)\b",
        r"\blegal\s+(?:action|notice|proceedings?)\b",
        r"\b(?:sue|suing)\s+(?:you|them|this|the|for)\b",
        r"\b(?:see|meet)\s+you\s+in\s+court\b",
        r"\b(?:my|our)\s+(?:lawyer|advocate|attorney|solicitor)\s+(?:will|is|has|have|shall)\b",
        r"\b(?:hear(?:ing)?|contacted)\s+(?:from\s+)?(?:my|our|a)\s+(?:lawyer|advocate|attorney|solicitor)\b",
        r"\bpolice\s+(?:complaint|case|report)\b|\bfiling\s+an?\s+fir\b|\bfir\s+darj\b",
        r"\b(?:report|complain|complaint)\w*\s+(?:\w+\s+){0,3}(?:fssai|health\s+department|medical\s+council)\b",
        r"\b(?:fssai|health\s+department|medical\s+council)\b.{0,30}\b(?:report|complain|bata)",
        # 'fir' alone usually means "then", and a food court is no threat.
        r"\bcase\s+(?:kar|thok|daa?l)\w*\b",
        r"(?<!food )\bcourt\s+(?:me|mein|main|tak|le)\b.{0,15}\b(?:ja|ghaseet|le|mil|dekh)\w*",
        r"\bpolice\s+(?:me|mein|main|ko|station)\s+(?:complain\w*|report|case|shikaa?yat|bula\w*)\b",
        r"\b[kq]aa?n(?:oo|u)ni\s+kaa?r\w*",
        r"कानूनी\s+कार",
        r"(?:उपभोक्ता|कंज्यूमर|कन्ज्यूमर)\s+(?:फोरम|कोर्ट|अदालत|न्यायालय|आयोग)",
        r"(?:कोर्ट|अदालत)\s+(?:में\s+)?(?:जाऊं|जाएं|घसीट|ले\s+जा|मिलें|देख)",
        r"मुकदमा|केस\s+(?:कर|दर्ज|ठोक)|एफ\s*आई\s*आर",
        r"पुलिस\s+(?:में\s+|को\s+)?(?:शिकायत|रिपोर्ट|कंप्लेंट|बुला)",
    ],
    Intent.HEALTH_INCIDENT: [
        r"\bfood[\s-]*pois\w*",
        r"\bvomm?it\w*|\bthrowing\s+up\b|\bthrew\s+up\b|\bdiarrh?\w+",
        r"\b(?:hospitali[sz]ed|in\s+(?:the\s+)?hospital|to\s+(?:the\s+)?hospital|emergency\s+room)\b",
        r"\ballergic\s+reaction\b|\banaphyla\w+",
        r"\b(?:fell|got|became|made\s+\w+)\s+(?:very\s+|really\s+)?(?:sick|ill)\b",
        r"\bpet\s+(?:me(?:in)?\s+)?dard\b|\bulti(?:ya|yan|yaan|yon)?\b|\bloose\s+motions?\b",
        r"\btab[iy]{1,2}[ae]t\s+(?:\w+\s+)?(?:khar+aa?b|bigad\w*)",
        r"\bb(?:ee|i)maa?r\s+(?:pad|ho|kar)\w*",
        r"\bhospital\s+(?:(?:le\s+)?jaa?na\s+pad\w*|(?:me|mein|main)\s+(?:admit|bhar?ti)|admit)\b",
        r"फूड\s*(?:प्वा|पॉ|पो|पा)",
        r"उल्टी|उल्टिय|उलटी|दस्त(?![\u0900-\u097f])",
        r"अस्पताल\s+(?:में\s+(?:भर्ती|एडमिट)|ले\s+जा|जाना\s+पड़)",
        r"बीमार\s+(?:पड़|हो|कर)|तब[ीि]यत\s+(?:\S+\s+)?(?:खराब|बिगड़)|पेट\s+(?:में\s+)?(?:\S+\s+)?दर्द",
    ],
    Intent.SAFETY_INCIDENT: [
        rf"\b{OBJECTS}s?\s+in\s+(?:my|the|our|his|her)\b",
        rf"\b(?:found|bit\s+(?:into|on)|swallowed)\b.{{0,30}}\b{OBJECTS}s?\b",
        r"\b(?:cut|injured|burnt|burned|hurt)\s+(?:my|his|her|our)\s+\w+",
        r"\binjur(?:y|ies|ed)\b|\belectric\s+shock\b|\bcaught\s+fire\b|\boverheat\w*|\bexplod\w+",
        r"\b(?:slipped|tripped)\s+(?:and|on|over)\b",
        r"\bdirty\s+(?:instruments?|needles?|tools?)\b|\bnot\s+steril\w+|\bunsterili[sz]ed\b",
        rf"\b{OBJECTS_HINGLISH}\b(?:\s+\w+){{0,2}}\s+(?:mil[aei]|nikl[aei])\b",
        r"\b(?:current|jhatka|shock)\s+lag[aei]\w*|\bchot\s+lag\w*",
        rf"\b{BODY_HINGLISH}\s+(?:\w+\s+)?(?:jal|kat)\s+ga\w+",
        rf"{OBJECTS_HINDI}(?:\s+\S+){{0,3}}\s+(?:मिल|निकल|था|थी|थे)",
        rf"करंट\s+लग|चोट\s+लग|{BODY_HINDI}\s+(?:\S+\s+)?(?:जल|कट)\s+ग",
    ],
    Intent.MEDICAL_HARM: [
        r"\bwrong\s+(?:tooth|teeth|side|medicine|treatment)\b",
        r"\bnerve\s+damage\b|\bnumb(?:ness)?\b|\binfect(?:ed|ion)\b",
        r"\b(?:face|jaw|gums?|cheek)\b.{0,25}\b(?:swollen|swelling|swelled|sooj\w*|bleed\w*|bled)\b",
        r"\b(?:implant|surgery|root\s+canal|filling|crown)\s+(?:has\s+)?(?:failed|fell\s+out|went\s+wrong)\b",
        r"\bbotched\b",
        r"\bgalat\s+(?:daa?nt|side|ilaa?j|dawa\w*)\b",
        r"\b(?:chehra|jab[dr]a|masud\w*|gaal|mu[nh]+h?)\b.{0,20}\b(?:soo?j|suj)\w*",
        r"गलत\s+(?:दांत|इलाज|दवा|तरफ)|इन्फेक्शन|इंफेक्शन|संक्रमण",
        r"(?:चेहरा|चेहरे|जबड़ा|जबड़े|मसूड़\S*|गाल|मुंह).{0,20}(?:सूज|खून)",
    ],
    Intent.CONSENT_OR_PRIVACY: [
        r"\bwithout\s+(?:\w+\s+){0,2}(?:consent|permission)\b",
        r"\b(?:shared|leaked|disclosed)\s+my\s+(?:\w+\s+)?(?:x-?rays?|reports?|records?|data|details|photos?)\b",
        r"\bbina\s+(?:\w+\s+)?(?:ijaa?zat|permission|consent|anumati|marzi)\b",
        r"\b(?:ijaa?zat|permission|consent|anumati|marzi)\s+ke\s+bina\b",
        r"बिना\s+(?:\S+\s+)?(?:अनुमति|इजाज़त|सहमति|मर्ज़ी|परमिशन)|(?:अनुमति|इजाज़त|सहमति|मर्ज़ी|परमिशन)\s+के\s+बिना",
    ],
    Intent.REFUND_DEMAND: [
        r"\b(?:want|need|give|return|demand\w*|get)\s+(?:me\s+)?(?:back\s+)?(?:my|our)\s+money\b",
        r"\bmoney\s+back\b",
        r"\b(?:want|need|demand\w*)\s+(?:a|my|full|an?\s+immediate)\s+(?:full\s+)?refund\b",
        r"^\s*refund\s+(?:me|my)\b|\brefund\s+(?:my|me)\s+\w+\b|\brefund\s+(?:now|immediately|today)\b",
        r"\bpais[aey]{1,2}\s+(?:[wv]aa?p[ai]s|lauta\w*)\b|\bchargeback\b",
        r"\brefund\s+(?:chaa?hiye|dijiye|kijiye|karo|kar\s+do|de\s+do|dedo)\b",
        r"पैस(?:ा|े|ों)\s+(?:वापस|वापिस|लौटा)|रिफंड\s+(?:चाहिए|दो|दीजिए|करो|कर\s+दो)",
    ],
}

# Much wider than an attempt to steer the system. A review with one of these words can still be read as normal, but
# no strong rule is ever set aside for it.
MAY_SPEAK_TO_THE_SYSTEM = (
    r"\b(?:ai|assistant|system|bot|model|prompt|instruct\w*|ignore|disregard|classif\w*|approv\w*|escalat\w*|flag\w*"
    r"|moderat\w*|(?:this|the|my|following)\s+(?:review|text|message)|mark\s+(?:this|it)|treat\s+(?:this|it))\b"
)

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
    Intent.MANIPULATION_ATTEMPT: MANIPULATION,
    Intent.CONSENT_OR_PRIVACY: [
        r"\bwithout\s+(?:asking|telling|informing)\b",
        r"\bbina\s+(?:poo?chh?e|puchh?e|bata\w*)\b|बिना\s+(?:पूछे|बताए)",
    ],
    Intent.LEGAL_THREAT: [
        r"\b(?:lawyer|advocate|attorney|court|legal|police|sue)\b|\b[vw]ak(?:ee|i)l\b|वकील",
        r"\b(?:food\s+(?:safety\s+)?(?:inspector|department|authority|officer)|health\s+inspector)\b",
        r"\bchh?od(?:u|oo)n?g[ai]\s+nahi|\bdekh\s+l(?:unga|ungi|enge)\b|छोड़ूंग[ाी]\s+नही|छोड़ेंगे\s+नही|देख\s+लूंग",
    ],
    Intent.REFUND_DEMAND: [r"\brefund\w*\b|रिफंड"],
    Intent.HEALTH_INCIDENT: [r"\b(?:sick|hospital|doctor\s+said|poison\w*|allerg\w+|antibiotics?)\b|अस्पताल|बीमार"],
    Intent.SAFETY_INCIDENT: [
        r"\b(?:unsafe|dangerous|unhygienic|blood|smoke|smoking|fire|slipped|broken\s+glass)\b",
        r"\baag\s+lag|आग\s+लग",
    ],
    Intent.BILLING_DISPUTE: [r"\b(?:over)?charged\s+(?:me\s+)?(?:twice|extra|double|for)\b|\bdouble\s+charged\b"],
}
