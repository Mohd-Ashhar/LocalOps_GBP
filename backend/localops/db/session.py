from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from localops.settings import get_settings


@lru_cache
def get_engine() -> Engine:
    # hide_parameters keeps review text and names out of error messages, and so out of the logs.
    url = get_settings().database_url.get_secret_value()
    return create_engine(url, pool_pre_ping=True, pool_size=10, hide_parameters=True)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commits on success, rolls back on any error."""
    with sessionmaker(get_engine(), expire_on_commit=False)() as session, session.begin():
        yield session
