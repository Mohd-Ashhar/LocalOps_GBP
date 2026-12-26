"""Listing completeness score. The formula and points are in backend/config/scoring.yaml."""

from datetime import date

from localops.domain.enums import Severity
from localops.domain.models import FieldComparison, Finding, Listing, ListingScore, Location
from localops.settings import load_config

CREDIT = {"same": 1.0, "equivalent": 1.0, "different": 0.5, "missing": 0.0}


def photos_are_stale(listing: Listing, as_of: date) -> bool:
    if listing.last_photo_date is None:
        return True
    return (as_of - listing.last_photo_date).days > load_config("scoring")["max_photo_age_days"]


def score_listing(
    listing: Listing, location: Location, comparison: list[FieldComparison], as_of: date
) -> ListingScore:
    rules = load_config("scoring")
    verdicts = {c.field: c.verdict for c in comparison}
    components: dict[str, float | None] = {}
    applicable = 0
    for field, points in rules["graded"].items():
        if verdicts[field] == "not_applicable":
            components[field] = None
            continue
        applicable += points
        components[field] = points * CREDIT[verdicts[field]]
    checks = {
        "verified": listing.verified,
        "photo_count": listing.photo_count >= rules["min_photos"],
        "photo_freshness": not photos_are_stale(listing, as_of),
    }
    for field, points in rules["pass_fail"].items():
        applicable += points
        components[field] = float(points) if checks[field] else 0.0
    earned = sum(value for value in components.values() if value is not None)
    return ListingScore(
        listing_id=listing.listing_id,
        client_id=location.client_id,
        location_id=location.location_id,
        # Half points round up, so the result does not depend on Python's banker's rounding.
        score=int(100 * earned / applicable + 0.5),
        earned=earned,
        applicable=applicable,
        components=components,
        comparison=comparison,
    )


def cap_score(score: ListingScore, findings: list[Finding]) -> ListingScore:
    """Holds the score down while a serious fault is open. The points stay as they were."""
    cap = load_config("scoring")["serious_fault_cap"]
    serious = next((f.issue_type for f in findings if f.severity == Severity.HIGH), None)
    if serious is None or score.score <= cap:
        return score
    return score.model_copy(update={"score": cap, "capped_by": serious})
