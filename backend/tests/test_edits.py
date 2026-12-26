"""An edited text gets every check that a generated one gets, and an unchecked text never looks checked."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, update

from localops.db.models import (
    AuditEvent,
    ClientRow,
    LlmCall,
    LocationRow,
    OfferRow,
    User,
    WorkItem,
    WorkItemVersion,
)
from localops.domain.enums import WorkItemStatus as S
from localops.ingest.snapshot import Snapshot, save_snapshot
from localops.settings import load_config
from tests.people import act, item_id, rewriting_history, sign_in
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
    assert answer.json()["blocked"] and answer.json()["item"]["check"] == "failed"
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


def change_client(db, **values) -> None:
    with db() as session:
        for name, value in values.items():
            setattr(session.get_one(ClientRow, "T1"), name, value)


def test_an_answer_given_under_other_rules_is_not_reused(world, claude):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    act(client, item, "edit", version=2, payload={"text": "Thank you, that is lovely to read."})
    change_client(world, never_say=["marvellous"])
    claude.calls.clear()
    assert codes(act(client, item, "edit", version=3, payload=FINE)) == []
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


def test_a_check_that_fails_again_still_blocks(world, claude):
    claude.failures["check"] = ["timeout", "timeout"]
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    again = act(client, item, "recheck", version=2).json()
    assert (again["item"]["check"], again["blocked"]) == ("not_checked", True)
    assert again["events"][0]["action"] == "recheck" and again["versions"][0]["created_by"] == "Csm"


# --- An edit is saved before it is checked --------------------------------------------------------


def stuck_in_pending(client, claude, item, monkeypatch):
    """Saves an edit, and stops the server's work before the answer of the check arrives."""

    def power_cut(*_):
        raise RuntimeError("the lights went out")

    with monkeypatch.context() as patch:
        patch.setattr("localops.approvals.checks.check_meaning", power_cut)
        with pytest.raises(RuntimeError):
            act(client, item, "edit", payload=FINE)


def test_an_interrupted_check_loses_no_words_and_approves_nothing(world, claude, monkeypatch):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    stuck_in_pending(client, claude, item, monkeypatch)
    now = client.get(f"/api/v1/work-items/{item}").json()
    assert (now["payload"], now["item"]["check"], now["blocked"]) == (FINE, "pending", True)
    refused = act(client, item, "approve", version=2, reason="Looks fine")
    assert (refused.status_code, refused.json()["code"]) == (422, "pending")
    chosen = {"items": [{"id": item, "version_no": 2}]}
    assert client.post("/api/v1/work-items/bulk-approve", json=chosen).json()[0]["approved"] is False
    # Nobody can wave it through, not even an admin.
    assert act(sign_in("admin"), item, "accept_unchecked", version=2, reason="Fine").status_code == 409


def test_checking_again_finishes_an_interrupted_check(world, claude, monkeypatch):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    stuck_in_pending(client, claude, item, monkeypatch)
    again = act(client, item, "recheck", version=2).json()
    assert (again["item"]["check"], again["item"]["current_version"]) == ("passed", 2)
    assert act(client, item, "approve", version=2).json()["item"]["status"] == S.APPROVED


def test_nobody_can_approve_while_the_check_is_running(world, claude):
    client, colleague = sign_in("csm"), sign_in("admin")
    item, answer, seen = item_id(world, "r-praise-1"), claude._answer, []

    def meanwhile(request):
        seen.append(colleague.get(f"/api/v1/work-items/{item}").json()["item"]["check"])
        seen.extend(act(colleague, item, "approve", version=number).json()["code"] for number in (1, 2))
        return answer(request)

    claude._answer = meanwhile
    assert act(client, item, "edit", payload=FINE).json()["item"]["check"] == "passed"
    assert seen == ["pending", "conflict", "pending"]


