"""Reading reviews from Google: nothing twice, nothing lost, and no reply to a review that already has one."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from localops.db.models import GoogleLocation, ReviewRow, WorkItem, WorkItemVersion
from localops.domain.enums import RunStatus
from localops.google.translate import to_review
from tests.google_world import RIVERSIDE, decide, profiles, read_from_google
from tests.people import act, item_id, sign_in
from tests.test_runs import go

pytestmark = pytest.mark.db
FULL = f"accounts/1/{RIVERSIDE}/reviews/"


@pytest.fixture
def shop(connected, google):
    """Riverside is confirmed and has been read, with no reviews yet."""
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    assert read_from_google(connected)[0] is RunStatus.SUCCEEDED
    return google.places["accounts/1"][RIVERSIDE]


def reviews(db) -> dict[str, ReviewRow]:
    with db() as session:
        rows = session.scalars(select(ReviewRow).where(ReviewRow.google_name.is_not(None)))
        return {row.google_name.rsplit("/", 1)[-1]: row for row in rows}


def test_a_review_keeps_googles_words_times_and_name(google):
    place = google.places["accounts/1"][RIVERSIDE]
    given = google.add_review(place, "r1", 2, "Slow, but kind. ☕", author="Asha One")
    row = to_review(given)
    assert (row["rating"], row["text"], row["author"], row["replied"]) == (2, "Slow, but kind. ☕", "Asha One", False)
    assert row["google_name"] == f"{RIVERSIDE}/reviews/r1"
    assert row["posted_at"] == google.clock()
    # Another manager of the same location sees another account in the name, and it is still the same review.
    assert to_review(given | {"name": f"accounts/7/{RIVERSIDE}/reviews/r1"})["review_id"] == row["review_id"]
    hidden = to_review(given | {"reviewer": {"displayName": "A Google User", "isAnonymous": True}})
    assert hidden["author"] == ""


@pytest.mark.parametrize(
    ("state", "replied"), [("APPROVED", True), ("PENDING", True), (None, True), ("REJECTED", False)]
)
def test_a_reply_that_google_refused_does_not_count(google, state, replied):
    given = google.add_review(google.places["accounts/1"][RIVERSIDE], "r1", 5, "Nice")
    reply = {"comment": "Thanks", "updateTime": "2026-12-24T06:00:00Z"}
    reply |= {"reviewReplyState": state} if state else {}
    assert to_review(given | {"reviewReply": reply})["replied"] is replied


def test_every_page_is_read_once_and_later_only_what_changed(connected, google, shop):
    for number in range(7):
        google.add_review(shop, f"r{number}", 5, f"Good bread number {number}")
        google.clock.forward(minutes=1)
    google.page_size = 3
    read_from_google(connected)
    first = reviews(connected)
    assert len(first) == 7
    shop.reviews[0] |= {"comment": "I changed my mind", "starRating": "ONE", "updateTime": "2026-12-25T06:00:00Z"}
    google.add_review(shop, "r9", 4, "", at=datetime(2026, 12, 25, 7, tzinfo=UTC))
    google.page_size, before = 4, google.calls("GET", "/reviews")
    read_from_google(connected)
    assert google.calls("GET", "/reviews") == before + 1  # the first page already reached a known review
    now = reviews(connected)
    assert len(now) == 8
    assert (now["r0"].review_id, now["r0"].rating, now["r0"].text) == (first["r0"].review_id, 1, "I changed my mind")
    assert (now["r9"].rating, now["r9"].text) == (4, "")


def test_a_full_reading_each_week_finds_deleted_and_answered_reviews(connected, google, shop):
    for number in ("r1", "r2"):
        google.add_review(shop, number, 5, f"Good bread {number}")
    read_from_google(connected)
    shop.reviews.pop(0)
    shop.reviews[0]["reviewReply"] = {"comment": "Thanks", "updateTime": "2026-12-24T07:00:00Z"}
    read_from_google(connected)
    assert reviews(connected)["r1"].gone_at is None  # not known yet
    with connected() as session:
        row = session.scalars(select(GoogleLocation).filter_by(name=RIVERSIDE)).one()
        row.reviews_complete_at -= timedelta(days=8)
    read_from_google(connected)
    found = reviews(connected)
    assert found["r1"].gone_at
    assert (found["r2"].replied, found["r2"].reply_text) == (True, "Thanks")


def test_a_reading_that_stops_halfway_loses_and_deletes_nothing(connected, google, shop):
    for number in range(4):
        google.add_review(shop, f"r{number}", 5, f"Good bread number {number}")
    google.page_size = 2
    read_from_google(connected)
    with connected() as session:
        session.scalars(select(GoogleLocation).filter_by(name=RIVERSIDE)).one().reviews_complete_at = None
    google.fail(f"{RIVERSIDE}/reviews", 503, times=99, skip=1)
    status, _ = read_from_google(connected)
    assert status is RunStatus.PARTIAL
    assert [row.gone_at for row in reviews(connected).values()] == [None] * 4
    assert "busy" in profiles(connected)[RIVERSIDE].problem
    google.faults.clear()
    read_from_google(connected)
    assert profiles(connected)[RIVERSIDE].problem is None


def test_reviews_from_google_go_through_the_usual_triage(connected, google, shop):
    google.add_review(shop, "good", 5, "Great bread.")
    google.add_review(shop, "nail", 1, "There was a nail in my roll.")
    done = {"comment": "Thank you!", "updateTime": "2026-12-24T07:00:00Z", "reviewReplyState": "APPROVED"}
    google.add_review(shop, "done", 5, "Lovely.", reviewReply=done)
    read_from_google(connected)
    status, _, _ = go(connected, parts=["reviews"])
    assert status is RunStatus.SUCCEEDED
    ids = {name: row.review_id for name, row in reviews(connected).items()}
    with connected() as session:
        items = {item.subject_key: item for item in session.scalars(select(WorkItem).filter_by(type="review_reply"))}
    assert items.keys() == {ids["good"], ids["nail"]}  # the answered one gets no draft
    assert items[ids["nail"]].status == "ESCALATED"
    assert items[ids["good"]].location_id == "T1-01"


def test_a_review_that_changed_needs_a_new_decision(connected, google, shop):
    """The approved words answered another text, so the approval does not carry over. The old words stay on file."""
    google.add_review(shop, "r1", 5, "Great bread.")
    read_from_google(connected)
    go(connected, parts=["reviews"])
    key = reviews(connected)["r1"].review_id
    item = item_id(connected, key)
    assert act(sign_in("csm"), item, "approve").status_code == 200
    go(connected, parts=["reviews"])
    assert sign_in("csm").get(f"/api/v1/work-items/{item}").json()["item"]["status"] == "APPROVED"

    changed = {"comment": "There was a nail in my roll.", "starRating": "ONE", "updateTime": "2026-12-25T06:00:00Z"}
    shop.reviews[0] |= changed
    read_from_google(connected)
    go(connected, parts=["reviews"])
    seen = sign_in("csm").get(f"/api/v1/work-items/{item}").json()
    assert (seen["item"]["status"], seen["item"]["current_version"]) == ("ESCALATED", 2)
    assert seen["context"]["text"] == "There was a nail in my roll."
    assert seen["events"][0]["reason"] == "The reviewer has changed the review"
    with connected() as session:
        versions = select(func.count()).select_from(WorkItemVersion).filter_by(work_item_id=item)
        assert session.scalar(versions) == 2
