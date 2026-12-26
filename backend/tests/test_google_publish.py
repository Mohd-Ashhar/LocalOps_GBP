"""Publishing to the mock Google: only what a person approved, once, and never called done before Google shows it."""

from datetime import timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from localops.db.models import (
    AuditEvent,
    ClientRow,
    GoogleConnection,
    LocationRow,
    PublishAttempt,
    PublishJob,
    ReviewRow,
    WorkItem,
)
from localops.domain.enums import RunStatus
from localops.google import publish
from localops.settings import get_settings
from tests.google_world import RIVERSIDE, agree, ask_to_publish, decide, deliver, profiles, read_from_google
from tests.people import act, sign_in
from tests.test_runs import go

pytestmark = pytest.mark.db


@pytest.fixture
def shop(connected, google, later):
    """Riverside with one new review on Google, whose reply is approved, and a client that agreed to publishing."""
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    place = google.places["accounts/1"][RIVERSIDE]
    google.add_review(place, "r1", 5, "Great bread.")
    read_from_google(connected)
    go(connected, parts=["reviews"])
    assert agree().status_code == 200
    assert act(sign_in("csm"), reply(connected), "approve").status_code == 200
    return place


def reply(db) -> str:
    with db() as session:
        return str(session.scalars(select(WorkItem.id).filter_by(type="review_reply")).one())


def seen(item: str) -> dict:
    return sign_in("csm").get(f"/api/v1/work-items/{item}").json()


def state(item: str) -> tuple[str, str | None]:
    found = seen(item)
    return found["item"]["status"], found["publishing"]["state"]


def steps(db) -> list[tuple[str, str]]:
    with db() as session:
        return [(row.step, row.result) for row in session.scalars(select(PublishAttempt).order_by(PublishAttempt.id))]


def on_google(place) -> dict | None:
    return place.reviews[0].get("reviewReply")


# --- The whole way --------------------------------------------------------------------------------


def test_an_approved_reply_is_published_only_when_google_shows_it(connected, google, shop, later):
    item = reply(connected)
    words = seen(item)["payload"]["text"]
    assert not deliver(connected)  # approving sends nothing
    asked = ask_to_publish(sign_in("csm"), item).json()
    assert (asked["item"]["status"], asked["publishing"]["mode"]) == ("PUBLISHING", "mock")
    assert asked["request"]["url"].endswith(f"/v4/accounts/1/{RIVERSIDE}/reviews/r1/reply")
    assert on_google(shop) is None  # the web server sends nothing either

    assert deliver(connected)
    assert on_google(shop)["comment"] == words
    assert state(item) == ("PUBLISHING", "sent")  # Google has it, but is still checking it
    assert not deliver(connected)
    for minutes in (1, 5):
        assert seen(item)["published_at"] is None
        later.forward(minutes=minutes)
        assert deliver(connected)
    done = seen(item)
    assert (done["item"]["status"], done["publishing"]["state"]) == ("PUBLISHED", "live")
    assert done["published_at"]
    assert done["allowed_actions"] == []
    assert [event["action"] for event in done["events"]] == ["published", "sent", "publish", "approve", "created"]
    assert steps(connected) == [
        ("send", "started"),
        ("send", "accepted"),
        ("follow", "not_decided"),
        ("follow", "live"),
    ]
    assert google.calls("PUT", "/reply") == 1
    later.forward(days=30)
    assert not deliver(connected)
    with connected() as session:
        row = session.scalars(select(ReviewRow).where(ReviewRow.google_name.is_not(None))).one()
        assert (row.replied, row.reply_text) == (True, words)
        trail = session.scalars(select(AuditEvent.action).where(AuditEvent.action.like("publish%"))).all()
    assert trail == ["publishing_allowed", "publish_requested", "publish_ended"]


def test_what_the_publisher_did_cannot_be_changed(connected, shop):
    ask_to_publish(sign_in("csm"), reply(connected))
    deliver(connected)
    with pytest.raises(DBAPIError, match="history"), connected() as session:
        session.execute(text("UPDATE publish_attempts SET result = 'accepted'"))


# --- Nothing goes out that should not -------------------------------------------------------------


def test_nothing_is_published_before_a_person_approved_it(connected, google, shop):
    item = reply(connected)
    assert act(sign_in("csm"), item, "reopen", reason="Not sure").status_code == 200
    assert ask_to_publish(sign_in("csm"), item).json()["code"] == "wrong_status"
    assert ask_to_publish(sign_in("viewer"), item).status_code == 403
    assert not deliver(connected)
    assert google.calls("PUT", "/reply") == 0