def test_a_result_belongs_to_the_text_it_was_made_for(world, claude):
    """Someone saves a harmful text while a harmless one is being checked. The pass must not reach it."""
    claude.objections = {"never feel a thing": "medical"}
    client, colleague = sign_in("csm"), sign_in("admin")
    item, answer = item_id(world, "r-praise-1"), claude._answer

    def meanwhile(request):
        if claude.tasks().count("check") == 1:
            act(colleague, item, "edit", version=2, payload={"text": "Lovely. You will never feel a thing."})
        return answer(request)

    claude.calls.clear()
    claude._answer = meanwhile
    now = act(client, item, "edit", payload=FINE).json()
    assert (now["item"]["current_version"], now["item"]["check"]) == (3, "failed")
    assert [(v["version_no"], v["check"]) for v in now["versions"]] == [(3, "failed"), (2, "passed"), (1, "passed")]
    assert act(client, item, "approve", version=3).json()["code"] == "has_problems"


def test_a_run_never_replaces_an_edit_that_is_being_checked(world, claude):
    client, item, answer = sign_in("csm"), item_id(world, "r-praise-1"), claude._answer

    def meanwhile(request):
        claude._answer = answer
        writer = SensibleModel()
        writer.opening = "Written again. "
        go(world, writer, parts=["reviews"])
        return answer(request)

    claude._answer = meanwhile
    now = act(client, item, "edit", payload=FINE).json()
    assert (now["payload"], now["item"]["current_version"], now["item"]["check"]) == (FINE, 2, "passed")


# --- What a version remembers about its check -----------------------------------------------------


def test_a_version_says_what_checked_it(world):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload=FINE)
    with world() as session:
        ours, theirs = session.scalars(select(WorkItemVersion).filter_by(work_item_id=item).order_by("version_no"))
    for version in (ours, theirs):
        assert version.checked_with["model"] == "claude-haiku-5-5"
        assert version.checked_with["prompt"].startswith("check_meaning.v1+")
    # A draft from a run and an edit of it are judged by the same rules, and the version can prove it.
    assert [ours.checked_with[part] for part in ("rules", "facts")] == [
        theirs.checked_with[part] for part in ("rules", "facts")
    ]


@pytest.mark.parametrize("change", ["never_say", "healthcare", "prompt"])
def test_new_rules_make_an_earlier_check_outdated(world, claude, monkeypatch, change):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    if change == "never_say":
        change_client(world, never_say=["marvellous"])
    elif change == "healthcare":
        monkeypatch.setitem(load_config("brands"), "T1", {"healthcare": True, "business_type": "clinic"})
    else:
        monkeypatch.setattr("localops.validation.meaning.PROMPT", "draft_reply.v1")
    now = client.get(f"/api/v1/work-items/{item}").json()
    assert now["item"]["outdated"] and now["blocked"] and not now["item"]["bulk_ok"]
    (listed,) = [row for row in client.get("/api/v1/work-items").json()["items"] if row["id"] == item]
    assert listed["outdated"] and not listed["bulk_ok"]
    assert client.get("/api/v1/overview").json()["clients"][0]["not_checked"] > 0
    assert act(client, item, "approve").json()["code"] == "outdated"
    chosen = {"items": [{"id": item, "version_no": 1}]}
    assert client.post("/api/v1/work-items/bulk-approve", json=chosen).json()[0]["approved"] is False
    again = act(client, item, "recheck").json()
    assert (again["item"]["check"], again["item"]["outdated"], again["blocked"]) == ("passed", False, False)
    assert act(client, item, "approve", version=2).json()["item"]["status"] == S.APPROVED


def test_new_rules_after_the_approval_stop_publishing(world):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    act(client, item, "approve")
    change_client(world, never_say=["marvellous"])
    refused = act_publish(client, item)
    assert (refused.status_code, refused.json()["code"]) == (422, "outdated")
    assert "Reopen" in refused.json()["message"]


def test_a_draft_from_before_checks_were_recorded_can_still_be_approved(world):
    """Its rules at the time are unknown. The rules in code are applied again at approval, as for every text."""
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    with rewriting_history(world) as session:
        session.execute(update(WorkItemVersion).where(WorkItemVersion.work_item_id == item).values(checked_with=None))
    assert act(client, item, "approve").json()["item"]["status"] == S.APPROVED


def test_a_version_starts_unchecked_unless_someone_says_otherwise(world):
    with world() as session:
        row = session.scalars(select(WorkItem).filter_by(subject_key="r-praise-1")).one()
        session.add(WorkItemVersion(work_item_id=row.id, version_no=2, payload=FINE))
        row.current_version = 2
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    assert act(client, item, "approve", version=2).json()["code"] == "pending"


