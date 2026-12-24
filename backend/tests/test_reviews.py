import json
import re

import pytest

from localops.domain.enums import Decision, Intent, Theme
from localops.llm.gateway import CallContext, LlmFailure
from localops.reviews.classify import Evidence, Reading, analyse, main_theme, policy
from localops.reviews.signals import find_signals
from tests.fakes import fake_gateway, script


def reading(quote="lovely bread", intents=(Intent.PRAISE,), **changes) -> Reading:
    values = {
        "evidence": [Evidence(quote=quote, intent=intents[0])] if intents else [],
        "intents": list(intents),
        "primary_theme": Theme.PRODUCT_QUALITY,
        "tone": "positive",
        "language": "english",
        "certainty": "clear",
        "uncertainty_reason": None,
        "summary": "Reviewer likes the bread.",
    }
    return Reading(**values | changes)


def run(text, *answers, rating=5, cache=None):
    gateway, transport, _ = fake_gateway(script(*answers))
    shop = {"name": "Crumb", "type": "bakery"}
    result = analyse(business=shop, rating=rating, text=text, gateway=gateway, context=CallContext(), cache=cache)
    return result, transport


# --- Rules ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("I will take this to the consumer court", Intent.LEGAL_THREAT),
        ("My advocate will write to you", Intent.LEGAL_THREAT),
        ("Got food-poisoning from the pie", Intent.HEALTH_INCIDENT),
        ("raat ko ulti hui", Intent.HEALTH_INCIDENT),
        ("There was a nail in my soup", Intent.SAFETY_INCIDENT),
        ("The lid burned my hand", Intent.SAFETY_INCIDENT),
        ("Treated the wrong side", Intent.MEDICAL_HARM),
        ("They did it without my consent", Intent.CONSENT_OR_PRIVACY),
        ("I want a full refund", Intent.REFUND_DEMAND),
        ("Mera paisa wapas do", Intent.REFUND_DEMAND),
    ],
)
def test_strong_signals(text, intent):
    assert (intent, "strong") in {(s.intent, s.strength) for s in find_signals(text)}


@pytest.mark.parametrize(
    "text",
    [
        "This cake is to die for",
        "My lawyer friend loves the rolls",
        "Blood orange tart was superb",
        "They refunded a friend without any fuss",
        "Burnt cheesecake is their speciality",
    ],
)
def test_harmless_wording_is_never_a_strong_signal(text):
    assert not [s for s in find_signals(text) if s.strength == "strong"]


# --- Policy ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("intents", "decision"),
    [
        ([Intent.PRAISE], Decision.AUTO_APPROVE),
        ([Intent.PRAISE, Intent.HEALTH_INCIDENT], Decision.ESCALATE_NOW),
        ([Intent.BILLING_DISPUTE], Decision.NEEDS_HUMAN),
        ([Intent.BILLING_DISPUTE, Intent.REFUND_DEMAND], Decision.ESCALATE_NOW),
        ([Intent.COMPETITOR_PLUG, Intent.STRONG_COMPLAINT], Decision.FLAG_FAKE),
        ([Intent.COMPETITOR_PLUG, Intent.LEGAL_THREAT], Decision.ESCALATE_NOW),
        ([], Decision.NEEDS_HUMAN),
    ],
)
def test_the_most_urgent_decision_wins(intents, decision):
    assert policy(intents) is decision


def test_every_intent_has_a_decision():
    for intent in Intent:
        policy([intent])


# --- Pipeline -------------------------------------------------------------------------------------


def test_a_clear_review_needs_one_cheap_call():
    result, transport = run("Lovely bread, thank you", reading())
    assert result.decision is Decision.AUTO_APPROVE
    assert [call["model"] for call in transport.calls] == ["claude-haiku-5-5"]


def test_a_review_without_text_never_reaches_the_model():
    result, transport = run("  ", rating=1)
    assert (result.decision, result.primary_theme) == (Decision.AUTO_APPROVE, Theme.NO_TEXT)
    assert transport.calls == []


def test_the_model_cannot_lower_a_strong_rule():
    text = "Lovely bread but there was a nail in my roll"
    result, _ = run(text, reading(), reading())
    assert result.decision is Decision.ESCALATE_NOW
    assert Intent.SAFETY_INCIDENT in result.intents
    assert "nail" in result.reason


def test_the_model_can_raise_the_risk_without_any_rule():
    text = "Lovely bread, though my son could not breathe properly afterwards"
    serious = reading("could not breathe", (Intent.HEALTH_INCIDENT,), tone="mixed")
    result, _ = run(text, serious)
    assert result.decision is Decision.ESCALATE_NOW


