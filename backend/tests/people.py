"""People who sign in to the API in tests, and what they do there."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from localops.api.access import hasher
from localops.api.app import app
from localops.db.models import User, UserClient, WorkItem

PASSWORD = "correct horse battery"
ORIGIN = {"Origin": "http://localhost:3000"}
_HASH = hasher.hash(PASSWORD)


def add_people(session, clients: tuple[str, ...] = ("T1",)) -> None:
    """An admin, and a CSM and a viewer who may only see the given clients."""
    for role in ("admin", "csm", "viewer"):
        user = User(email=f"{role}@example.test", name=role.title(), role=role, password_hash=_HASH)
        session.add(user)
        session.flush()
        if role != "admin":
            session.add_all(UserClient(user_id=user.id, client_id=client) for client in clients)


def sign_in(role: str) -> TestClient:
    client = TestClient(app, base_url="http://localhost", headers=ORIGIN)
    answer = client.post("/api/v1/auth/login", json={"email": f"{role}@example.test", "password": PASSWORD})
    assert answer.status_code == 204, answer.text
    return client


def item_id(db, key) -> str:
    with db() as session:
        return str(session.scalars(select(WorkItem.id).filter_by(subject_key=key)).one())


def act(client, item, action, version=1, **body):
    return client.post(f"/api/v1/work-items/{item}/actions", json={"action": action, "version_no": version, **body})
