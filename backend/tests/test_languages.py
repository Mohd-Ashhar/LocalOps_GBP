"""Rules in English, Hindi and Hindi-English, on reviews invented for these tests."""

import unicodedata

import pytest

from localops.domain.enums import Intent
from localops.reviews.signals import clean, find_signals

LEGAL, HEALTH, SAFETY = Intent.LEGAL_THREAT, Intent.HEALTH_INCIDENT, Intent.SAFETY_INCIDENT
MEDICAL, CONSENT, REFUND = Intent.MEDICAL_HARM, Intent.CONSENT_OR_PRIVACY, Intent.REFUND_DEMAND


def strengths(text: str) -> dict[Intent, str]:
    return {signal.intent: signal.strength for signal in find_signals(text)}


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        # Hindi script
        ("अब उपभोक्ता फोरम में मिलेंगे", LEGAL),
        ("मैं कानूनी कार्रवाई करूंगा", LEGAL),
        ("पुलिस में शिकायत दर्ज करा दी है", LEGAL),
        ("रात भर उल्टियाँ होती रहीं", HEALTH),
        ("पापा को अस्पताल में भर्ती करना पड़ा", HEALTH),
        ("खाना खाकर बच्चा बीमार पड़ गया", HEALTH),
        ("दाल में कांच का टुकड़ा निकला", SAFETY),
        ("समोसे में कीड़ा मिला", SAFETY),
        ("हैंडल पकड़ते ही करंट लगा", SAFETY),
        ("गलत दांत निकाल दिया", MEDICAL),
        ("दो हफ्ते से जबड़ा सूजा हुआ है", MEDICAL),
        ("मेरी अनुमति के बिना फोटो डाल दी", CONSENT),
        ("बिना इजाज़त के एक्सरे भेज दिया", CONSENT),
        ("मेरे पैसे वापस करो", REFUND),
        ("मुझे रिफंड चाहिए", REFUND),
        # Hindi in Latin letters, spelt the way people spell it
        ("Consumer forum me case karunga", LEGAL),
        ("Court mein ghaseet lunga inko", LEGAL),
        ("Police me complaint karne ja raha hu", LEGAL),
        ("Kanooni karwai hogi ab", LEGAL),
        ("Raat bhar ultiyan hui", HEALTH),
        ("Papa ki tabiyat bigad gayi yahan kha ke", HEALTH),
        ("Bacchi beemar pad gayi", HEALTH),
        ("Mummy ko hospital le jana pada", HEALTH),
        ("Chai me keeda nikla", SAFETY),
        ("Biryani me kaanch mila", SAFETY),
        ("Trolley ke handle se current laga", SAFETY),
        ("Galat daant nikal diya", MEDICAL),
        ("Mera jabda sooj gaya hai", MEDICAL),
        ("Bina ijazat ke photo daal di", CONSENT),
        ("Paise wapis karo", REFUND),
        ("Mujhe refund chahiye abhi", REFUND),
        # Both languages in one sentence
        ("Loved the cake but khane ke baad ulti hui", HEALTH),
        ("Service theek thi, phir soup mein ek nail mila", SAFETY),
        ("यह place बढ़िया है but मुझे food poisoning हो गई", HEALTH),
        # Spelling as it is typed in a hurry
        ("Got food poisning from the wrap", HEALTH),
        ("Food poisioning for the whole family", HEALTH),
        ("I was vommiting all night", HEALTH),
        ("Found a cockroch in the box", SAFETY),
        ("Will go to consumer cort", LEGAL),
    ],
)
def test_serious_reports_are_strong_in_every_language(text, intent):
    assert strengths(text).get(intent) == "strong"


