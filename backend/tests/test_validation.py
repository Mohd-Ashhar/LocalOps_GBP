import pytest

from localops.llm.gateway import CallContext, LlmFailure
from localops.validation.meaning import check_meaning
from localops.validation.text import check_reply, common_problems, contains_banned, find_repeats
from tests.factories import client
from tests.fakes import fake_gateway, script

# Brand settings are keyed by client ID, so these stand-ins borrow the real IDs with synthetic names.
COFFEE = client(client_id="G1", never_say=["cheap", "Starbucks", "guarantee"])
DENTAL = client(client_id="G2", never_say=["painless guaranteed", "cure", "best dentist"])
LUGGAGE = client(client_id="G3", never_say=["lifetime warranty", "unbreakable", "cheap"])


def codes(text, who=COFFEE, theme="service", decision="auto_approve") -> set[str]:
    return {problem.code for problem in check_reply(text, who, theme, decision)}


@pytest.mark.parametrize(
    ("phrase", "text"),
    [
        ("guarantee", "Quality is guaranteed"),
        ("guarantee", "We are guaranteeing it"),
        ("cheap", "The cheapest in town"),
        ("cure", "A lasting CURE"),
        ("cure", "This is curing gum trouble"),
        ("painless guaranteed", "Guaranteed painless visits"),
        ("painless guaranteed", "Painless, and we guarantee it"),
        ("best dentist", "The best dentists around"),
        ("lifetime warranty", "A warranty for a lifetime"),
    ],
)
def test_banned_phrases_are_caught_in_other_forms(phrase, text):
    assert contains_banned(text, phrase)


@pytest.mark.parametrize(
    ("phrase", "text"),
    [
        ("cure", "Your details are secure and accurate"),
        ("cheap", "Good value every day"),
        ("best dentist", "We wish you the best. Ask a dentist about it"),
        ("lifetime warranty", "It comes with a 2-year warranty"),
        ("painless guaranteed", "We aim for painless visits"),
    ],
)
def test_ordinary_words_are_not_mistaken_for_banned_ones(phrase, text):
    assert not contains_banned(text, phrase)


def test_emoji_limits_follow_the_brand():
    assert "emoji" not in codes("Thanks for this 👍🏽")
    assert "emoji" in codes("Thanks for this 👍🏽 ☕")
    assert "emoji" in codes("Thank you for the kind words 🙂", DENTAL)


@pytest.mark.parametrize(
    "text",
    ["Write to help@shop.example", "See www.shop.example/x", "Go to win-now.xyz today", "Call +91 80 5550 0001"],
)
def test_contact_details_are_never_repeated(text):
    assert "contact_details" in codes(text)


def test_internal_contacts_and_open_placeholders_are_blocked():
    assert "internal_contact" in codes("Please ask ops@example.test")
    assert "placeholder" in codes("Hi {first_name}, thanks")


@pytest.mark.parametrize(
    "text", ["Sorry, this was our mistake.", "We are fully responsible for this.", "This did not happen."]
)
def test_fault_is_neither_admitted_nor_denied(text):
    assert "liability" in codes(text)


@pytest.mark.parametrize(
    "text", ["We'll refund you", "We will happily replace it", "Have a free coffee next time", "Expect a full refund"]
)
def test_nothing_is_promised(text):
    assert "compensation" in codes(text)


@pytest.mark.parametrize(
    "text",
    [
        "Thank you for choosing our clinic",
        "We are glad your treatment went well",
        "It was a pleasure seeing you",
        "Hope to see you again",
        "We value every patient",
        "We are sorry the wait ran longer than expected",
        "Glad to hear it all went so well",
        "Aapko sab saaf tarah se samjhaya gaya, yeh jaan kar khushi hui",
        "Thank you for sharing your experience with us",
    ],
)
def test_healthcare_replies_never_confirm_a_patient(text):
    assert "patient_privacy" in codes(text, DENTAL)
    assert "patient_privacy" not in codes(text, COFFEE)


def test_a_neutral_healthcare_reply_passes():
    text = "Thank you for sharing such kind words. Our team will be very happy to read them."
    assert codes(text, DENTAL) == set()


def test_a_healthcare_reply_may_speak_about_the_subject_in_general():
    text = "Thank you for your feedback. We know that waiting is frustrating, and we understand that cost matters."
    assert codes(text, DENTAL) == set()


@pytest.mark.parametrize(
    "text",
    [
        "We've shared your note with the team",
        "We will pass this on",
        "We have already fixed it",
        "It is being looked into",
    ],
)
def test_a_reply_never_claims_something_was_done(text):
    assert "claimed_action" in codes(text)


def test_only_a_standard_reply_may_use_an_emoji():
    assert codes("Thank you! ☕") == set()
    assert "emoji" in codes("Please contact our team. ☕", decision="escalate_now")


def test_medical_promises_are_blocked_for_healthcare_only():
    assert "medical_promise" in codes("Everything here is pain-free", DENTAL)
    assert "medical_promise" not in codes("Everything here is pain-free", COFFEE)


def test_warranty_is_mentioned_only_when_the_review_is_about_it():
    text = "Every bag carries a 2-year warranty, so please talk to our team."
    assert codes(text, LUGGAGE, "warranty") == set()
    assert "off_topic" in codes(text, LUGGAGE, "staff")


def test_unchecked_figures_are_blocked():
    assert "number" in codes("We reply within 24 hours")
    assert "number" in codes("It has a 5-year warranty", LUGGAGE, "warranty")


def test_length_and_empty_text():
    assert "too_long" in codes("word " * 100)
    assert [p.code for p in common_problems(" ", COFFEE, 350)] == ["empty"]


def test_repeats_are_found_even_when_only_the_name_changes():
    texts = {
        "a": "Hi Asha, thank you for the lovely words about our bread.",
        "b": "Hi Ravi, thank you for the lovely words about our bread.",
        "c": "So glad the sourdough hit the spot. Come and try the rye soon.",
    }
    assert find_repeats(texts, ignore=["Asha", "Ravi"]) == {"b": "a"}


# --- Meaning check --------------------------------------------------------------------------------


def verdict(number, ok=True, kind=None, change=None):
    return {"id": number, "ok": ok, "kind": kind, "what_to_change": change}


def test_meaning_check_reports_problems_and_missing_answers():
    items = {key: {"text": f"Text {key}", "review": "Nice"} for key in "abc"}
    answer = {"verdicts": [verdict(1), verdict(2, False, "promise", "Remove the promise")]}
    gateway, _, _ = fake_gateway(script(answer))
    result = check_meaning(items, COFFEE, gateway, CallContext())
    assert result["a"] == []
    assert [p.code for p in result["b"]] == ["promise"]
    assert [p.code for p in result["c"]] == ["not_checked"]


def test_meaning_check_failure_is_not_a_pass():
    gateway, _, _ = fake_gateway(script(LlmFailure("timeout", "No answer")))
    with pytest.raises(LlmFailure):
        check_meaning({"a": {"text": "Hi", "review": "Nice"}}, COFFEE, gateway, CallContext())