def change_version(session, item):
    session.execute(
        text(
            """INSERT INTO work_item_versions (work_item_id, version_no, payload, validation, problems, checked_with)
            SELECT work_item_id, 2, '{"text": "Something else."}', validation, problems, checked_with
            FROM work_item_versions WHERE work_item_id = :item"""
        ),
        {"item": item},
    )
    session.execute(update(WorkItem).where(WorkItem.id == item).values(current_version=2))


def change_rules(session, item):
    session.execute(update(ClientRow).where(ClientRow.client_id == "T1").values(never_say=["bread"]))


def change_status(session, item):
    session.execute(update(WorkItem).where(WorkItem.id == item).values(status="PENDING_REVIEW"))


def take_consent_back(session, item):
    session.execute(update(GoogleConnection).values(publishing_agreed_at=None))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (change_version, "no longer the approved one"),
        (change_status, "no longer the approved one"),
        (change_rules, "rules have changed"),
        (take_consent_back, "agreed to publishing"),
    ],
)
def test_a_change_after_pressing_publish_stops_it(connected, google, shop, change, why):
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    with connected() as session:
        change(session, item)
    assert deliver(connected)
    assert google.calls("PUT", "/reply") == 0
    found = seen(item)["publishing"]
    assert found["state"] == "failed"
    assert why in found["problem"]


def test_a_change_while_google_is_being_read_stops_it_too(connected, google, shop, monkeypatch):
    """The second check comes after the last look at Google, directly before the text goes out."""
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    look = publish._find_reply

    def look_slowly(*args, **options):
        with connected() as session:
            change_rules(session, item)
        return look(*args, **options)

    monkeypatch.setattr(publish, "_find_reply", look_slowly)
    deliver(connected)
    assert google.calls("PUT", "/reply") == 0
    assert state(item) == ("PUBLISH_FAILED", "failed")


def test_a_review_that_changed_meanwhile_gets_no_reply(connected, google, shop):
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    shop.reviews[0] |= {"comment": "There was a nail in my roll.", "starRating": "ONE"}
    deliver(connected)
    assert google.calls("PUT", "/reply") == 0
    assert "changed this review" in seen(item)["publishing"]["problem"]


def test_a_reply_that_is_already_there_is_never_replaced_by_accident(connected, google, shop):
    item, csm = reply(connected), sign_in("csm")
    ask_to_publish(csm, item)
    shop.reviews[0]["reviewReply"] = {"comment": "Thanks from the owner", "updateTime": "2026-12-25T06:00:00Z"}
    deliver(connected)
    assert on_google(shop)["comment"] == "Thanks from the owner"
    found = seen(item)
    assert found["item"]["status"] == "PUBLISH_FAILED"
    assert found["publishing"]["current_reply"] == "Thanks from the owner"

    assert ask_to_publish(csm, item).json()["code"] == "has_reply"
    assert ask_to_publish(csm, item, replace=True).status_code == 200
    shop.reviews[0]["reviewReply"]["comment"] = "Thanks again from the owner"  # not the one the person saw
    deliver(connected)
    assert on_google(shop)["comment"] == "Thanks again from the owner"

    assert ask_to_publish(csm, item, replace=True).status_code == 200
    deliver(connected)
    assert on_google(shop)["comment"] == found["payload"]["text"]


def no_consent(db, google):
    agree(agreed=False)


def switched_off(db, google):
    get_settings().google_mode = "off"


def disconnected(db, google):
    sign_in("admin").delete("/api/v1/clients/T1/google")


def not_confirmed(db, google):
    decide(db, RIVERSIDE, None, "ignored")


def lost_connection(db, google):
    google.revoke_everything()
    read_from_google(db)


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (no_consent, "agreed to publishing"),
        (switched_off, "switched off"),
        (disconnected, "connect this client"),
        (not_confirmed, "no confirmed Google profile"),
        (lost_connection, "connect it again"),
    ],
)
def test_without_the_right_permission_nothing_can_be_published(connected, google, shop, change, why):
    change(connected, google)
    item = reply(connected)
    refused = ask_to_publish(sign_in("csm"), item)
    assert refused.json()["code"] == "cannot_publish"
    assert why in refused.json()["message"]
    assert why in seen(item)["publishing"]["blocked"]
    assert google.calls("PUT", "/reply") == 0


