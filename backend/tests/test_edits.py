"""An edited text gets every check that a generated one gets, and an unchecked text never looks checked."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from localops.db.models import ClientRow, LlmCall, LocationRow, OfferRow, WorkItem, WorkItemVersion
from localops.domain.enums import WorkItemStatus as S
from localops.ingest.snapshot import Snapshot, save_snapshot
from localops.settings import load_config
from tests.people import act, item_id, sign_in
from tests.test_runs import go
from tests.world import EDITED_SALE, SensibleModel, source_rows

pytestmark = pytest.mark.db
FINE = {"text": "Thank you, this made our whole week."}


def act_publish(client, item, version=1):
    return client.post(f"/api/v1/work-items/{item}/publish", json={"version_no": version})


def codes(answer) -> list[str]:
    return [problem["code"] for problem in answer.json()["problems"]]


@pytest.fixture
def healthcare(monkeypatch):
    """Makes the bakery a clinic, so the stricter rules apply."""
    monkeypatch.setitem(load_config("brands"), "T1", {"healthcare": True, "business_type": "clinic"})


def test_an_edit_is_read_for_meaning(world, claude):
    claude.objections = {"never feel a thing": "medical"}
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    claude.calls.clear()
    answer = act(client, item, "edit", payload={"text": "Thank you. You will never feel a thing here."})
    assert codes(answer) == ["medical"]
    assert answer.json()["blocked"] and answer.json()["item"]["check"] == "problems"
    assert act(client, item, "approve", version=2).json()["code"] == "has_problems"
    assert claude.tasks() == ["check"]


def test_an_edited_post_is_checked_against_its_offer(world, claude):
    client = sign_in("csm")
    item = client.get("/api/v1/work-items?type=post").json()["items"][0]
    claude.calls.clear()
    payload = {"text": EDITED_SALE, "cta": "Shop", "post_date": item["due"]}
    assert codes(act(client, item["id"], "edit", payload=payload)) == []
    assert "Up to 30% off selected rye loaves." in claude.calls[0]["user"]


def test_the_check_is_on_the_ledger_for_the_right_client(world):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    with world() as session:
        call = session.scalars(select(LlmCall).order_by(LlmCall.created_at.desc()).limit(1)).one()
    assert (call.task, call.client_id, call.subject_id, call.run_id) == ("check_meaning", "T1", "r-praise-1", None)


def test_no_money_is_spent_on_a_text_that_already_failed(world, claude):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    claude.calls.clear()
    assert codes(act(client, item, "edit", payload={"text": "We guarantee it."})) == ["never_say", "not_checked"]
    assert claude.calls == []


def test_the_same_text_is_not_paid_for_twice(world, claude):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    act(client, item, "edit", version=2, payload={"text": "Thank you, that is lovely to read."})
    claude.calls.clear()
    assert codes(act(client, item, "edit", version=3, payload=FINE)) == []
    assert claude.calls == []


def test_an_answer_from_before_the_last_run_is_not_reused(world, claude):
    """The facts behind the text may have changed since then."""
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    old = client.get(f"/api/v1/work-items/{item}").json()["payload"]
    writer = SensibleModel()
    writer.opening = "Written again. "
    go(world, writer, parts=["reviews"])
    claude.calls.clear()
    assert act(client, item, "edit", version=2, payload=old).status_code == 200
    assert claude.tasks() == ["check"]


@pytest.mark.parametrize("failure", ["timeout", "refused", "http_500", "budget_reached"])
def test_a_failed_check_is_never_a_pass(world, claude, failure):
    claude.failures["check"] = [failure]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    saved = act(client, item, "edit", payload=FINE)
    assert codes(saved) == ["not_checked"]
    assert saved.json()["blocked"] and saved.json()["item"]["check"] == "not_checked"
    refused = act(client, item, "approve", version=2)
    assert (refused.status_code, refused.json()["code"]) == (422, "not_checked")
    # A reason alone does not turn it into an ordinary approval.
    assert act(client, item, "approve", version=2, reason="Looks fine").json()["code"] == "not_checked"


def test_without_a_key_an_edit_is_not_checked(world):
    from localops.api.ai import transport
    from localops.api.app import app

    app.dependency_overrides[transport] = lambda: None
    saved = act(sign_in("csm"), item_id(world, "r-praise-1"), "edit", payload=FINE)
    assert codes(saved) == ["not_checked"]
    assert "no Claude API key" in saved.json()["problems"][0]["message"]


def test_checking_again_clears_the_warning(world, claude):
    claude.failures["check"] = ["timeout"]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    again = act(client, item, "recheck", version=2).json()
    assert (again["problems"], again["item"]["current_version"], again["blocked"]) == ([], 3, False)
    assert again["versions"][0]["created_by"] == "Csm"  # still the words of the person who wrote them
    assert act(client, item, "approve", version=3).json()["item"]["status"] == S.APPROVED


def test_a_check_that_fails_again_changes_nothing(world, claude):
    claude.failures["check"] = ["timeout", "timeout"]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    again = act(client, item, "recheck", version=2).json()
    assert (again["item"]["current_version"], again["blocked"]) == (2, True)
    assert again["events"][0]["action"] == "recheck"


def test_a_person_can_accept_an_unchecked_text_with_a_reason(world, claude):
    claude.failures["check"] = ["timeout"]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    assert act(client, item, "accept_unchecked", version=2).json()["code"] == "reason_required"
    accepted = act(client, item, "accept_unchecked", version=2, reason="Read twice, it is plain thanks").json()
    assert not accepted["blocked"]
    assert [p["code"] for p in accepted["problems"]] == ["not_checked"]  # the record keeps what happened
    assert accepted["events"][0]["reason"] == "Read twice, it is plain thanks"
    assert act(client, item, "approve", version=2).json()["item"]["status"] == S.APPROVED


def test_accepting_covers_one_version_only(world, claude):
    claude.failures["check"] = ["timeout", "timeout"]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    act(client, item, "accept_unchecked", version=2, reason="Fine")
    act(client, item, "edit", version=2, payload={"text": "Thank you, that is lovely to read."})
    assert act(client, item, "approve", version=3).json()["code"] == "not_checked"


def test_only_an_admin_accepts_unchecked_healthcare_text(world, claude, healthcare):
    claude.failures["check"] = ["timeout"]
    csm, admin, item = sign_in("csm"), sign_in("admin"), item_id(world, "r-praise-1")
    saved = act(csm, item, "edit", payload={"text": "Thank you for your kind words."}).json()
    assert saved["accept_role"] == "admin" and "accept_unchecked" not in saved["allowed_actions"]
    assert act(csm, item, "accept_unchecked", version=2, reason="Fine").status_code == 403
    assert act(csm, item, "approve", version=2).json()["code"] == "not_checked"
    assert act(admin, item, "accept_unchecked", version=2, reason="Read it").status_code == 200
    assert act(csm, item, "approve", version=2).json()["item"]["status"] == S.APPROVED


def test_only_an_admin_accepts_unchecked_text_on_an_escalated_item(world, claude):
    claude.failures["check"] = ["timeout"]
    csm, item = sign_in("csm"), item_id(world, "r-nail")
    act(csm, item, "edit", payload={"text": "Please write to us so we can look into this with you."})
    assert act(csm, item, "accept_unchecked", version=2, reason="Fine").status_code == 403


def test_a_text_with_other_problems_cannot_be_accepted(world):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload={"text": "We guarantee it."})
    assert act(client, item, "accept_unchecked", version=2, reason="Fine").status_code == 409


def test_unchecked_text_is_never_approved_in_bulk(world, claude):
    claude.failures["check"] = ["timeout"]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    act(client, item, "accept_unchecked", version=2, reason="Fine")
    body = {"items": [{"id": item, "version_no": 2}]}
    assert client.post("/api/v1/work-items/bulk-approve", json=body).json()[0]["approved"] is False


def test_facts_that_changed_since_the_check_stop_approval(world):
    with world() as session:
        session.scalars(select(OfferRow).filter_by(client_id="T1")).one().details = "Up to 20% off rye loaves."
        session.get_one(ClientRow, "T1").never_say = ["thank you"]
    client = sign_in("csm")
    refused = act(client, item_id(world, "r-praise-1"), "approve")
    assert refused.json()["code"] == "has_problems"
    assert "never says" in refused.json()["message"]


# --- A post and the offer behind it ---------------------------------------------------------------


@pytest.fixture
def post(world):
    """The first post in the queue, and a way to change what the client's records say about it."""
    client = sign_in("csm")
    item = client.get("/api/v1/work-items?type=post").json()["items"][0]

    def change(table, key, **values):
        with world() as session:
            row = session.get_one(table, key)
            for name, value in values.items():
                setattr(row, name, value)

    return client, item, change


