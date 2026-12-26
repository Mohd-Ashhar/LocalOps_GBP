"""Turns matches and comparisons into findings a CSM can act on. No AI is involved."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from localops.domain.enums import IssueType, MatchOutcome
from localops.domain.models import (
    Advisory,
    FieldComparison,
    Finding,
    Listing,
    ListingMatch,
    ListingScore,
    Location,
    Review,
)
from localops.domain.wording import full_date, spoken_hours
from localops.listings.compare import compare_all
from localops.listings.match import match_all
from localops.listings.score import photos_are_stale, score_listing
from localops.settings import load_config

FIELD_ISSUES = {
    "name": IssueType.NAME,
    "address": IssueType.ADDRESS,
    "phone": IssueType.PHONE,
    "website": IssueType.WEBSITE,
    "hours": IssueType.HOURS,
    "categories": IssueType.CATEGORY,
    "holiday_hours": IssueType.HOLIDAY_HOURS,
}


@dataclass
class AuditResult:
    matches: list[ListingMatch] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    scores: list[ListingScore] = field(default_factory=list)
    advisories: list[Advisory] = field(default_factory=list)


def audit(
    listings: list[Listing],
    locations: list[Location],
    reviews: list[Review],
    special_hours: dict[str, dict[date, str]],
    as_of: date,
    confirmed: dict[str, str] | None = None,
) -> AuditResult:
    result = AuditResult(matches=match_all(listings, locations, special_hours, confirmed))
    by_id = {listing.listing_id: listing for listing in listings}
    reviews_by_listing: dict[str, list[Review]] = defaultdict(list)
    for review in reviews:
        reviews_by_listing[review.listing_id].append(review)
    placed: dict[str, list[ListingMatch]] = defaultdict(list)
    for match in result.matches:
        if match.location_id:
            placed[match.location_id].append(match)

    for location in locations:
        expected = special_hours.get(location.location_id, {})
        matches = placed.get(location.location_id, [])
        if not matches:
            if location.is_open:
                result.findings.append(_missing_listing(location))
            continue
        for match in matches:
            listing = by_id[match.listing_id]
            comparison = compare_all(listing, location, expected if location.is_open else {})
            result.scores.append(score_listing(listing, location, comparison, as_of))
            context = _Context(listing, location, match, comparison, reviews_by_listing[listing.listing_id])
            result.findings.extend(_findings_for(context, as_of))
            if not location.is_open and context.reviews:
                result.advisories.append(_closed_but_active(context))
    return result


@dataclass
class _Context:
    listing: Listing
    location: Location
    match: ListingMatch
    comparison: list[FieldComparison]
    reviews: list[Review]

    def finding(self, issue: IssueType, **values) -> Finding:
        return Finding(
            client_id=self.location.client_id,
            location_id=self.location.location_id,
            listing_id=self.listing.listing_id,
            issue_type=issue,
            severity=load_config("scoring")["severity"][issue],
            **values,
        )


def _findings_for(ctx: _Context, as_of: date) -> list[Finding]:
    """A structural problem is reported once, with other faults as detail, so it is not buried in noise."""
    if ctx.match.outcome is MatchOutcome.AMBIGUOUS:
        return [_uncertain(ctx)]
    if ctx.match.outcome is MatchOutcome.DUPLICATE_CANDIDATE:
        return [_duplicate(ctx, as_of)]
    if not ctx.location.is_open:
        return [_closed(ctx)]
    return _field_findings(ctx, as_of)


def _missing_listing(location: Location) -> Finding:
    issue = IssueType.MISSING_LISTING
    return Finding(
        client_id=location.client_id,
        location_id=location.location_id,
        listing_id=None,
        issue_type=issue,
        field="listing",
        severity=load_config("scoring")["severity"][issue],
        current_value="no listing found",
        correct_value=f"create and verify listing for {location.location_id}: {location.name}",
        suggested_fix=(
            f"Create a Google listing for {location.name}, {location.address}, {location.phone}, then verify it."
        ),
        method="No listing matched this open location on name, address, phone or website",
        evidence={"official_name": location.name, "official_address": location.address},
    )


def _uncertain(ctx: _Context) -> Finding:
    options = ", ".join(ctx.match.candidates)
    return ctx.finding(
        IssueType.UNCERTAIN_MATCH,
        field="listing",
        current_value=f"{ctx.listing.name}, {ctx.listing.address}",
        correct_value=f"needs review: could belong to {options}",
        suggested_fix="Needs review: confirm which location this listing belongs to before changing anything.",
        method=ctx.match.reason,
        evidence={"agreeing": ctx.match.agreeing, "disagreeing": ctx.match.disagreeing},
        confirm_with_client=True,
    )


def _duplicate(ctx: _Context, as_of: date) -> Finding:
    primary = ctx.match.candidates[0]
    others = [f"{c.field.replace('_', ' ')} ({c.reason})" for c in ctx.comparison if c.is_problem]
    if not ctx.listing.verified:
        others.append("not verified")
    if photos_are_stale(ctx.listing, as_of):
        others.append("old photos")
    count = len(ctx.reviews)
    fix = f"Ask Google to merge this into {primary}"
    fix += f" so its {count} reviews are kept, then remove it." if count else ", then remove it."
    if others:
        fix += f" Do not fix it separately. It also has: {', '.join(others)}."
    return ctx.finding(
        IssueType.DUPLICATE_LISTING,
        field="listing",
        current_value=f"second listing for {ctx.location.location_id}: {ctx.listing.name}",
        correct_value=f"merge into {primary} and remove",
        suggested_fix=fix,
        method=f"{', '.join(ctx.match.agreeing)} match {ctx.location.location_id}. {ctx.match.reason}",
        evidence={"primary": primary, "reviews_to_keep": count, "other_faults": others},
        confirm_with_client=ctx.listing.verified,
    )


def _closed(ctx: _Context) -> Finding:
    fix = "Confirm the closure with the client, then mark the listing permanently closed on Google."
    signs = []
    if ctx.reviews:
        signs.append(f"last review {full_date(max(r.posted_at for r in ctx.reviews).date())}")
    if ctx.listing.holiday_hours:
        signs.append("holiday hours are set for a future date")
    if signs:
        fix += f" Check first, because the listing still looks active: {'; '.join(signs)}."
    return ctx.finding(
        IssueType.CLOSED_STILL_LISTED,
        field="status",
        current_value="still listed on Google",
        correct_value="location closed: mark permanently closed",
        suggested_fix=fix,
        method="The client record says this location is closed",
        evidence={"official_status": ctx.location.status, "signs_of_activity": signs},
        confirm_with_client=True,
    )


def _field_findings(ctx: _Context, as_of: date) -> list[Finding]:
    found = []
    for item in ctx.comparison:
        if not item.is_problem:
            continue
        issue = FIELD_ISSUES[item.field]
        if item.field == "holiday_hours" and item.verdict == "missing":
            issue = IssueType.MISSING_HOLIDAY_HOURS
        fix, confirm = _field_fix(item)
        found.append(
            ctx.finding(
                issue,
                field=item.field,
                current_value=item.listing_value or "not set",
                correct_value=item.official_value,
                suggested_fix=fix,
                method=f"Compared with the client record: {item.reason or 'not set'}",
                evidence={"verdict": item.verdict, "reason": item.reason},
                confirm_with_client=confirm,
            )
        )
    if not ctx.listing.verified:
        found.append(
            ctx.finding(
                IssueType.UNVERIFIED,
                field="verified",
                current_value="not verified",
                correct_value="verify listing",
                suggested_fix="Complete Google's verification. Until then, edits and replies may not show.",
                method="The listing's verified flag is false",
            )
        )
    if photos_are_stale(ctx.listing, as_of):
        found.append(_stale_photos(ctx, as_of))
    return found


def _field_fix(item: FieldComparison) -> tuple[str, bool]:
    """The suggested fix, and whether the client should confirm it first."""
    official = item.official_value
    match item.field:
        case "name":
            if "added:" in item.reason and "missing:" not in item.reason:
                extra = item.reason.removeprefix("added: ")
                return (
                    f"Change the name back to '{official}'. The extra words ({extra}) are not part of the"
                    " official name, and Google can suspend listings for keywords in names."
                    " Confirm with the client first in case they renamed it.",
                    True,
                )
            return f"Change the name to '{official}' ({item.reason}).", False
        case "address":
            return (
                f"Confirm the address with the client first ({item.reason}): the listing may be wrong, or the"
                f" location may have moved. If the client record is right, change it to '{official}'.",
                True,
            )
        case "phone":
            return (
                f"Change the phone number to {official}. Callers currently reach a different number.",
                False,
            )
        case "website":
            return f"Change the website to {official} ({item.reason}).", False
        case "hours":
            fix = f"Change the hours to {spoken_hours(official)}."
            if "closed" in item.listing_value:
                return (
                    f"{fix} Confirm with the client first: the listing shows a day off the record does not.",
                    True,
                )
            return fix, False
        case "holiday_hours":
            return f"Set special hours: {spoken_hours(official)} (from the client's calendar).", False
        case _:
            return f"Change the {item.field} to {official} ({item.reason}).", False


def _stale_photos(ctx: _Context, as_of: date) -> Finding:
    last = ctx.listing.last_photo_date
    limit = load_config("scoring")["max_photo_age_days"]
    age = f"{(as_of - last).days} days old" if last else "no photo date"
    return ctx.finding(
        IssueType.STALE_PHOTOS,
        field="last_photo_date",
        current_value=f"last photo {last}, {ctx.listing.photo_count} photos",
        correct_value="upload new photos",
        suggested_fix=f"Ask the client for new photos. The newest is {age}; the limit is {limit} days.",
        method=f"Days between the last photo and {full_date(as_of)}",
        evidence={"last_photo_date": str(last), "photo_count": ctx.listing.photo_count},
    )


def _closed_but_active(ctx: _Context) -> Advisory:
    last = max(review.posted_at for review in ctx.reviews).date()
    return Advisory(
        client_id=ctx.location.client_id,
        location_id=ctx.location.location_id,
        listing_id=ctx.listing.listing_id,
        topic="closed location still active",
        observation=f"The client record says closed, but reviews are still arriving (latest {full_date(last)}).",
        question="Is this location permanently closed, and since when?",
    )