def test_an_imported_client_stays_simulated_although_google_is_connected(connected, google, shop):
    go(connected, client_id="T2", parts=["content"])
    admin = sign_in("admin")
    items = admin.get("/api/v1/work-items", params={"client_id": "T2"}).json()["items"]
    item = items[0]["id"]
    assert act(admin, item, "approve").status_code == 200
    done = ask_to_publish(admin, item).json()
    assert (done["item"]["status"], done["publishing"]["mode"]) == ("PUBLISHED_SIMULATED", "simulated")
    assert not deliver(connected)


def test_a_person_can_stop_it_until_it_is_sent(connected, google, shop):
    item, csm = reply(connected), sign_in("csm")
    assert ask_to_publish(csm, item).json()["allowed_actions"] == ["withdraw"]
    assert act(csm, item, "withdraw").json()["item"]["status"] == "APPROVED"
    assert not deliver(connected)
    ask_to_publish(csm, item)
    deliver(connected)
    late = act(csm, item, "withdraw")
    assert (late.status_code, late.json()["code"]) == (409, "wrong_status")
    assert google.calls("PUT", "/reply") == 1


# --- When Google does not answer well -------------------------------------------------------------


def test_a_lost_answer_is_not_a_failure_and_not_sent_again(connected, google, shop, later):
    """Google saved the reply, and only its answer got lost."""
    google.fail("/reply", None, after=True)
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    deliver(connected)
    assert state(item) == ("PUBLISHING", "sending")
    assert "not known" in seen(item)["publishing"]["problem"]
    later.forward(minutes=1)
    deliver(connected)
    later.forward(minutes=1)
    deliver(connected)
    assert state(item) == ("PUBLISHED", "live")
    assert google.calls("PUT", "/reply") == 1


@pytest.mark.parametrize("status", [None, 500, 503])
def test_a_reply_that_never_arrived_is_sent_again(connected, google, shop, later, status):
    google.fail("/reply", status)
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    deliver(connected)
    assert state(item) == ("PUBLISHING", "sending")
    later.forward(minutes=1)
    deliver(connected)  # looks, and does not find it
    assert state(item) == ("PUBLISHING", "waiting")
    later.forward(minutes=5)
    deliver(connected)
    assert state(item) == ("PUBLISHING", "sent")
    assert google.calls("PUT", "/reply") == 2


def test_when_google_stays_busy_a_person_gets_to_know(connected, google, shop, later):
    google.fail("/reply", 429, times=99, code="RESOURCE_EXHAUSTED")
    item, csm = reply(connected), sign_in("csm")
    ask_to_publish(csm, item)
    tries = 0
    while deliver(connected):
        tries += 1
        assert on_google(shop) is None
        later.forward(hours=1)
    assert tries == 5
    found = seen(item)
    assert found["item"]["status"] == "PUBLISH_FAILED"
    assert "busy" in found["publishing"]["problem"]
    assert found["published_at"] is None

    google.faults.clear()
    assert ask_to_publish(csm, item).json()["item"]["status"] == "PUBLISHING"  # and trying again works
    deliver(connected)
    assert on_google(shop)


@pytest.mark.parametrize(("status", "words"), [(400, "refused"), (403, "may not do this"), (404, "no longer exists")])
def test_a_clear_no_is_not_tried_again(connected, google, shop, status, words):
    google.fail("/reply", status, times=99, code="INVALID_ARGUMENT")
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    deliver(connected)
    assert state(item) == ("PUBLISH_FAILED", "failed")
    assert words in seen(item)["publishing"]["problem"]
    assert not deliver(connected)
    assert google.calls("PUT", "/reply") == 1


def test_an_ended_permission_stops_at_once(connected, google, shop):
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    google.revoke_everything()
    deliver(connected)
    assert state(item) == ("PUBLISH_FAILED", "failed")
    assert "connect it again" in seen(item)["publishing"]["problem"]


def test_a_reply_that_google_turns_down_comes_back_to_a_person(connected, google, shop, later):
    google.moderation = "REJECTED"
    item, csm = reply(connected), sign_in("csm")
    ask_to_publish(csm, item)
    for _ in range(3):
        deliver(connected)
        later.forward(minutes=5)
    found = seen(item)
    assert (found["item"]["status"], found["publishing"]["state"]) == ("PUBLISH_FAILED", "refused")
    assert "advertising and solicitation" in found["publishing"]["problem"]
    assert found["publishing"]["current_reply"] is None  # customers do not see it

    google.moderation = "APPROVED"
    act(csm, item, "reopen", reason="Google refused it")
    act(csm, item, "edit", payload={"text": "Thank you for coming by."})
    act(csm, item, "approve", version=2)
    ask_to_publish(csm, item, version=2)
    for _ in range(3):
        deliver(connected)
        later.forward(minutes=5)
    assert state(item) == ("PUBLISHED", "live")
    assert on_google(shop)["comment"] == "Thank you for coming by."


