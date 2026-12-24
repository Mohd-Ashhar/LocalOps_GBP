import json

import pytest

from localops.domain.enums import Decision, Intent, RiskLevel, Theme
from localops.llm.gateway import CallContext, LlmFailure
from localops.reviews.classify import Analysis
from localops.reviews.reply import draft_replies, group_reviews, reason_for_csv
from tests.factories import client, review
from tests.fakes import fake_gateway

COFFEE = client(client_id="G1")
GOOD = [
    "Hi {first_name}, so happy the bread was a hit!",
    "Thanks a lot, {first_name}. Our bakers will love hearing this.",
    "{first_name}, you made our morning. Come by for the rye soon.",
]


def analysis(decision=Decision.AUTO_APPROVE, theme=Theme.PRODUCT_QUALITY) -> Analysis:
    return Analysis(decision, RiskLevel.LOW, theme, [Intent.PRAISE], "Praise. Likes the bread", "first_reading")


def model(*drafts, meaning=None):
    """Answers each drafting request with the next list, and approves the meaning unless told otherwise."""
    remaining = list(drafts)

    def answer(request):
        if "<items>" in request["user"]:
            if isinstance(meaning, LlmFailure):
                return meaning
            count = request["user"].count('"text"')
            return {
                "verdicts": [{"id": n, "ok": True, "kind": None, "what_to_change": None} for n in range(1, count + 1)]
            }
        nxt = remaining.pop(0)
        return nxt if isinstance(nxt, LlmFailure) else {"replies": nxt}

    return fake_gateway(answer)


def three_reviews():
    names = ["Asha One", "Ravi Two", "Meera Three"]
    return [review(review_id=f"rv-{n}", author=name) for n, name in enumerate(names)]


def group_for(reviews, decision=Decision.AUTO_APPROVE):
    return group_reviews(COFFEE, [(r, analysis(decision)) for r in reviews])[0]


def test_identical_reviews_share_a_request_but_not_a_reply():
    gateway, transport, _ = model(GOOD)
    drafts = draft_replies(group_for(three_reviews()), gateway, CallContext())
    assert len({d.text for d in drafts}) == 3
    assert not any(d.problems for d in drafts)
    assert drafts[0].text.startswith("Hi Asha,")
    assert len(transport.calls) == 2  # one to write, one to check the meaning


def test_the_reviewer_name_never_reaches_the_model():
    gateway, transport, _ = model(GOOD)
    draft_replies(group_for(three_reviews()), gateway, CallContext())
    drafting = transport.calls[0]
    assert "Asha" not in json.dumps(drafting)
    assert "rv-0" not in json.dumps(drafting)


def test_a_bad_draft_is_rewritten_with_the_reason():
    gateway, transport, _ = model(["Hi {first_name}, we'll refund you."], [GOOD[0]])
    drafts = draft_replies(group_for([review()]), gateway, CallContext())
    assert drafts[0].problems == []
    second_request = transport.calls[1]["user"]
    assert "nobody has approved" in second_request
    assert "Hi {first_name}, we'll refund you." in second_request  # without the reviewer's real name
    assert "Asha" not in second_request


def test_a_second_rewrite_is_the_last():
    gateway, transport, _ = model(["We'll refund you."], ["We will refund you."], [GOOD[1]])
    drafts = draft_replies(group_for([review()]), gateway, CallContext())
    assert drafts[0].problems == []
    assert len(transport.calls) == 4  # three to write, one to check the meaning


def test_problems_that_survive_stay_attached_for_the_human():
    gateway, _, _ = model(["We'll refund you."], ["We will refund you."], ["We can refund you."])
    drafts = draft_replies(group_for([review()]), gateway, CallContext())
    assert [p.code for p in drafts[0].problems] == ["compensation"]


def test_a_failed_rewrite_keeps_the_first_draft_and_its_problems():
    gateway, _, _ = model(["We'll refund you."], LlmFailure("timeout", "No answer"))
    drafts = draft_replies(group_for([review()]), gateway, CallContext())
    assert drafts[0].text == "We'll refund you."
    assert drafts[0].problems


def test_a_reply_that_copies_an_earlier_one_is_flagged():
    gateway, _, _ = model([GOOD[0]], [GOOD[0]], [GOOD[0]])
    earlier = {"rv-old": "Hi Asha, so happy the bread was a hit!"}
    drafts = draft_replies(group_for([review()]), gateway, CallContext(), earlier)
    assert "repeated" in [p.code for p in drafts[0].problems]


def test_an_unchecked_meaning_is_reported_not_assumed_fine():
    gateway, _, _ = model([GOOD[0]], meaning=LlmFailure("timeout", "No answer"))
    drafts = draft_replies(group_for([review()]), gateway, CallContext())
    assert [p.code for p in drafts[0].problems] == ["not_checked"]


def test_too_few_drafts_is_a_failure():
    gateway, _, _ = model([GOOD[0]])
    with pytest.raises(LlmFailure, match="received 1"):
        draft_replies(group_for(three_reviews()), gateway, CallContext())


@pytest.mark.parametrize(
    ("decision", "mode"),
    [(Decision.ESCALATE_NOW, "holding"), (Decision.FLAG_FAKE, "neutral"), (Decision.NEEDS_HUMAN, "careful")],
)
def test_risky_reviews_get_a_cautious_kind_of_reply(decision, mode):
    gateway, transport, _ = model([GOOD[1]])
    draft_replies(group_for([review()], decision), gateway, CallContext())
    assert f'"mode": "{mode}"' in transport.calls[0]["user"]


def test_large_groups_are_split():
    reviews = [review(review_id=f"rv-{n}") for n in range(19)]
    assert [len(g.reviews) for g in group_reviews(COFFEE, [(r, analysis()) for r in reviews])] == [8, 8, 3]


def test_the_reason_tells_the_reader_what_to_do():
    assert "HOLD" in reason_for_csv(Decision.ESCALATE_NOW, "Injury.", "Draft", [])
    assert "report it to Google" in reason_for_csv(Decision.FLAG_FAKE, "Advert.", "Draft", [])
    assert "No draft could be written" in reason_for_csv(Decision.AUTO_APPROVE, "Praise.", "", [])
    flagged = reason_for_csv(Decision.AUTO_APPROVE, "Praise.", "Draft", [{"code": "x", "message": "Too long"}])
    assert "Too long" in flagged and "one-click" not in flagged
