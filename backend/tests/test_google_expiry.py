"""Google's 30 days: its content goes, our decisions stay, and imported data is never touched."""

from datetime import date

import pytest
from sqlalchemy import func, select

from localops.approvals.queue import CLEARED
from localops.db.models import (
    AnalysisCache,
    AuditFinding,
    Base,
    ClientRow,
    GoogleLocation,
    GoogleMetric,
    ListingRow,
    LocationSummary,
    ReviewAnalysis,
    ReviewRow,
    WorkflowRun,
    WorkItem,
    WorkItemEvent,
    WorkItemVersion,
)
from localops.domain.enums import RunStatus
from localops.google import expiry
from localops.workflows.runner import claim_next, create_run, execute, read_again, tidy_up
from tests.google_world import RIVERSIDE, agree, ask_to_publish, decide, deliver, profiles, read_from_google
from tests.people import act, item_id, sign_in
from tests.test_google_reviews import reviews
from tests.test_runs import go

pytestmark = pytest.mark.db
GOOD, NAIL = "Great bread, and Asha was so kind.", "There was a piece of glass in my roll."


@pytest.fixture
def shop(connected, google, later):
    """Riverside with a wrong phone number and two reviews. Everything was read, and there are proposals."""
    google.clock = later
    place = google.places["accounts/1"][RIVERSIDE]
    place.data["phoneNumbers"] = {"primaryPhone": "080 5550 9999"}
    place.metrics["CALL_CLICKS"] = {"2026-12-20": 3}
    google.add_review(place, "good", 5, GOOD, author="Mira Test")
    google.add_review(place, "nail", 1, NAIL, author="Dev Sample")
    read_from_google(connected)
    decide(connected, RIVERSIDE, "T1-01")
    assert read_from_google(connected)[0] is RunStatus.SUCCEEDED
    assert go(connected, parts=["reviews"])[0] is RunStatus.SUCCEEDED
    with connected() as session:  # the database has its own clock, so these rows would look older than they are
        for table, column in ((WorkflowRun, "created_at"), (AnalysisCache, "created_at"), (WorkItem, "updated_at")):
            session.query(table).update({column: later()})
        session.query(GoogleLocation).update({"last_seen_at": later()})
    return place


def clear(db) -> dict[str, int]:
    with db() as session:
        return expiry.clear_old(session)


def fixes(db) -> list[WorkItem]:
    with db() as session:
        on_google = select(ListingRow.listing_id).where(ListingRow.google_location_id.is_not(None))
        about = WorkItem.context["listing_id"].astext.in_(on_google)
        return list(session.scalars(select(WorkItem).where(WorkItem.type == "listing_fix", about)))


def reply_to(db, name: str) -> str:
    return item_id(db, reviews(db)[name].review_id)


def everything(db, *but: type[Base]) -> str:
    """The whole database as text, to look for words that must be gone."""
    tables = [table for table in Base.metadata.sorted_tables if table not in [one.__table__ for one in but]]
    with db() as session:
        return "\n".join(str(row) for table in tables for row in session.execute(select(table)).all())


def imported(db) -> list:
    with db() as session:
        rows = [
            *session.execute(select(*ReviewRow.__table__.columns).where(ReviewRow.google_name.is_(None))),
            *session.execute(select(*ListingRow.__table__.columns).where(ListingRow.google_location_id.is_(None))),
        ]
    return sorted(map(str, rows))


def test_what_google_confirmed_in_the_last_30_days_stays(connected, shop, later):
    before = everything(connected)
    later.forward(days=29)
    assert clear(connected) == {"places": 0, "reviews": 0}
    assert everything(connected) == before


