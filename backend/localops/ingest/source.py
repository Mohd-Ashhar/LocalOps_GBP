"""Reads the Passionfruit database. SELECT only, inside a read-only transaction."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row

from localops.settings import get_settings

# Columns are listed so an unexpected schema change fails loudly.
QUERIES: dict[str, str] = {
    "clients": """SELECT client_id, client_name, brand_voice, never_say, escalation_contact
                  FROM t5_gmb.clients ORDER BY client_id""",
    "locations": """SELECT location_id, client_id, name, address, phone, hours, categories, website, status
                    FROM t5_gmb.locations_truth ORDER BY location_id""",
    "listings": """SELECT listing_id, name, address, phone, hours, holiday_hours, categories, website,
                          photo_count, last_photo_date, verified
                   FROM t5_gmb.gbp_listings ORDER BY listing_id""",
    "reviews": """SELECT review_id, listing_id, rating, coalesce(text, '') AS text, author, posted_at, replied
                  FROM t5_gmb.reviews ORDER BY review_id""",
    "offers": """SELECT offer_id, client_id, location_ids, title, details, start_date, end_date
                 FROM t5_gmb.offers_calendar ORDER BY offer_id""",
}

LABEL_QUERIES: dict[str, str] = {
    "listing_issues": """SELECT coalesce(listing_id, location_id) AS item_id, listing_id, location_id,
                                issue_type, field, correct_value, severity
                         FROM train_labels.t5_listing_issues""",
    "reviews": """SELECT review_id AS item_id, decision, is_fake, theme FROM train_labels.t5_review_labels""",
}


@contextmanager
def source_connection() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    url = get_settings().source_database_url
    if url is None:
        raise RuntimeError("SOURCE_DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    with psycopg.connect(
        url.get_secret_value(),
        row_factory=dict_row,
        connect_timeout=20,
        options="-c default_transaction_read_only=on -c statement_timeout=60000",
    ) as connection:
        connection.read_only = True
        yield connection


def fetch(queries: dict[str, str]) -> dict[str, list[dict[str, Any]]]:
    with source_connection() as connection:
        return {name: connection.execute(sql).fetchall() for name, sql in queries.items()}
