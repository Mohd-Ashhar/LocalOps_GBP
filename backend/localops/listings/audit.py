"""Turns matches and comparisons into findings a CSM can act on. No AI is involved."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from localops.domain.enums import IssueType, MatchOutcome
from localops.domain.hours import CLOSED_FOR_NOW
from localops.domain.models import (
    DAYS,
    Advisory,
    FieldComparison,
    Finding,
    FromGoogle,
    Listing,
    ListingMatch,
    ListingScore,
    Location,
    Review,
)
from localops.domain.wording import DAY_NAMES, full_date, spoken_hours
from localops.listings.compare import compare_all
from localops.listings.match import match_all, nearest_location
from localops.listings.normalize import is_readable_hours
from localops.listings.score import cap_score, photos_are_stale, score_listing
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
    google: FromGoogle | None = None,
) -> AuditResult:
    confirmed = google.confirmed if google else None
    result = AuditResult(matches=match_all(listings, locations, special_hours, confirmed))
    by_id = {listing.listing_id: listing for listing in listings}
    reviews_by_listing: dict[str, list[Review]] = defaultdict(list)
    for review in reviews:
        reviews_by_listing[review.listing_id].append(review)
    placed: dict[str, list[ListingMatch]] = defaultdict(list)
    for match in result.matches:
        if match.location_id:
            placed[match.location_id].append(match)
        elif locations:
            listing = by_id[match.listing_id]
            place = nearest_location(listing, locations)
            result.findings.append(_fits_nowhere(listing, place, match, len(reviews_by_listing[match.listing_id])))

    for location in locations:
        result.advisories.extend(_gaps_in_the_record(location))
        expected = special_hours.get(location.location_id, {})
        matches = placed.get(location.location_id, [])
        if not matches:
            if location.is_open and google and google.undecided:
                result.advisories.append(_not_linked_yet(location))
            elif location.is_open:
                result.findings.append(_missing_listing(location, live=google is not None))
            continue
        for match in matches:
            listing = by_id[match.listing_id]
            comparison = compare_all(listing, location, {} if location.is_closed else expected)
            context = _Context(listing, location, match, comparison, reviews_by_listing[listing.listing_id])
            found = _findings_for(context, as_of)
            result.scores.append(cap_score(score_listing(listing, location, comparison, as_of), found))
            changed = google.changed.get(match.listing_id, []) if google else []
            result.findings.extend(_ask_first(f) if f.field in changed else f for f in found)
            if location.is_closed and context.reviews:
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
    if ctx.location.is_closed:
        done = "CLOSED_TEMPORARILY" if ctx.location.status == CLOSED_FOR_NOW else "CLOSED_PERMANENTLY"
        return [] if ctx.listing.open_status == done else [_closed(ctx)]
    return _field_findings(ctx, as_of)


def _missing_listing(location: Location, live: bool) -> Finding:
    issue = IssueType.MISSING_LISTING
    fix = f"Create a Google listing for {location.name}, {location.address}, {location.phone}, then verify it."
    method = "No listing matched this open location on name, address, phone or website"
    if live:
        fix = f"Look for it on Google Maps first: another Google account may manage it. If it is not there: {fix}"
        method = "No profile in the connected Google account belongs to this open location"
    return Finding(
        client_id=location.client_id,
        location_id=location.location_id,
        listing_id=None,
        issue_type=issue,
        field="listing",
        severity=load_config("scoring")["severity"][issue],
        current_value="no listing found",
        correct_value=f"create and verify listing for {location.location_id}: {location.name}",
        suggested_fix=fix,
        method=method,
        evidence={"official_name": location.name, "official_address": location.address},
        confirm_with_client=live,
    )


def _fits_nowhere(listing: Listing, nearest: Location, match: ListingMatch, reviews: int) -> Finding:
    """Every listing gets an answer. The nearest location only decides which client's team sees this one."""
    issue = IssueType.UNCERTAIN_MATCH
    fix = (
        "Needs review: this listing fits no location in the client record. Find out who made it. If it belongs to a"
        " branch that is missing from the record, add the branch. If not, ask Google to remove the listing."
    )
    if reviews:
        fix += f" Its {reviews} reviews get no reply from us until then."
    return Finding(
        client_id=nearest.client_id,
        location_id=nearest.location_id,
        listing_id=listing.listing_id,
        issue_type=issue,
        field="listing",
        severity=load_config("scoring")["severity"][issue],
        current_value=f"{listing.name}, {listing.address}",
        correct_value="needs review: fits no official location",
        suggested_fix=fix,
        method=match.reason,
        evidence={"fits_no_location": True, "nearest": nearest.location_id, "reviews_without_a_reply": reviews},
        confirm_with_client=True,
    )