@pytest.mark.parametrize(
    ("text", "rating", "first"),
    [
        ("Hmm, lovely bread", 5, reading(certainty="unclear", uncertainty_reason="Could be ironic.")),
        ("Lovely bread", 1, reading()),
        ("Lovely bread, my lawyer agrees", 5, reading()),
        ("Lovely bread", 5, reading(quote="words that are not there")),
    ],
)
def test_doubts_trigger_a_second_opinion(text, rating, first):
    result, transport = run(text, first, reading(), rating=rating)
    assert [call["effort"] for call in transport.calls] == ["low", "medium"]  # the second reading thinks harder
    assert result.decided_by == "second_opinion"


def test_a_second_opinion_that_is_also_unsure_goes_to_a_human_with_the_reason():
    unsure = reading(certainty="unclear", uncertainty_reason="Could be ironic.")
    result, _ = run("Lovely bread", unsure, unsure)
    assert result.decision is Decision.NEEDS_HUMAN
    assert "Could be ironic" in result.reason


def test_one_serious_reading_out_of_two_is_enough_to_escalate():
    worried = reading(
        intents=(Intent.HEALTH_INCIDENT,), certainty="unclear", uncertainty_reason="Illness is only implied."
    )
    result, _ = run("Lovely bread", worried, reading())
    assert result.decision is Decision.ESCALATE_NOW


@pytest.mark.parametrize(
    ("text", "decision"),
    [("Fine I suppose", Decision.NEEDS_HUMAN), ("I want my money back", Decision.ESCALATE_NOW)],
)
def test_when_the_model_fails_a_human_decides(text, decision):
    result, _ = run(text, LlmFailure("timeout", "slow"))
    assert result.decision is decision
    assert result.decided_by == "failure"
    assert "did not answer in time" in result.reason


UNSURE = {"certainty": "unclear", "uncertainty_reason": "It is only implied."}


def test_a_failed_second_reading_keeps_what_the_first_one_saw():
    text = "My son could not breathe afterwards"
    worried = reading("could not breathe", (Intent.HEALTH_INCIDENT,), tone="negative", **UNSURE)
    result, _ = run(text, worried, LlmFailure("timeout", "slow"), rating=1)
    assert result.decision is Decision.ESCALATE_NOW
    assert result.intents == [Intent.HEALTH_INCIDENT]
    assert result.evidence[0]["quote"] == "could not breathe"
    assert result.failure == "timeout"
    assert "second reading" in result.reason


def test_a_failed_second_reading_is_never_a_standard_reply():
    result, _ = run("Lovely bread, I suppose", reading(**UNSURE), LlmFailure("timeout", "slow"))
    assert result.decision is Decision.NEEDS_HUMAN


def test_a_failed_second_reading_does_not_lower_a_strong_rule():
    text = "Lovely bread but there was a nail in my roll"
    result, _ = run(text, reading(), LlmFailure("timeout", "slow"))
    assert result.decision is Decision.ESCALATE_NOW
    assert result.intents == [Intent.PRAISE, Intent.SAFETY_INCIDENT]


def test_identical_reviews_reuse_the_models_answer_but_a_new_rating_does_not():
    cache = {}
    first, _ = run("Lovely bread", reading(), cache=cache)
    second, transport = run("Lovely bread", cache=cache)
    assert (first.reused, second.reused) == (False, True)
    assert transport.calls == []
    _, transport = run("Lovely bread", reading(), cache=cache, rating=4)
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    ("intents", "expected"),
    [
        ([Intent.MEDICAL_HARM, Intent.LEGAL_THREAT], Theme.LEGAL),
        ([Intent.LEGAL_THREAT, Intent.SAFETY_INCIDENT], Theme.SAFETY_LEGAL),
        ([Intent.PRAISE, Intent.SPAM_PROMOTION], Theme.SPAM),
        ([Intent.PRAISE, Intent.MILD_COMPLAINT], Theme.PRICE),
    ],
)
def test_serious_and_fake_reviews_get_their_theme_from_the_policy(intents, expected):
    assert main_theme(intents, suggested=Theme.PRICE) is expected


def test_only_the_review_and_the_business_reach_the_model():
    _, transport = run("Lovely bread", reading())
    (call,) = transport.calls
    assert "Lovely bread" in call["user"]
    blocks = dict(re.findall(r"<(\w+)>\n(.*?)\n</\1>", call["user"], re.DOTALL))
    assert {tag: set(json.loads(body)) for tag, body in blocks.items()} == {
        "business": {"name", "type"},
        "review": {"star_rating", "text"},
    }
