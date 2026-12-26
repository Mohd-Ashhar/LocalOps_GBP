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
from localops.listings.normalize import website_key, words
from localops.settings import load_config

SIGNALS = {
    "name": compare_name,
    "address": compare_address,
    "phone": compare_phone,
    "website": compare_website,
}


def signals_of(listing: Listing, location: Location) -> dict[str, bool]:
    """Which identifying details agree. What the client record does not say cannot agree or disagree."""
    return {
        name: not compare(listing, location).is_problem
        for name, compare in SIGNALS.items()
        if getattr(location, name)
    }


def match_listing(listing: Listing, locations: list[Location]) -> ListingMatch:
    rules = load_config("matching")
    compared = {location.location_id: signals_of(listing, location) for location in locations}
    signals = {key: [name for name, agrees in found.items() if agrees] for key, found in compared.items()}
    ranked = sorted(locations, key=lambda loc: len(signals[loc.location_id]), reverse=True)
    if not ranked:
        return ListingMatch(
            listing_id=listing.listing_id, outcome=MatchOutcome.UNMATCHED, reason="No locations to compare"
        )
    best = ranked[0]
    agreeing = signals[best.location_id]
    # All branches may share one name or one website. Another branch is only a rival if it agrees on something
    # that the best one does not, or if nothing tells the two apart.
    rivals = [
        loc.location_id
        for loc in ranked[1:]
        if len(signals[loc.location_id]) > rules["rival_max_signals"]
        and not set(signals[loc.location_id]) < set(agreeing)
    ]
    disagreeing = [name for name, agrees in compared[best.location_id].items() if not agrees]
    total = len(compared[best.location_id])
    base = {"listing_id": listing.listing_id, "agreeing": agreeing, "disagreeing": disagreeing}

    if len(agreeing) < rules["ambiguous_min_signals"]:
        reason = f"Best candidate {best.location_id} agrees on only {len(agreeing)} of {total} signals"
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
        reason=f"{len(agreeing)} of {total} signals agree and no other location comes close",
    )


def nearest_location(listing: Listing, locations: list[Location]) -> Location:
    """For a listing that fits no location: the client it most likely belongs to, by website, then by name."""
    host, name = website_key(listing.website)[0], set(words(listing.name))

    def likeness(location: Location) -> tuple[bool, int, int]:
        same_site = bool(host) and host == website_key(location.website)[0]
        return same_site, len(name & set(words(location.name))), sum(signals_of(listing, location).values())

    return max(locations, key=likeness)  # the first one, when nothing tells them apart


def as_confirmed(listing: Listing, location: Location) -> ListingMatch:
    """A person said which location this is, so the details only show how well it fits."""
    signals = signals_of(listing, location)
    agreeing = [name for name, agrees in signals.items() if agrees]
    return ListingMatch(
        listing_id=listing.listing_id,
        outcome=MatchOutcome.MATCHED,
        location_id=location.location_id,
        client_id=location.client_id,
        is_primary=True,
        agreeing=agreeing,
        disagreeing=[name for name, agrees in signals.items() if not agrees],
        candidates=[location.location_id],
        reason=f"Confirmed by a person. {len(agreeing)} of {len(signals)} details agree",
    )


def match_all(
    listings: list[Listing],
    locations: list[Location],
    expected: dict[str, dict[date, str]] | None = None,
    confirmed: dict[str, str] | None = None,
) -> list[ListingMatch]:
    """`confirmed` holds what a person has decided. Code matches only the rest."""
    by_id = {listing.listing_id: listing for listing in listings}
    official = {location.location_id: location for location in locations}
    decided = confirmed or {}
    matches = {
        key: as_confirmed(listing, official[decided[key]]) if key in decided else match_listing(listing, locations)
        for key, listing in by_id.items()
    }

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