def _gaps_in_the_record(location: Location) -> list[Advisory]:
    """What the client has to tell us before a listing can be judged. We never fill it in ourselves."""
    ours = {"client_id": location.client_id, "location_id": location.location_id}
    found = []
    if not (location.is_open or location.is_closed):
        found.append(
            Advisory(
                **ours,
                topic="unclear status",
                observation=f"{location.name} is {location.status_words} in the client record. It gets no posts.",
                question="Is this location open, closed for now, or closed for good?",
            )
        )
    fields = ("phone", "website", "hours", "categories")
    missing = [name for name in fields if not getattr(location, name)]
    unreadable = [DAY_NAMES[day] for day in DAYS if not is_readable_hours(location.hours.get(day, "closed"))]
    if unreadable:
        missing.append(f"readable hours for {', '.join(unreadable)}")
    if missing and not location.is_closed:
        found.append(
            Advisory(
                **ours,
                topic="incomplete client record",
                observation=f"The client record of {location.name} does not give: {', '.join(missing)}.",
                question="Can you send us these details? Until then we cannot check them on Google.",
            )
        )
    return found


def _not_linked_yet(location: Location) -> Advisory:
    return Advisory(
        client_id=location.client_id,
        location_id=location.location_id,
        topic="Google profile not linked",
        observation=f"No Google profile is linked to {location.name}, and some profiles still wait for a decision.",
        question="Does one of the waiting profiles belong to this location?",
    )


def _ask_first(finding: Finding) -> Finding:
    """Google's own changes may be right, and its policy does not let us undo them without asking."""
    note = "Google changed this itself. Ask the client which value is right before changing it back."
    return finding.model_copy(
        update={
            "suggested_fix": f"{note} {finding.suggested_fix}",
            "evidence": finding.evidence | {"changed_by_google": True},
            "confirm_with_client": True,
        }
    )


def _uncertain(ctx: _Context) -> Finding:
    options, differs = ", ".join(ctx.match.candidates), ctx.match.disagreeing
    return ctx.finding(
        IssueType.UNCERTAIN_MATCH,
        field="listing",
        current_value=f"{ctx.listing.name}, {ctx.listing.address}",
        correct_value=f"needs review: could belong to {options}",
        suggested_fix="Needs review: confirm which location this listing belongs to before changing anything."
        + (f" It differs from {ctx.location.location_id} in: {', '.join(differs)}." if differs else ""),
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
    how = "temporarily" if ctx.location.status == CLOSED_FOR_NOW else "permanently"
    fix = f"Confirm the closure with the client, then mark the listing {how} closed on Google."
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
        correct_value=f"location {ctx.location.status_words}: mark {how} closed",
        suggested_fix=fix,
        method=f"The client record says this location is {ctx.location.status_words}",
        evidence={"official_status": ctx.location.status, "signs_of_activity": signs},
        confirm_with_client=True,
    )


def _shown_as_closed(ctx: _Context) -> Finding:
    shown = ctx.listing.open_status.replace("_", " ").lower()
    return ctx.finding(
        IssueType.SHOWN_AS_CLOSED,
        field="status",
        current_value=shown,
        correct_value="open",
        suggested_fix="Confirm with the client that this location is open, then mark it as open on Google.",
        method=f"The client record says this location is open, and Google shows it as {shown}",
        evidence={"official_status": ctx.location.status, "google_status": ctx.listing.open_status},
        confirm_with_client=True,
    )


def _field_findings(ctx: _Context, as_of: date) -> list[Finding]:
    found = [_shown_as_closed(ctx)] if (ctx.listing.open_status or "").startswith("CLOSED") else []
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
        observation=f"The client record says {ctx.location.status_words},"
        f" but reviews are still arriving (latest {full_date(last)}).",
        question="Is this location permanently closed, and since when?",
    )
