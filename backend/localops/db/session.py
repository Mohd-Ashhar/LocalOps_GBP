from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from localops.settings import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url.get_secret_value(), pool_pre_ping=True, pool_size=10)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commits on success, rolls back on any error."""
    with sessionmaker(get_engine(), expire_on_commit=False)() as session, session.begin():
        yield session
