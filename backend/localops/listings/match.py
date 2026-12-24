"""Works out which official location each Google listing belongs to.

Listing IDs are never used: on Google they say nothing about the location.
"""

from collections import defaultdict
from datetime import date

from localops.domain.enums import MatchOutcome
from localops.domain.models import Listing, ListingMatch, Location
from localops.listings.compare import (
    compare_address,
    compare_all,
    compare_name,
    compare_phone,
    compare_website,
)
from localops.settings import load_config

SIGNALS = {
    "name": compare_name,
    "address": compare_address,
    "phone": compare_phone,
    "website": compare_website,
}


def match_listing(listing: Listing, locations: list[Location]) -> ListingMatch:
    rules = load_config("matching")
    signals = {
        location.location_id: [name for name, compare in SIGNALS.items() if not compare(listing, location).is_problem]
        for location in locations
    }
    ranked = sorted(locations, key=lambda loc: len(signals[loc.location_id]), reverse=True)
    if not ranked:
        return ListingMatch(
            listing_id=listing.listing_id, outcome=MatchOutcome.UNMATCHED, reason="No locations to compare"
        )
    best = ranked[0]
    agreeing = signals[best.location_id]
    rivals = [loc.location_id for loc in ranked[1:] if len(signals[loc.location_id]) > rules["rival_max_signals"]]
    disagreeing = [name for name in SIGNALS if name not in agreeing]
    base = {"listing_id": listing.listing_id, "agreeing": agreeing, "disagreeing": disagreeing}

    if len(agreeing) < rules["ambiguous_min_signals"]:
        reason = f"Best candidate {best.location_id} agrees on only {len(agreeing)} of {len(SIGNALS)} signals"
        return ListingMatch(**base, outcome=MatchOutcome.UNMATCHED, reason=reason)

    if len(agreeing) < rules["matched_min_signals"] or rivals:
        candidates = [best.location_id, *rivals]
        reason = f"{len(agreeing)} signals agree with {best.location_id}"
        if rivals:
            reason += f", but {', '.join(rivals)} also fits"
        return ListingMatch(
            **base,
            outcome=MatchOutcome.AMBIGUOUS,
            candidates=candidates,
            # The most likely location is kept so a person at the right client sees it.
            location_id=best.location_id,
            client_id=best.client_id,
            reason=reason,
        )

    return ListingMatch(
        **base,
        outcome=MatchOutcome.MATCHED,
        location_id=best.location_id,
        client_id=best.client_id,
        is_primary=True,
        candidates=[best.location_id],
        reason=f"{len(agreeing)} of {len(SIGNALS)} signals agree and no other location comes close",
    )


def match_all(
    listings: list[Listing], locations: list[Location], expected: dict[str, dict[date, str]] | None = None
) -> list[ListingMatch]:
    matches = {listing.listing_id: match_listing(listing, locations) for listing in listings}
    by_id = {listing.listing_id: listing for listing in listings}
    official = {location.location_id: location for location in locations}

    groups: dict[str, list[str]] = defaultdict(list)
    for match in matches.values():
        if match.outcome is MatchOutcome.MATCHED and match.location_id:
            groups[match.location_id].append(match.listing_id)

    for location_id, ids in groups.items():
        if len(ids) < 2:
            continue
        special = (expected or {}).get(location_id, {})

        def faults(listing_id: str, location_id: str = location_id, special: dict = special) -> tuple:
            """Fewest faults first, then newest photo. Verified status and review count are not proof."""
            listing = by_id[listing_id]
            wrong = sum(c.is_problem for c in compare_all(listing, official[location_id], special))
            newest = listing.last_photo_date or date.min
            return (wrong, -newest.toordinal(), -listing.photo_count)

        primary, *others = sorted(ids, key=faults)
        for listing_id in others:
            matches[listing_id] = matches[listing_id].model_copy(
                update={
                    "outcome": MatchOutcome.DUPLICATE_CANDIDATE,
                    "is_primary": False,
                    "reason": f"{location_id} already has {primary}, which matches the official record better",
                    "candidates": [primary],
                }
            )
    return [matches[listing.listing_id] for listing in listings]
