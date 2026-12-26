"""People who sign in to the API in tests, and what they do there."""

from contextlib import contextmanager

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from localops.api.app import app
from localops.db.models import User, UserClient, WorkItem

PASSWORD = "correct horse battery"
ORIGIN = {"Origin": "http://localhost:3000"}
# A weak hash, because tests sign in hundreds of times. The browser tests use the real one, which takes 64 MB each.
_HASH = PasswordHasher(time_cost=1, memory_cost=64, parallelism=1).hash(PASSWORD)


def add_people(session, clients: tuple[str, ...] = ("T1",)) -> None:
    """An admin, and a CSM and a viewer who may only see the given clients."""
    for role in ("admin", "csm", "viewer"):
        user = User(email=f"{role}@example.test", name=role.title(), role=role, password_hash=_HASH)
        session.add(user)
        session.flush()
        if role != "admin":
            session.add_all(UserClient(user_id=user.id, client_id=client) for client in clients)


def browser(address: str = "192.0.2.1") -> TestClient:
    """A browser nobody has signed in with yet, at this network address."""
    return TestClient(app, base_url="http://localhost", headers=ORIGIN, client=(address, 50000))


def attempt(client: TestClient, email: str, password: str = "nope") -> int:
    return client.post("/api/v1/auth/login", json={"email": email, "password": password}).status_code


def sign_in(role: str, client: TestClient | None = None) -> TestClient:
    client = client or browser()
    assert attempt(client, f"{role}@example.test", PASSWORD) == 204
    return client


@contextmanager
def rewriting_history(db):
    """Switches the triggers that protect history off for one transaction. Only the database owner can."""
    with db() as session:
        session.execute(text("SET LOCAL session_replication_role = replica"))
        yield session


def item_id(db, key) -> str:
    with db() as session:
        return str(session.scalars(select(WorkItem.id).filter_by(subject_key=key)).one())


def act(client, item, action, version=1, **body):
    return client.post(f"/api/v1/work-items/{item}/actions", json={"action": action, "version_no": version, **body})
