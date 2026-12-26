"""Weekly summary per location. Every number and sentence comes from code."""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any

from localops.domain.enums import Decision, Theme
from localops.domain.models import Location, Review
from localops.reviews.classify import Analysis
from localops.settings import INDIA

MIN_FOR_TREND = 5  # with fewer, one angry customer is enough to turn the trend
MIN_CHANGE = 0.3


def _local_day(moment: datetime) -> date:
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(INDIA).date()


def _average(reviews: list[Review]) -> float | None:
    return round(sum(r.rating for r in reviews) / len(reviews), 2) if reviews else None


def _trend(recent: list[Review], earlier: list[Review]) -> str:
    """Compares 28 days with the 28 before. One week holds too few reviews to show a trend."""
    if len(recent) < MIN_FOR_TREND or len(earlier) < MIN_FOR_TREND:
        return "not enough reviews"
    change = sum(r.rating for r in recent) / len(recent) - sum(r.rating for r in earlier) / len(earlier)
    if change >= MIN_CHANGE:
        return "up"
    return "down" if change <= -MIN_CHANGE else "steady"


def summarise(
    location: Location, reviews: list[Review], analyses: dict[str, Analysis], as_of: date
) -> dict[str, Any]:
    """`week` is the 7 days before as_of. Themes use 28 days and leave out reviews flagged as fake."""

    def between(start: date, end: date) -> list[Review]:
        return [r for r in reviews if start <= _local_day(r.posted_at) <= end]

    week_start, week_end = as_of - timedelta(days=7), as_of - timedelta(days=1)
    week = between(week_start, week_end)
    recent = between(as_of - timedelta(days=28), week_end)
    earlier = between(as_of - timedelta(days=56), as_of - timedelta(days=29))
    genuine = [
        analyses[r.review_id]
        for r in recent
        if r.review_id in analyses and analyses[r.review_id].decision is not Decision.FLAG_FAKE
    ]
    themes = Counter(a.primary_theme.value for a in genuine if a.primary_theme is not Theme.NO_TEXT)
    # Ties are broken alphabetically, so the same data always gives the same answer.
    top = sorted(themes.items(), key=lambda item: (-item[1], item[0]))[:3]
    trend = _trend(recent, earlier)
    row: dict[str, Any] = {
        "location_id": location.location_id,
        "week_start": week_start,
        "week_end": week_end,
        "reviews_this_week": len(week),
        "avg_rating_this_week": _average(week),
        "reviews_last_28_days": len(recent),
        "avg_rating_last_28_days": _average(recent),
        "reviews_prior_28_days": len(earlier),
        "avg_rating_prior_28_days": _average(earlier),
        "rating_trend": trend,
    }
    for position in range(3):
        name, count = top[position] if position < len(top) else (None, None)
        row[f"theme_{position + 1}"] = name
        row[f"theme_{position + 1}_count"] = count
    urgent = sum(
        1 for r in week if r.review_id in analyses and analyses[r.review_id].decision is Decision.ESCALATE_NOW
    )
    fakes = sum(1 for r in recent if r.review_id in analyses and analyses[r.review_id].decision is Decision.FLAG_FAKE)
    row["summary"] = _sentence(row, top, urgent, fakes, bool(reviews))
    return row


def _sentence(row: dict[str, Any], top: list[tuple[str, int]], urgent: int, fakes: int, has_reviews: bool) -> str:
    if not has_reviews:
        return "No reviews. This location has no Google listing, or nobody has reviewed it yet."
    count = row["reviews_this_week"]
    parts = [
        f"{count} new review{'s' if count != 1 else ''} this week, averaging {row['avg_rating_this_week']}"
        if count
        else "No new reviews this week"
    ]
    now, before, trend = row["avg_rating_last_28_days"], row["avg_rating_prior_28_days"], row["rating_trend"]
    if trend == "not enough reviews":
        parts.append("Too few reviews in the last 56 days to call a rating trend")
    else:
        parts.append(f"The 28-day rating is {trend}: {now}, against {before} before")
    if top:
        listed = ", ".join(f"{name.replace('_', ' ')} ({n})" for name, n in top)
        parts.append(f"Top themes over 28 days: {listed}")
    if fakes:
        parts.append(
            f"{fakes} suspected fake{'s' if fakes != 1 else ''} left out of the themes, but still in the rating"
        )
    if urgent:
        parts.append(f"{urgent} review{'s need' if urgent != 1 else ' needs'} urgent attention")
    return ". ".join(parts) + "."
