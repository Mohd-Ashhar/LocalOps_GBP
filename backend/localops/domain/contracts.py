"""The CSV files we deliver. Column names and order for the scored files come from the SOW."""

import csv
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

SOW_CONTRACTS: dict[str, tuple[str, ...]] = {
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

# The SOW requires this content but does not fix the columns.
SUPPORTING_CONTRACTS: dict[str, tuple[str, ...]] = {
    "listing_scores.csv": (
        "listing_id",
        "location_id",
        "score",
        "points_earned",
        "points_applicable",
        "capped_by",
        "name",
        "address",
        "phone",
        "website",
        "hours",
        "categories",
        "holiday_hours",
        "verified",
        "photo_count",
        "photo_freshness",
    ),
    "weekly_summary.csv": (
        "location_id",
        "week_start",
        "week_end",
        "reviews_this_week",
        "avg_rating_this_week",
        "reviews_last_28_days",
        "avg_rating_last_28_days",
        "reviews_prior_28_days",
        "avg_rating_prior_28_days",
        "rating_trend",
        "theme_1",
        "theme_1_count",
        "theme_2",
        "theme_2_count",
        "theme_3",
        "theme_3_count",
        "summary",
    ),
    "review_decisions_all.csv": (
        "review_id",
        "location_id",
        "decision",
        "primary_theme",
        "intents",
        "already_replied",
        "reason",
    ),
    "audit_advisories.csv": ("listing_id", "location_id", "topic", "observation", "question_for_client"),
    # The SOW: "Rd vs Road may be the same thing, or may not. Decide, and say why."
    "accepted_differences.csv": ("listing_id", "field", "listing_value", "official_value", "why_accepted"),
    "post_exclusions.csv": ("offer_id", "location_id", "week", "reason_code", "reason"),
}

CONTRACTS = SOW_CONTRACTS | SUPPORTING_CONTRACTS


def write_csv(folder: Path, filename: str, rows: Iterable[Mapping[str, Any]]) -> int:
    """Write one deliverable. Fails if a row does not have exactly the agreed columns."""
    columns = CONTRACTS[filename]
    checked = []
    for number, row in enumerate(rows, start=1):
        if set(row) != set(columns):
            wrong = sorted(set(row) ^ set(columns))
            raise ValueError(f"{filename} row {number}: columns do not match the contract: {wrong}")
        checked.append({c: "" if row[c] is None else row[c] for c in columns})
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / filename).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(checked)
    return len(checked)
