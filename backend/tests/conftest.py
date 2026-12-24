import os
import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# One database per test process, so test groups can run side by side.
TEST_DATABASE = f"localops_test_{os.getpid()}"
SERVER = "127.0.0.1:55432"
# Set before anything reads the settings. Tests can reach neither Claude, nor the source, nor your app data.
os.environ["DATABASE_URL"] = f"postgresql+psycopg://localops:localops@{SERVER}/{TEST_DATABASE}"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["SOURCE_DATABASE_URL"] = ""


@pytest.fixture(scope="session")
def database():
    """A separate database, built with the real migrations."""
    from alembic import command
    from alembic.config import Config

    from localops.db.session import get_engine
    from localops.settings import ROOT

    try:
        admin = psycopg.connect(
            f"postgresql://localops:localops@{SERVER}/postgres", autocommit=True, connect_timeout=3
        )
    except psycopg.OperationalError:
        pytest.skip("The local database is not running. Start it with: docker compose up -d db")
    with admin:
        admin.execute(f"CREATE DATABASE {TEST_DATABASE}")
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        yield
        get_engine().dispose()
        admin.execute(f"DROP DATABASE {TEST_DATABASE} WITH (FORCE)")


@pytest.fixture
def db(database):
    """An empty database for each test."""
    from sqlalchemy import text

    from localops.db.models import Base
    from localops.db.session import get_engine, session_scope

    names = ", ".join(str(table) for table in Base.metadata.sorted_tables)
    with get_engine().begin() as connection:
        connection.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    return session_scope


@pytest.fixture
def claude():
    """The scripted model that checks edits saved through the API."""
    from localops.api.ai import transport
    from localops.api.app import app
    from tests.world import SensibleModel

    model = SensibleModel()
    app.dependency_overrides[transport] = lambda: model
    yield model
    app.dependency_overrides.clear()


@pytest.fixture
def world(db, claude):
    """Two clients with a finished run each. The CSM and the viewer may only see T1."""
    from tests.people import add_people
    from tests.test_runs import go
    from tests.world import load_world

    load_world(db)
    go(db)
    go(db, client_id="T2")
    with db() as session:
        add_people(session)
    return db