# --- Accepting a text that could not be checked ---------------------------------------------------


def not_checked(client, claude, item):
    claude.failures["check"] = ["timeout"]
    act(client, item, "edit", payload=FINE)


def test_an_admin_can_accept_an_unchecked_text_with_a_reason(world, claude):
    admin, item = sign_in("admin"), item_id(world, "r-praise-1")
    not_checked(sign_in("csm"), claude, item)
    assert act(admin, item, "accept_unchecked", version=2).json()["code"] == "reason_required"
    accepted = act(admin, item, "accept_unchecked", version=2, reason="Read twice, it is plain thanks").json()
    assert not accepted["blocked"] and accepted["item"]["check"] == "not_checked"
    assert [p["code"] for p in accepted["problems"]] == ["not_checked"]  # the record keeps what happened
    assert act(sign_in("csm"), item, "approve", version=2).json()["item"]["status"] == S.APPROVED


def test_nobody_else_can_accept_it(world, claude):
    csm, item = sign_in("csm"), item_id(world, "r-praise-1")
    not_checked(csm, claude, item)
    assert "accept_unchecked" not in csm.get(f"/api/v1/work-items/{item}").json()["allowed_actions"]
    for role in ("csm", "viewer"):
        assert act(sign_in(role), item, "accept_unchecked", version=2, reason="Fine").status_code == 403
    assert act(csm, item, "approve", version=2).json()["code"] == "not_checked"


def test_accepting_is_in_the_audit_log(world, claude):
    admin, item = sign_in("admin"), item_id(world, "r-praise-1")
    not_checked(sign_in("csm"), claude, item)
    act(admin, item, "accept_unchecked", version=2, reason="Read twice")
    with world() as session:
        (row,) = session.scalars(select(AuditEvent).filter_by(action="check_overridden"))
        who = session.get_one(User, row.user_id)
    assert (who.role, row.client_id) == ("admin", "T1") and row.created_at
    assert row.detail == {"work_item": item, "version": 2, "reason": "Read twice"}


def test_accepting_covers_one_version_only(world, claude):
    client, item = sign_in("admin"), item_id(world, "r-praise-1")
    claude.failures["check"] = ["timeout", "timeout"]
    act(client, item, "edit", payload=FINE)
    act(client, item, "accept_unchecked", version=2, reason="Fine")
    act(client, item, "edit", version=2, payload={"text": "Thank you, that is lovely to read."})
    assert act(client, item, "approve", version=3).json()["code"] == "not_checked"


def test_accepting_does_not_outlive_the_rules_it_was_read_under(world, claude):
    client, item = sign_in("admin"), item_id(world, "r-praise-1")
    not_checked(client, claude, item)
    act(client, item, "accept_unchecked", version=2, reason="Fine")
    change_client(world, never_say=["marvellous"])
    assert act(client, item, "approve", version=2).json()["code"] == "outdated"


def test_a_text_with_other_problems_cannot_be_accepted(world):
    client, item = sign_in("admin"), item_id(world, "r-praise-1")
    act(client, item, "edit", payload={"text": "We guarantee it."})
    assert act(client, item, "accept_unchecked", version=2, reason="Fine").status_code == 409


def test_unchecked_text_is_never_approved_in_bulk(world, claude):
    client, item = sign_in("admin"), item_id(world, "r-praise-1")
    not_checked(client, claude, item)
    chosen = {"items": [{"id": item, "version_no": 2}]}
    act(client, item, "accept_unchecked", version=2, reason="Fine")
    (result,) = client.post("/api/v1/work-items/bulk-approve", json=chosen).json()
    assert (result["approved"], result["message"]) == (False, "It did not pass every check")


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


def test_a_post_is_outdated_when_the_facts_around_it_change(post):
    """The rules in code find nothing wrong here, but the AI compared the text with another area."""
    client, item, change = post
    assert not client.get(f"/api/v1/work-items/{item['id']}").json()["item"]["outdated"]
    change(LocationRow, "T1-01", name="Crumb & Co – Hillside")
    now = client.get(f"/api/v1/work-items/{item['id']}").json()
    assert now["item"]["outdated"] and now["blocked"]
    assert act(client, item["id"], "approve").json()["code"] in ("outdated", "has_problems")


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
