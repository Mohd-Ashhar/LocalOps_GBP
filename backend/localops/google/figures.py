"""How a client's profiles perform on Google. The database does the sums, and a missing figure is never a zero."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from localops import clock
from localops.db.models import GoogleLocation, GoogleMetric
from localops.domain.enums import Mapping
from localops.google.client import Google
from localops.google.translate import to_figures
from localops.settings import load_config

DAYS = 28  # four whole weeks, so that both periods have the same weekdays
# What Google counts apart is added up here. Google has no figure for "profile views"; impressions come closest.
FIGURES = {
    "impressions": [
        *("BUSINESS_IMPRESSIONS_DESKTOP_MAPS", "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH"),
        *("BUSINESS_IMPRESSIONS_MOBILE_MAPS", "BUSINESS_IMPRESSIONS_MOBILE_SEARCH"),
    ],
    "website_clicks": ["WEBSITE_CLICKS"],
    "calls": ["CALL_CLICKS"],
    "directions": ["BUSINESS_DIRECTION_REQUESTS"],
    "messages": ["BUSINESS_CONVERSATIONS"],
    "bookings": ["BUSINESS_BOOKINGS"],
}


@dataclass(frozen=True)
class Figure:
    value: int | None  # None: Google has no figure
    days: int  # of the 28, the days that Google has a figure for
    before: int | None  # the 28 days before, only when both periods are complete


@dataclass(frozen=True)
class Performance:
    until: date | None  # the last day with any figure. Google's figures come some days late
    locations: dict[str, dict[str, Figure]]  # every location with a confirmed profile, by location ID


def read_figures(api: Google, row: GoogleLocation) -> list[dict[str, Any]]:
    last = clock.today() - timedelta(days=1)
    first = last - timedelta(days=load_config("google")["read_figures_for_days"] - 1)
    return to_figures(api.metrics(row.name, first, last))


def save_figures(session: Session, row: GoogleLocation, found: list[dict[str, Any]]) -> dict[str, int]:
    if found:
        rows = [figure | {"google_location_id": row.id, "synced_at": clock.now()} for figure in found]
        statement = insert(GoogleMetric).values(rows)
        fresh = {name: statement.excluded[name] for name in ("value", "synced_at")}
        keys = ["google_location_id", "day", "metric"]
        session.execute(statement.on_conflict_do_update(index_elements=keys, set_=fresh))
    return {"figures": len(found)}


def performance(session: Session, client_id: str) -> Performance:
    """The figures of each location for the 28 days up to the last day that Google has reported.

    A day counts only when every part of a figure is there: all four kinds of impressions, and every profile when a
    location has two. A total that quietly leaves one of them out would look like a loss.
    """
    mine = (GoogleLocation.client_id == client_id, GoogleLocation.mapping == Mapping.CONFIRMED)
    of_mine = select(GoogleLocation.id).where(*mine)
    until = session.scalar(select(func.max(GoogleMetric.day)).where(GoogleMetric.google_location_id.in_(of_mine)))
    known = session.scalars(select(GoogleLocation.location_id).where(*mine).distinct().order_by("location_id")).all()
    if until is None:
        return Performance(None, {location_id: _figures({}) for location_id in known})
    parts = {metric: figure for figure, metrics in FIGURES.items() for metric in metrics}
    size = {figure: len(metrics) for figure, metrics in FIGURES.items()}
    figure = case(parts, value=GoogleMetric.metric).label("figure")
    middle, start = until - timedelta(days=DAYS), until - timedelta(days=2 * DAYS)
    profiles = (
        select(GoogleLocation.location_id, func.count().label("count"))
        .where(*mine)
        .group_by(GoogleLocation.location_id)
        .subquery()
    )
    whole_days = (
        select(
            GoogleLocation.location_id,
            figure,
            (GoogleMetric.day > middle).label("recent"),
            func.sum(GoogleMetric.value).label("value"),
        )
        .join(GoogleMetric, GoogleMetric.google_location_id == GoogleLocation.id)
        .join(profiles, profiles.c.location_id == GoogleLocation.location_id)
        .where(*mine, GoogleMetric.day > start, GoogleMetric.day <= until, GoogleMetric.metric.in_(parts))
        .group_by(GoogleLocation.location_id, figure, GoogleMetric.day, profiles.c.count)
        .having(func.count() == case(size, value=figure) * profiles.c.count)
        .subquery()
    )
    columns = whole_days.c
    rows = session.execute(
        select(columns.location_id, columns.figure, columns.recent, func.sum(columns.value), func.count()).group_by(
            columns.location_id, columns.figure, columns.recent
        )
    )
    sums: dict[str, dict[tuple[str, bool], tuple[int, int]]] = defaultdict(dict)
    for location_id, name, recent, value, days in rows:
        sums[location_id][name, recent] = int(value), days
    return Performance(until, {location_id: _figures(sums[location_id]) for location_id in known})


def _figures(found: dict[tuple[str, bool], tuple[int, int]]) -> dict[str, Figure]:
    figures = {}
    for name in FIGURES:
        value, days = found.get((name, True), (None, 0))
        before, days_before = found.get((name, False), (None, 0))
        figures[name] = Figure(value, days, before if days == days_before == DAYS else None)
    return figures
