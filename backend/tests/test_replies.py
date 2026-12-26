import json

import pytest

from localops.domain.enums import Decision, Intent, RiskLevel, Theme
from localops.llm.gateway import CallContext, LlmFailure
from localops.reviews.classify import Analysis
from localops.reviews.reply import draft_replies, group_reviews, places_of, reason_for_csv
from tests.factories import client, location, review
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


def group_for(reviews, decision=Decision.AUTO_APPROVE, places=None):
    places = {r.review_id: location() for r in reviews} | (places or {})
    return group_reviews(COFFEE, [(r, analysis(decision)) for r in reviews], places)[0]


def test_each_reply_gets_the_number_of_its_own_location_from_code():
    phones = {"rv-0": "+91 80 5550 0001", "rv-1": "+91 80 5550 0002", "rv-2": "+91 80 5550 0003"}
    places = {key: location(phone=phone) for key, phone in phones.items()}
    texts = [
        "We are sorry about the wait. Please call us on {phone}.",
        "Waiting that long is frustrating. You can reach us on {phone}.",
        "That sounds like a slow morning. Do tell us more on {phone}.",
    ]
    gateway, transport, _ = model(texts)
    drafts = draft_replies(group_for(three_reviews(), Decision.NEEDS_HUMAN, places), gateway, CallContext())
    assert not any(draft.problems for draft in drafts)
    for draft in drafts:
        assert phones[draft.review_id] in draft.text
    assert '"has_phone": true' in transport.calls[0]["user"]
    assert "5550" not in transport.calls[0]["user"]  # the model never sees a number


def test_a_closed_location_has_no_number_so_nobody_is_invited_to_call():
    open_place, closed = location(), location(location_id="T1-02", status="closed")
    reviews = [review(review_id="rv-0"), review(review_id="rv-1", listing_id="ggl-closed")]
    where = {"ggl-7f3a": "T1-01", "ggl-closed": "T1-02"}
    places = places_of(reviews, where, {place.location_id: place for place in (open_place, closed)})
    # The same words at an open and a closed location are written apart.
    groups = group_reviews(COFFEE, [(r, analysis()) for r in reviews], places)
    assert [list(group.places) for group in groups] == [["rv-0"], ["rv-1"]]

    left_open = "Please call us on {phone}."
    gateway, transport, _ = model([left_open], [left_open], ["We are sorry to hear about the wait."])
    (draft,) = draft_replies(groups[1], gateway, CallContext())
    assert '"has_phone": false' in transport.calls[0]["user"]
    assert '"location_closed": true' in transport.calls[0]["user"]
    assert draft.text == "We are sorry to hear about the wait."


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
    gateway, transport, _ = model(["Thank you for writing. Please call us on {phone}."])
    draft_replies(group_for([review()], decision), gateway, CallContext())
    assert f'"mode": "{mode}"' in transport.calls[0]["user"]


def test_large_groups_are_split():
    reviews = [review(review_id=f"rv-{n}") for n in range(19)]
    places = {r.review_id: location() for r in reviews}
    assert [len(g.reviews) for g in group_reviews(COFFEE, [(r, analysis()) for r in reviews], places)] == [8, 8, 3]


def test_the_reason_tells_the_reader_what_to_do():
    assert "HOLD" in reason_for_csv(Decision.ESCALATE_NOW, "Injury.", "Draft", [])
    assert "report it to Google" in reason_for_csv(Decision.FLAG_FAKE, "Advert.", "Draft", [])
    assert "No draft could be written" in reason_for_csv(Decision.AUTO_APPROVE, "Praise.", "", [])
    flagged = reason_for_csv(Decision.AUTO_APPROVE, "Praise.", "Draft", [{"code": "x", "message": "Too long"}])
    assert "Too long" in flagged and "one-click" not in flagged
