"""A complete LocalOps for the browser tests: invented clients, a scripted model and a throwaway database.

It never reads your app data, the source database or your API key. Playwright starts and stops it.
By hand, from the repository root: PYTHONPATH=backend uv run python -m tests.browser_server
"""

import os
import threading

import psycopg

NAME = "localops_browser"
SERVER = "127.0.0.1:55432"
PORT = int(os.environ.get("BROWSER_API_PORT", "8100"))
PASSWORD = "browser-test-only"  # noqa: S105  (this database exists only while the tests run)
os.environ["DATABASE_URL"] = f"postgresql+psycopg://localops:localops@{SERVER}/{NAME}"
os.environ["ANTHROPIC_API_KEY"] = "not-a-real-key"
os.environ["SOURCE_DATABASE_URL"] = ""
os.environ["ALLOWED_ORIGINS"] = '["http://localhost:3100"]'


def add_people(session) -> None:
    from localops.api.accounts import hasher
    from localops.db.models import User, UserClient

    for role, clients in {"admin": [], "csm": ["T1", "T2"], "viewer": ["T1"]}.items():
        user = User(email=f"{role}@example.test", name=f"Test {role}", role=role, password_hash=hasher.hash(PASSWORD))
        session.add(user)
        session.flush()
        session.add_all(UserClient(user_id=user.id, client_id=client) for client in clients)


def main() -> None:
    import uvicorn
    from alembic import command
    from alembic.config import Config

    from localops.api.ai import transport
    from localops.api.app import app
    from localops.db.session import session_scope
    from localops.domain.enums import Part
    from localops.settings import ROOT
    from localops.workflows.runner import claim, create_run, execute, work_forever
    from tests.factories import AS_OF
    from tests.world import SensibleModel, load_world

    with psycopg.connect(f"postgresql://localops:localops@{SERVER}/postgres", autocommit=True) as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {NAME}")
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

    load_world(session_scope)
    model = SensibleModel()
    model.objections = {"never feel a thing": "medical"}
    model.no_answer_for = "written in a storm"
    app.dependency_overrides[transport] = lambda: model
    for client in ("T1", "T2"):
        with session_scope() as session:
            mine = claim(create_run(session, client, AS_OF, [part.value for part in Part]))
        execute(mine, model)
    with session_scope() as session:
        add_people(session)
    threading.Thread(target=work_forever, args=(model, 0.2), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
