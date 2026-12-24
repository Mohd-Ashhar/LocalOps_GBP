import csv

import pytest

from localops.domain.contracts import SOW_CONTRACTS, write_csv


def test_scored_files_have_exactly_the_sow_columns():
    assert SOW_CONTRACTS == {
        "listing_audit.csv": (
            "listing_id",
            "issue_type",
            "current_value",
            "correct_value",
            "severity",
            "suggested_fix",
        ),
        "review_replies.csv": ("review_id", "decision", "draft_reply", "reason"),
        "post_plan.csv": ("location_id", "post_date", "post_text", "cta", "source_offer"),
    }


def test_write_csv_keeps_column_order_and_quotes_text(tmp_path):
    row = {"reason": 'said "hi", twice', "draft_reply": "a\nb", "decision": "auto_approve", "review_id": "r1"}
    assert write_csv(tmp_path, "review_replies.csv", [row]) == 1
    with (tmp_path / "review_replies.csv").open(encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames) == SOW_CONTRACTS["review_replies.csv"]
        assert next(reader) == row


@pytest.mark.parametrize("row", [{"review_id": "r1"}, {"review_id": "r1", "extra": "x"}])
def test_write_csv_refuses_wrong_columns(tmp_path, row):
    with pytest.raises(ValueError, match="do not match the contract"):
        write_csv(tmp_path, "review_replies.csv", [row])
    assert not (tmp_path / "review_replies.csv").exists()