def test_after_30_days_nothing_from_google_is_left(connected, shop, later):
    before = imported(connected)
    assert GOOD in everything(connected) and "5550 9999" in everything(connected)
    assert len(fixes(connected)) >= 1
    later.forward(days=31)
    assert clear(connected) == {"places": 1, "reviews": 2}
    left = everything(connected)
    for words in (GOOD, NAIL, "glass", "Mira", "Dev Sample", "5550 9999"):
        assert words not in left, words
    with connected() as session:
        for table in (GoogleMetric, AnalysisCache, ReviewAnalysis, LocationSummary):
            assert session.scalar(select(func.count()).select_from(table)) == 0, table
        about_google = select(AuditFinding).where(AuditFinding.listing_id.is_not(None))
        assert session.scalars(about_google).all() == []
        listing = session.scalars(select(ListingRow).where(ListingRow.google_location_id.is_not(None))).one()
        assert (listing.name, listing.phone, listing.cleared_at) == ("", "", later())
        place = session.scalars(select(GoogleLocation).filter_by(name=RIVERSIDE)).one()
        assert (place.location_id, place.mapping, place.title) == ("T1-01", "confirmed", "")
    assert imported(connected) == before
    assert clear(connected) == {"places": 0, "reviews": 0}  # nothing more to do


def test_open_items_are_closed_and_decisions_stay(connected, shop, later):
    good, nail = reply_to(connected, "good"), reply_to(connected, "nail")
    assert act(sign_in("csm"), good, "approve").status_code == 200
    later.forward(days=31)
    clear(connected)
    seen = {key: sign_in("csm").get(f"/api/v1/work-items/{key}").json() for key in (good, nail)}
    assert [seen[key]["item"]["status"] for key in (good, nail)] == ["APPROVED", "SUPERSEDED"]
    assert seen[good]["versions"][0]["payload"]["text"]  # our own words
    assert seen[good]["context"]["text"] == "" and seen[good]["context"]["decision"] == "auto_approve"
    assert seen[good]["item"]["title"] == "Review: Riverside"
    assert (seen[nail]["events"][0]["action"], seen[nail]["events"][0]["reason"]) == (CLEARED, expiry.WHY)
    refused = act(sign_in("csm"), good, "reopen", reason="Let me see it again").json()
    assert (refused["code"], "Read from Google again" in refused["message"]) == ("wrong_status", True)


def test_a_reply_waits_until_its_review_was_read_again(connected, google, shop, later):
    agree()
    item = reply_to(connected, "good")
    act(sign_in("csm"), item, "approve")
    later.forward(days=31)
    clear(connected)
    assert "Read from Google again" in ask_to_publish(sign_in("csm"), item).json()["message"]
    read_from_google(connected)
    go(connected, parts=["reviews"])
    seen = sign_in("csm").get(f"/api/v1/work-items/{item}").json()
    assert (seen["item"]["status"], seen["item"]["current_version"]) == ("APPROVED", 1)
    assert (seen["context"]["text"], seen["item"]["title"]) == (GOOD, "5-star review: Riverside")
    assert ask_to_publish(sign_in("csm"), item).status_code == 200
    deliver(connected)
    assert shop.reviews[0]["reviewReply"]["comment"] == seen["versions"][0]["payload"]["text"]


def test_a_persons_own_words_come_back_with_the_review(connected, shop, later):
    good, nail = reply_to(connected, "good"), reply_to(connected, "nail")
    words = "Thank you for the kind words. See you soon in Riverside."
    assert act(sign_in("csm"), good, "edit", payload={"text": words}).status_code == 200
    with connected() as session:
        session.get_one(WorkItem, good).updated_at = later()
    later.forward(days=31)
    clear(connected)
    read_from_google(connected)
    go(connected, parts=["reviews"])
    mine, other = (sign_in("csm").get(f"/api/v1/work-items/{key}").json() for key in (good, nail))
    assert (mine["item"]["status"], mine["item"]["current_version"]) == ("PENDING_REVIEW", 2)
    assert mine["events"][0]["action"] == "shown_again"
    with connected() as session:
        last = (
            select(WorkItemVersion.payload).filter_by(work_item_id=good).order_by(WorkItemVersion.version_no.desc())
        )
        assert session.scalars(last).first()["text"] == words
    assert (other["item"]["status"], other["item"]["current_version"]) == ("ESCALATED", 2)  # nobody had touched it


