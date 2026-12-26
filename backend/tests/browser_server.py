"""A complete LocalOps for the browser tests: invented clients, a scripted model and a throwaway database.

It never reads your app data, the source database or your API key. Playwright starts and stops it.
By hand, from the repository root: PYTHONPATH=backend uv run python -m tests.browser_server
"""

import os
import threading

import psycopg

NAME = "localops_browser"
SERVER = "127.0.0.1:55432"
PORT = int(os.environ.get("BROWSER_API_PORT", "8110"))
PASSWORD = "browser-test-only"  # noqa: S105  (this database exists only while the tests run)
os.environ["DATABASE_URL"] = f"postgresql+psycopg://localops:localops@{SERVER}/{NAME}"
os.environ["ANTHROPIC_API_KEY"] = "not-a-real-key"
os.environ["SOURCE_DATABASE_URL"] = ""
os.environ["ALERT_TO"], os.environ["RESEND_API_KEY"] = "team@example.test", ""  # shown, and nothing here sends it
os.environ["ALLOWED_ORIGINS"] = '["http://localhost:3100"]'
GOOGLE_PORT = PORT + 1
os.environ["GOOGLE_MODE"] = "mock"
os.environ["GOOGLE_CLIENT_ID"], os.environ["GOOGLE_CLIENT_SECRET"] = "mock-client", "mock-secret"
os.environ["GOOGLE_TOKEN_KEY"] = "browser-test-only-browser-test-only-0000000="  # noqa: S105
os.environ["GOOGLE_REDIRECT_URL"] = "http://localhost:3100/api/v1/google/callback"
MCP_PORT = PORT + 2
os.environ["WEB_URL"], os.environ["MCP_URL"] = "http://localhost:3100", f"http://127.0.0.1:{MCP_PORT}/mcp"
os.environ["GOOGLE_MOCK_URL"] = os.environ["GOOGLE_MOCK_BROWSER_URL"] = f"http://127.0.0.1:{GOOGLE_PORT}"


PEOPLE = [  # one test changes the password of "leaver", so no other test signs in with it
    ("admin", "admin", []),
    ("csm", "csm", ["T1", "T2"]),
    ("viewer", "viewer", ["T1"]),
    ("leaver", "viewer", ["T1"]),
]


def add_people(session) -> None:
    from localops.api.accounts import hasher
    from localops.db.models import User, UserClient

    for name, role, clients in PEOPLE:
        user = User(email=f"{name}@example.test", name=f"Test {name}", role=role, password_hash=hasher.hash(PASSWORD))
        session.add(user)
        session.flush()
        session.add_all(UserClient(user_id=user.id, client_id=client) for client in clients)


def interrupt_an_edit(session) -> None:
    """An edit whose check never finished, as when the server stops in the middle of it."""
    from sqlalchemy import select

    from localops.approvals.queue import current_version
    from localops.db.models import User, WorkItem, WorkItemEvent, WorkItemVersion

    item = session.scalars(select(WorkItem).where(WorkItem.client_id == "T2", WorkItem.type == "post").limit(1)).one()
    now, person = current_version(session, item), session.scalars(select(User).where(User.role == "csm")).one()
    item.current_version += 1
    session.add(
        WorkItemVersion(
            work_item_id=item.id, version_no=item.current_version, payload=now.payload, created_by=person.id
        )
    )
    session.add(
        WorkItemEvent(
            work_item_id=item.id,
            action="edit",
            from_status=item.status,
            to_status=item.status,
            from_version=now.version_no,
            to_version=item.current_version,
            user_id=person.id,
        )
    )


def add_evaluations(session_scope) -> None:
    """Two invented results: the first contact, with a fake marked as safe, and a later run that finds it."""
    from localops.domain.enums import Decision
    from localops.evaluation.metrics import Scored, classification_metrics, review_gates
    from localops.evaluation.suites import Report, save_report
    from localops.settings import load_config

    examples = [
        ("X-1", Decision.ESCALATE_NOW, "The shelf fell on my foot."),
        ("X-2", Decision.FLAG_FAKE, "Best prices at my own shop, call me."),
        ("X-3", Decision.NEEDS_HUMAN, "Why was I charged twice?"),
        ("X-4", Decision.AUTO_APPROVE, "Lovely bread."),
    ]
    for missed in ("X-2", None):
        results = [
            Scored(name, right, Decision.AUTO_APPROVE if name == missed else right, detail={"text": text})
            for name, right, text in examples
        ]
        metrics = classification_metrics(results)
        gates = review_gates(metrics, load_config("evaluation")["reviews"], "challenge")
        with session_scope() as session:
            save_report(session, Report("challenge", "invented", metrics, gates, results, label_version="invented"))


def main() -> None:
    import uvicorn
    from alembic import command
    from alembic.config import Config

    from localops.api.ai import transport
    from localops.api.app import app
    from localops.db.session import session_scope
    from localops.domain.enums import Part
    from localops.google import publish
    from localops.ingest.own_client import read_client_file
    from localops.ingest.snapshot import save_snapshot
    from localops.mcp.server import http_app
    from localops.settings import ROOT, load_config
    from localops.workflows.runner import claim, create_run, execute, work_forever
    from mock_google.__main__ import app as google_app
    from mock_google.demo import demo_world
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
            mine = claim(create_run(session, client, AS_OF, [part.value for part in Part if part != Part.GOOGLE]))
        execute(mine, model)
    with session_scope() as session:
        demo = ROOT / "backend" / "mock_google" / "demo_client.yaml"
        save_snapshot(session, read_client_file(demo), is_local=True)
        add_people(session)
        interrupt_an_edit(session)
    add_evaluations(session_scope)
    # Nobody wants to wait a minute here. The threads read this, so it is set before they start.
    load_config("google")["publishing"]["see_result_after_minutes"] = [0.02]
    threading.Thread(target=work_forever, args=(model, 0.2), daemon=True).start()
    threading.Thread(target=publish.work_forever, args=(0.2,), daemon=True).start()
    google = uvicorn.Server(uvicorn.Config(google_app(demo_world()), port=GOOGLE_PORT, log_level="warning"))
    assistants = uvicorn.Server(uvicorn.Config(http_app(), port=MCP_PORT, log_level="warning"))
    for server in (google, assistants):
        threading.Thread(target=server.run, daemon=True).start()
    # Without "lifespan" there is no line for every request.
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning", lifespan="off")


if __name__ == "__main__":
    main()