def test_an_unchanged_offer_lets_a_post_through(post):
    client, item, _ = post
    assert act(client, item["id"], "approve").json()["item"]["status"] == S.APPROVED
    assert act_publish(client, item["id"]).status_code == 200


@pytest.mark.parametrize(
    ("table", "key", "values", "words"),
    [
        (OfferRow, "of-1", {"details": "Up to 20% off selected rye loaves."}, "changed this offer"),
        (OfferRow, "of-1", {"end_date": date(2027, 1, 9)}, "end date"),
        (OfferRow, "of-1", {"location_ids": ["T1-02"]}, "no longer includes"),
        (OfferRow, "of-1", {"withdrawn_at": datetime(2026, 12, 25, tzinfo=UTC)}, "withdrawn"),
        (LocationRow, "T1-01", {"status": "closed"}, "closed"),
    ],
)
def test_a_post_whose_facts_changed_goes_no_further(post, table, key, values, words):
    client, item, change = post
    act(client, item["id"], "approve")
    change(table, key, **values)
    late = act_publish(client, item["id"])
    assert (late.status_code, late.json()["code"]) == (422, "has_problems")
    assert words in late.json()["message"]
    act(client, item["id"], "reopen", reason="The offer changed")
    assert act(client, item["id"], "approve").json()["code"] == "has_problems"
    payload = {"text": EDITED_SALE, "cta": "Shop", "post_date": item["due"]}
    assert act(client, item["id"], "edit", payload=payload).json()["blocked"]