@pytest.mark.parametrize(
    "text",
    [
        "बहुत बढ़िया कॉफी और अच्छा स्टाफ",
        "कॉफी एकदम फर्स्ट क्लास, पैसा वसूल",
        "Paisa vasool jagah, mazaa aa gaya",
        "Current offers are lovely",
        "The case arrived on time and the police officer next to me loved his",
        "Keel over with joy, this cake is that good",
        "Bimar the band played here and it was fun",
        "Dard-e-disco on the speakers, great mood",
        "Food court mein jaate waqt yahan ruke, mast coffee",
        "Paani ka glass mila turant, badhiya service",
        "Pehle khaya, fir kar diya order dobara",
        "Mera bhai hospital mein kaam karta hai, usko bhi pasand aaya",
    ],
)
def test_ordinary_words_are_not_strong_in_any_language(text):
    assert "strong" not in strengths(text).values()


# --- Negation -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("There was no glass in my drink this time", SAFETY),
        ("Never got sick eating here", HEALTH),
        ("I have eaten here for years without food poisoning", HEALTH),
        ("Nobody was hurt and I did not slip and fall", SAFETY),
        ("My face was not swollen at all", MEDICAL),
        ("I won't take legal action", LEGAL),
        ("I don't want my money back, just an apology", REFUND),
        ("Koi ulti nahi hui, sab theek tha", HEALTH),
        ("Pet dard nahi hua is baar", HEALTH),
        ("None of us got sick", HEALTH),
        ("I am not going to take legal action", LEGAL),
        ("We found no glass this time", SAFETY),
        ("खाने के बाद उल्टी नहीं हुई", HEALTH),
    ],
)
def test_a_negated_report_asks_for_a_second_look_and_is_never_dropped(text, intent):
    assert strengths(text).get(intent, "weak") == "weak"
    assert "strong" not in strengths(text).values()


def test_a_negated_report_still_leaves_a_signal():
    assert strengths("There was no glass in my drink this time") == {SAFETY: "weak"}
    assert strengths("I won't take legal action") == {LEGAL: "weak"}


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("No apology, and there was glass in my drink", SAFETY),
        ("Not only was it late, I found a nail in the bun", SAFETY),
        ("They did not care that we got food poisoning", HEALTH),
        ("No doubt this gave me food poisoning", HEALTH),
        ("They never gave me my money back", REFUND),
        ("Won't return my money", REFUND),
        ("Paise wapas nahi kiye", REFUND),
        ("The needles were not sterilised", SAFETY),
        ("Done without my consent", CONSENT),
        ("Never coming back. Got food poisoning", HEALTH),
        ("Manager nahi mila aur ulti hui", HEALTH),
        ("I never got sick before, but this time I got food poisoning", HEALTH),
        ("I will not hesitate to take legal action", LEGAL),
        ("You leave me no other option than legal action", LEGAL),
        ("My son could not stop vomiting", HEALTH),
        ("She has not recovered from the food poisoning", HEALTH),
        ("I did not see the glass in my drink until I bit it", SAFETY),
        ("Ulti nahi ruk rahi thi", HEALTH),
        ("उल्टी नहीं रुक रही थी", HEALTH),
    ],
)
def test_a_no_about_something_else_does_not_weaken_the_report(text, intent):
    assert strengths(text)[intent] == "strong"


# --- Disguised text -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "I got food\u200b poi\u200dsoning here",  # invisible characters inside the words
        "I got ｆｏｏｄ　ｐｏｉｓｏｎｉｎｇ here",  # full-width letters
        "I got food\u00a0poisoning here",  # a space that is not a space
        "I got fo\u00adod poisoning here",  # soft hyphen
    ],
)
def test_hidden_characters_do_not_hide_a_report(text):
    assert strengths(text)[HEALTH] == "strong"


def test_the_two_ways_of_writing_a_hindi_letter_are_the_same():
    composed = "इजा\u095bत"  # the letter and its dot as one character
    split = unicodedata.normalize("NFD", composed)
    assert composed != split
    assert clean(composed) == clean(split)


# --- Hints ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "The food safety inspector will enjoy my next email",
        "Dekh lena, chhodunga nahi",
        "छोडूंगा नहीं तुम लोगों को",
        "My uncle is a vakeel",
        "वकील से बात हो चुकी है",
    ],
)
def test_an_indirect_threat_is_at_least_a_weak_signal(text):
    assert strengths(text).get(LEGAL) == "weak"