def test_waiting_for_googles_decision_ends_after_two_weeks(connected, google, shop, later):
    google.moderation = "PENDING"
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    looks = 0
    while deliver(connected):
        looks += 1
        assert state(item)[0] != "PUBLISHED"
        later.forward(days=1)
    assert 14 <= looks <= 18
    assert state(item) == ("PUBLISH_FAILED", "unclear")


# --- When a worker stops, or there are two ---------------------------------------------------------


class PowerCut(BaseException):
    pass


@pytest.mark.parametrize("google_got_it", [True, False])
def test_a_worker_that_stops_while_sending_leaves_no_doubt(
    connected, google, shop, later, monkeypatch, google_got_it
):
    send = publish._change

    def cut_off(api, order):
        if google_got_it:
            send(api, order)
        raise PowerCut

    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    with monkeypatch.context() as patch, pytest.raises(PowerCut):
        patch.setattr(publish, "_change", cut_off)
        deliver(connected)
    assert state(item) == ("PUBLISHING", "sending")
    assert not deliver(connected)  # for all anybody knows, that worker is still at it
    for _ in range(5):
        later.forward(minutes=6)
        deliver(connected)
    assert state(item) == ("PUBLISHED", "live")
    assert google.calls("PUT", "/reply") == 1


def test_two_workers_never_send_the_same_reply(connected, google, shop, later):
    ask_to_publish(sign_in("csm"), reply(connected))
    with connected() as session, connected() as other:
        first = publish.claim_next(session)
        assert publish.claim_next(other) is None
    with connected() as session:
        assert publish.claim_next(session) is None
    later.forward(minutes=6)  # the first one was asleep
    with connected() as session:
        second = publish.claim_next(session)
    publish.work_on(first)
    assert google.calls("PUT", "/reply") == 0
    publish.work_on(second)
    assert google.calls("PUT", "/reply") == 1


def test_an_error_of_our_own_is_tried_again_and_then_reported(connected, google, shop, later, monkeypatch):
    def broken(*args, **options):
        raise KeyError("review text that must not be shown")

    monkeypatch.setattr(publish, "_find_reply", broken)
    item = reply(connected)
    ask_to_publish(sign_in("csm"), item)
    while deliver(connected):
        later.forward(hours=2)
    found = seen(item)
    assert found["item"]["status"] == "PUBLISH_FAILED"
    assert "review text" not in str(found["publishing"])
    assert google.calls("PUT", "/reply") == 0


# --- Posts ----------------------------------------------------------------------------------------


@pytest.fixture
def plan(shop, connected, later):
    """The approved post of this location, due on the first day of its offer. It is the evening before."""
    status, _, _ = go(connected, parts=["content"])
    assert status is RunStatus.SUCCEEDED
    with connected() as session:
        chosen = select(WorkItem.id).filter_by(type="post", location_id="T1-01").order_by(WorkItem.subject_key)
        item = str(session.scalars(chosen.limit(1)).one())
    due = seen(item)["payload"]["post_date"]
    later.now = later.now.fromisoformat(f"{due}T14:00:00+00:00") - timedelta(days=1)
    assert act(sign_in("csm"), item, "approve").status_code == 200
    return item


def test_a_post_waits_for_its_day_and_then_goes_out_once(connected, google, shop, plan, later):
    asked = ask_to_publish(sign_in("csm"), plan).json()
    assert asked["publishing"]["next_try_at"].startswith(f"{asked['payload']['post_date']}T04:30")  # 10:00 in India
    assert not deliver(connected)
    later.forward(hours=14, minutes=30)
    deliver(connected)
    (post,) = shop.posts
    assert post["summary"] == asked["payload"]["text"]
    assert post["callToAction"]["url"] == "https://tealbakery.example/riverside"
    assert state(plan) == ("PUBLISHING", "sent")
    for minutes in (1, 5):
        later.forward(minutes=minutes)
        deliver(connected)
    assert state(plan) == ("PUBLISHED", "live")
    assert google.calls("POST", "/localPosts") == 1


def send_and_lose_the_answer(db, google, plan, later, after: bool) -> None:
    google.fail("/localPosts", None, after=after, method="POST")
    ask_to_publish(sign_in("csm"), plan)
    later.forward(hours=15)
    deliver(db)
    assert state(plan) == ("PUBLISHING", "sending")