def test_an_edited_button_has_to_suit_the_offer(post):
    client, item, _ = post
    detail = client.get(f"/api/v1/work-items/{item['id']}").json()
    assert detail["buttons"] == ["Shop", "Learn more", "Call now"]
    payload = {"text": EDITED_SALE, "cta": "Book", "post_date": item["due"]}
    assert codes(act(client, item["id"], "edit", payload=payload)) == ["button", "not_checked"]


def test_an_offer_missing_from_the_source_is_withdrawn_and_can_return(world, post):
    client, item, _ = post
    rows = source_rows()
    without = rows | {"offers": [row for row in rows["offers"] if row["offer_id"] != "of-1"]}
    with world() as session:
        save_snapshot(session, without)
    assert "withdrawn" in act(client, item["id"], "approve").json()["message"]
    with world() as session:
        assert [o.offer_id for o in Snapshot(session).offers] == ["of-2"]
        save_snapshot(session, rows)
    assert act(client, item["id"], "approve").json()["item"]["status"] == S.APPROVED


def test_someone_else_saving_during_the_check_wins(world, claude):
    """The check runs before the item is locked, so the version is compared again afterwards."""
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    answer = claude._answer

    def meanwhile(request):
        with world() as session:
            row = session.scalars(select(WorkItem).filter_by(subject_key="r-praise-1")).one()
            row.current_version = 2
            session.add(WorkItemVersion(work_item_id=row.id, version_no=2, payload={"text": "Theirs"}, problems=[]))
        return answer(request)

    claude._answer = meanwhile
    refused = act(client, item, "edit", payload=FINE)
    assert (refused.status_code, refused.json()["details"]) == (409, {"current_version": 2})


def test_checking_while_typing_says_what_it_leaves_out(world, claude):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    claude.calls.clear()
    answer = client.post(f"/api/v1/work-items/{item}/check", json={"payload": FINE}).json()
    assert answer["problems"] == [] and "when you save" in answer["note"]
    assert claude.calls == []


def test_listing_fixes_need_no_reading_for_meaning(world, claude):
    client, item = sign_in("csm"), item_id(world, "ggl-7f3a:phone_mismatch:phone")
    claude.calls.clear()
    payload = {"correct_value": "+91 80 5550 0001", "suggested_fix": "Change the phone number"}
    assert codes(act(client, item, "edit", payload=payload)) == []
    assert claude.calls == []
