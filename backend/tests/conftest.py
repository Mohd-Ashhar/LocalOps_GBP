import os
import sys
from datetime import UTC, datetime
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
os.environ["GOOGLE_MODE"] = "off"
os.environ["ALERT_TO"] = os.environ["RESEND_API_KEY"] = ""  # no test sends an email
for name in ("CLIENT_ID", "CLIENT_SECRET", "TOKEN_KEY"):
    os.environ[f"GOOGLE_{name}"] = ""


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
        # Test data need not survive a power cut, so nothing waits for the disk.
        admin.execute(f"ALTER DATABASE {TEST_DATABASE} SET synchronous_commit TO off")
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        yield
        get_engine().dispose()
        admin.execute(f"DROP DATABASE {TEST_DATABASE} WITH (FORCE)")


def _empty_the_database() -> None:
    """Deletes the rows of the tables that have any. TRUNCATE would write new files for every table and index."""
    from sqlalchemy import text

    from localops.db.models import Base
    from localops.db.session import get_engine

    tables = " UNION ALL ".join(
        f"SELECT '{table}' WHERE EXISTS (SELECT FROM {table})" for table in Base.metadata.sorted_tables
    )
    with get_engine().begin() as connection:
        connection.execute(text("SET LOCAL session_replication_role = replica"))  # in any order, and history as well
        for table in connection.scalars(text(tables)).all():
            connection.execute(text(f"DELETE FROM {table}"))
        connection.execute(
            text(
                """SELECT setval(format('%I.%I', schemaname, sequencename)::regclass, start_value, false)
                FROM pg_sequences WHERE last_value IS NOT NULL"""
            )
        )


@pytest.fixture
def db(database):
    """An empty database for each test."""
    from localops.db.session import session_scope

    _empty_the_database()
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
def ai_key(monkeypatch):
    """Runs that need AI may be started. Nothing carries them out here, so nothing is ever sent."""
    monkeypatch.setattr("localops.api.routes.operations.ai_is_ready", lambda: True)


@pytest.fixture
def google_is_mocked(monkeypatch):
    """Everything for Google goes to the mock, and nobody really waits. Returns the waiting times asked for."""
    from localops.settings import get_settings

    waited: list[float] = []
    monkeypatch.setattr(get_settings(), "google_mode", "mock")
    monkeypatch.setattr("localops.google.client.sleep", waited.append)
    return waited


@pytest.fixture
def google(google_is_mocked, monkeypatch):
    """The mock Google with one bakery, and a server that knows how to reach it."""
    from cryptography.fernet import Fernet
    from pydantic import SecretStr

    from localops.settings import get_settings
    from tests.google_world import mock_google, web

    google, _ = mock_google()
    monkeypatch.setattr(get_settings(), "google_client_id", google.client_id)
    monkeypatch.setattr(get_settings(), "google_client_secret", SecretStr(google.client_secret))
    monkeypatch.setattr(get_settings(), "google_token_key", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr("localops.google.client.new_http", lambda: web(google))
    return google


@pytest.fixture
def connected(db, claude, google):
    """The example world, with client T1 connected to the mock Google. Nothing has been read from it yet."""
    from tests.google_world import connect
    from tests.people import add_people, sign_in
    from tests.world import load_world

    load_world(db)
    with db() as session:
        add_people(session)
    assert connect(sign_in("admin"), google).endswith("=connected")
    return db


@pytest.fixture
def later(monkeypatch):
    """The publisher's clock. It starts at 11:30 in India on the first day of the example offer."""
    from tests.google_world import Clock

    clock = Clock(datetime(2026, 12, 28, 6, tzinfo=UTC))
    monkeypatch.setattr("localops.clock.now", clock)
    return clock


@pytest.fixture(scope="session")
def finished_world(database):
    """Every row of the example world. It is built once, because copying it back is much faster."""
    from localops.db.models import Base
    from localops.db.session import get_engine, session_scope
    from tests.people import add_people
    from tests.test_runs import go
    from tests.world import load_world

    _empty_the_database()
    load_world(session_scope)
    go(session_scope)
    go(session_scope, client_id="T2")
    with session_scope() as session:
        add_people(session)
    with get_engine().begin() as connection:
        cursor = connection.connection.cursor()
        rows = {}
        for table in Base.metadata.sorted_tables:
            with cursor.copy(f"COPY {table} TO STDOUT (FORMAT binary)") as copy:
                rows[table] = b"".join(copy)
    return rows


@pytest.fixture
def world(db, claude, finished_world):
    """Two clients with a finished run each. The CSM and the viewer may only see T1."""
    from localops.db.session import get_engine

    with get_engine().begin() as connection:
        cursor = connection.connection.cursor()
        cursor.execute("SET LOCAL session_replication_role = replica")  # the rows can go back in any order
        for table, rows in finished_world.items():
            with cursor.copy(f"COPY {table} FROM STDIN (FORMAT binary)") as copy:
                copy.write(rows)
            for key in (column.name for column in table.primary_key if column.identity):
                sequence = f"pg_get_serial_sequence('{table}', '{key}')"
                cursor.execute(f"SELECT setval({sequence}, max({key})) FROM {table}")
    return db
