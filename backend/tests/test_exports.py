import csv

import pytest
from sqlalchemy import select

from localops.db.models import AdvisoryRow, WorkflowRun
from localops.domain.contracts import CONTRACTS, SOW_CONTRACTS
from localops.evaluation.suites import NotReady, listings_suite, outputs_suite
from localops.exports import build_exports, save_exports
from localops.ingest.snapshot import save_labels
from tests.test_runs import go
from tests.world import SensibleModel, load_world

pytestmark = pytest.mark.db


def export(db, clients=("T1",)):
    with db() as session:
        return build_exports(session, list(clients))


def test_every_file_is_written_with_its_agreed_columns(db, tmp_path):
    load_world(db)
    go(db)
    with db() as session:
        counts = save_exports(session, ["T1"], tmp_path)
    assert counts.keys() == CONTRACTS.keys()
    for name in SOW_CONTRACTS:
        with (tmp_path / name).open(newline="") as handle:
            assert tuple(next(csv.reader(handle))) == SOW_CONTRACTS[name]
    assert counts["listing_audit.csv"] == 2
    assert counts["review_replies.csv"] == 4
    assert counts["review_decisions_all.csv"] == 5
    assert counts["weekly_summary.csv"] == 2
    assert counts["post_plan.csv"] == 3


def test_risky_replies_are_marked_as_holds(db):
    load_world(db)
    go(db)
    rows = {row["review_id"]: row for row in export(db)["review_replies.csv"]}
    assert rows["r-nail"]["decision"] == "escalate_now"
    assert "HOLD" in rows["r-nail"]["reason"]
    assert rows["r-nail"]["draft_reply"]


def test_a_part_that_never_ran_has_no_file(db):
    load_world(db)
    go(db, parts=["listings"])
    assert "review_replies.csv" not in export(db)
    assert "post_plan.csv" not in export(db)


def test_only_the_newest_run_is_exported(db):
    load_world(db)
    go(db, parts=["listings"])
    go(db, parts=["listings"])
    assert len(export(db)["listing_audit.csv"]) == 2


def test_questions_are_not_repeated_after_a_listings_only_run(db):
    load_world(db)
    go(db)
    go(db, parts=["listings"])
    shared = {"client_id": "T1", "topic": "test", "question": "?"}
    with db() as session:
        full, listings_only = session.scalars(select(WorkflowRun.id).order_by(WorkflowRun.created_at))
        session.add_all(
            [
                AdvisoryRow(run_id=full, part="listings", listing_id="ggl-7f3a", observation="old", **shared),
                AdvisoryRow(run_id=full, part="content", observation="content", **shared),
                AdvisoryRow(
                    run_id=listings_only, part="listings", listing_id="ggl-7f3a", observation="new", **shared
                ),
            ]
        )
        session.commit()
    rows = [r["observation"] for r in export(db)["audit_advisories.csv"] if r["topic"] == "test"]
    assert rows == ["new", "content"]


def test_one_client_never_sees_another(db):
    load_world(db)
    go(db)
    go(db, client_id="T2")
    files = export(db, ["T2"])
    assert {row["review_id"] for row in files["review_decisions_all.csv"]} == {"r-other"}
    assert {row["location_id"] for row in files["post_plan.csv"]} == {"T2-01"}


def test_a_review_whose_draft_failed_still_has_a_row(db):
    load_world(db)
    go(db, SensibleModel({"reply": ["timeout"] * 50}), parts=["reviews"])
    rows = export(db)["review_replies.csv"]
    assert len(rows) == 4
    assert all(row["draft_reply"] == "" and "No draft could be written" in row["reason"] for row in rows)


def test_finished_output_is_checked_again(db):
    load_world(db)
    with db() as session, pytest.raises(NotReady):
        outputs_suite(session)
    go(db)
    with db() as session:
        report = outputs_suite(session)
    assert report.passed, [g for g in report.gates if not g.passed]
    assert (report.metrics["replies"], report.metrics["posts"]) == (4, 3)


def test_listing_labels_decide_the_listing_gate(db):
    load_world(db)
    label = {"item_id": "ggl-7f3a", "issue_type": "phone_mismatch", "severity": "high"}
    with db() as session:
        save_labels(session, "listing_issues", [label])
        report = listings_suite(session)
    assert report.metrics["found"] == 1
    assert report.metrics["false_alarms"] == ["T1-02: missing_listing"]  # has no label, so it counts against us
