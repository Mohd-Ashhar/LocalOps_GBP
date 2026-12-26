"""The time, in one place, so that a test can wait a day in no time."""

from datetime import UTC, date, datetime

from localops.settings import INDIA


def now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    """The day it is at the locations, which are all in India."""
    return now().astimezone(INDIA).date()