def test_a_review_that_is_still_the_same_keeps_its_reading(connected, shop, later):
    """The review was read again last week, so what we saved about it is still what Google shows."""
    later.forward(days=25)
    read_from_google(connected)
    later.forward(days=10)
    assert clear(connected) == {"places": 0, "reviews": 0}
    item = sign_in("csm").get(f"/api/v1/work-items/{reply_to(connected, 'good')}").json()
    assert (item["item"]["status"], item["context"]["text"]) == ("PENDING_REVIEW", GOOD)


def test_a_copy_of_words_that_changed_on_google_goes(connected, shop, later):
    item = reply_to(connected, "good")
    act(sign_in("csm"), item, "approve")
    with connected() as session:
        session.get_one(WorkItem, item).updated_at = later()
    later.forward(days=25)
    changed = later().isoformat().replace("+00:00", "Z")
    shop.reviews[0] |= {"comment": "I take it all back.", "updateTime": changed}
    read_from_google(connected)
    later.forward(days=10)
    clear(connected)
    assert GOOD not in everything(connected)
    assert "I take it all back." in everything(connected)


def test_disconnecting_deletes_it_all_and_the_import_is_back(connected, google, shop):
    before = imported(connected)
    admin = sign_in("admin")
    assert admin.delete("/api/v1/clients/T1/google").json() == {"confirmed_by_google": True}
    left = everything(connected)
    for words in (GOOD, NAIL, "Mira", "5550 9999"):
        assert words not in left, words
    with connected() as session:
        assert session.get_one(ClientRow, "T1").data_source == "import"
        assert session.scalar(select(func.count()).select_from(GoogleLocation)) == 0
        assert session.scalar(select(func.count()).where(WorkItemEvent.action == CLEARED)) >= 2
    assert imported(connected) == before
    assert go(connected, parts=["listings"])[0] is RunStatus.SUCCEEDED
    assert admin.delete("/api/v1/clients/T1/google").status_code == 200  # a second click does no harm


def test_disconnecting_stops_a_run_so_that_it_saves_nothing_more(connected, google, shop, later):
    with connected() as session:
        create_run(session, "T1", date(2026, 12, 28), ["google"])
    with connected() as session:
        mine = claim_next(session)
    assert sign_in("admin").delete("/api/v1/clients/T1/google").status_code == 200
    assert execute(mine, None) is RunStatus.CANCELLED
    assert profiles(connected) == {}


def test_what_was_read_for_the_wrong_location_goes(connected, shop):
    assert decide(connected, RIVERSIDE, "T1-02").status_code == 200
    place = profiles(connected)[RIVERSIDE]
    assert (place.location_id, place.synced_at) == ("T1-02", None)
    # The AI's saved answers may stay for their 30 days: the client is still connected, so nobody pays for them twice.
    assert GOOD not in everything(connected, AnalysisCache)
    assert decide(connected, RIVERSIDE, "T1-02").status_code == 200  # the same answer again changes nothing


def test_the_worker_reads_a_client_again_after_a_day(connected, google, shop, later):
    def due() -> list[str]:
        with connected() as session:
            return read_again(session)

    assert due() == []
    later.forward(hours=25)
    assert due() == ["T1"]
    assert due() == []  # it waits in the queue already
    with connected() as session:
        run = session.scalars(select(WorkflowRun).filter_by(status="queued")).one()
        assert (run.parts, run.requested_by, run.as_of) == (["google"], None, later().date())


def test_a_connection_that_was_lost_is_not_read_again(connected, google, shop, later, monkeypatch):
    from localops.settings import get_settings

    later.forward(days=31)
    monkeypatch.setattr(get_settings(), "google_mode", "off")
    tidy_up()
    with connected() as session:
        assert session.scalars(select(WorkflowRun).filter_by(status="queued")).all() == []
    assert GOOD not in everything(connected)  # the 30 days also count while Google is switched off


def test_tidying_up_never_stops_the_worker(monkeypatch, caplog):
    def broken(session):
        raise RuntimeError("no database")

    monkeypatch.setattr(expiry, "clear_old", broken)
    tidy_up()
    assert "tidy_up_failed" in caplog.text