def test_a_post_whose_answer_was_lost_is_found_again(connected, google, shop, plan, later):
    send_and_lose_the_answer(connected, google, plan, later, after=True)
    for _ in range(3):
        later.forward(minutes=5)
        deliver(connected)
    assert state(plan) == ("PUBLISHED", "live")
    assert len(shop.posts) == 1


def test_a_post_that_cannot_be_found_is_never_sent_again_without_a_person(connected, google, shop, plan, later):
    send_and_lose_the_answer(connected, google, plan, later, after=False)
    for _ in range(9):
        later.forward(minutes=61)
        deliver(connected)
    assert google.calls("POST", "/localPosts") == 1
    assert state(plan) == ("PUBLISH_FAILED", "unclear")
    assert "Look there" in seen(plan)["publishing"]["problem"]

    later.now -= timedelta(hours=9)
    assert ask_to_publish(sign_in("csm"), plan).status_code == 200  # a person has looked, and decided
    deliver(connected)
    assert len(shop.posts) == 1


def test_a_post_that_turns_up_later_is_not_repeated(connected, google, shop, plan, later):
    """The person publishes again, although Google did have the post. It is recognised, and not sent."""
    send_and_lose_the_answer(connected, google, plan, later, after=True)
    google.fail("/localPosts", 503, times=99, method="GET")
    for _ in range(5):
        later.forward(minutes=61)
        deliver(connected)
    assert state(plan) == ("PUBLISH_FAILED", "unclear")
    google.faults.clear()
    later.now -= timedelta(hours=5)
    ask_to_publish(sign_in("csm"), plan)
    deliver(connected)
    assert len(shop.posts) == 1
    assert google.calls("POST", "/localPosts") == 1
    assert state(plan) == ("PUBLISHING", "sent")


def test_a_second_version_is_not_added_to_the_first(connected, google, shop, plan, later):
    send_and_lose_the_answer(connected, google, plan, later, after=True)
    google.fail("/localPosts", 503, times=99, method="GET")
    for _ in range(5):
        later.forward(minutes=61)
        deliver(connected)
    google.faults.clear()
    later.now -= timedelta(hours=5)
    csm, old = sign_in("csm"), seen(plan)["payload"]
    act(csm, plan, "reopen", reason="Other words")
    act(csm, plan, "edit", payload=old | {"text": old["text"].replace("Hello", "Good morning")})
    act(csm, plan, "approve", version=2)
    ask_to_publish(csm, plan, version=2)
    deliver(connected)
    assert "earlier version" in seen(plan)["publishing"]["problem"]
    assert len(shop.posts) == 1


def test_a_post_whose_day_has_passed_is_not_published(connected, google, shop, plan, later):
    csm = sign_in("csm")
    ask_to_publish(csm, plan)
    later.forward(days=2)  # no worker was running
    deliver(connected)
    assert "has passed" in seen(plan)["publishing"]["problem"]
    assert ask_to_publish(csm, plan).json()["code"] == "too_late"
    assert shop.posts == []


def test_a_post_for_an_offer_that_changed_is_not_published(connected, google, shop, plan, later):
    ask_to_publish(sign_in("csm"), plan)
    with connected() as session:
        session.execute(text("UPDATE offers SET details = 'Something else entirely.'"))
    later.forward(hours=15)
    deliver(connected)
    assert "changed" in seen(plan)["publishing"]["problem"]
    assert shop.posts == []


def test_a_new_official_website_is_shown_before_it_is_published(connected, google, shop, plan, later):
    ask_to_publish(sign_in("csm"), plan)
    with connected() as session:
        where = LocationRow.location_id == "T1-01"
        session.execute(update(LocationRow).where(where).values(website="https://new.example"))
    later.forward(hours=15)
    deliver(connected)
    assert shop.posts == []
    assert state(plan) == ("PUBLISH_FAILED", "failed")


def test_a_job_for_the_mock_never_goes_to_google_itself(connected, google, shop, monkeypatch):
    ask_to_publish(sign_in("csm"), reply(connected))
    monkeypatch.setattr(get_settings(), "google_mode", "live")
    monkeypatch.setattr(get_settings(), "google_client_secret", SecretStr("x"))
    assert not deliver(connected)
    with connected() as session:
        assert session.scalars(select(PublishJob.status)).one() == "waiting"
    assert profiles(connected)[RIVERSIDE].mapping == "confirmed"
