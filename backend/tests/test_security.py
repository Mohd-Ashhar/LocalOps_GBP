"""Guessing passwords, ending sessions, and a trail that cannot be rewritten."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from localops.api import accounts
from localops.db.models import AuditEvent, User, UserSession, WorkItemEvent, WorkItemVersion
from localops.settings import Settings
from tests.people import PASSWORD, act, add_people, attempt, browser, item_id, sign_in

pytestmark = pytest.mark.db
CSM = "csm@example.test"
HOME, ELSEWHERE = "192.0.2.10", "198.51.100.7"


@pytest.fixture
def people(db, claude):
    from tests.world import load_world

    load_world(db)
    with db() as session:
        add_people(session)
    return db


def events(db, action) -> list[AuditEvent]:
    with db() as session:
        return list(session.scalars(select(AuditEvent).filter_by(action=action).order_by(AuditEvent.id)))


# --- Guessing a password --------------------------------------------------------------------------


def test_guesses_are_limited_and_unknown_emails_look_the_same(people):
    for email in (CSM, "nobody@example.test"):
        stranger = browser(ELSEWHERE)
        assert [attempt(stranger, email) for _ in range(6)] == [401] * 5 + [429]
        assert attempt(stranger, email, PASSWORD) == 429  # even the right password, or it would be a free guess
    refused = stranger.post("/api/v1/auth/login", json={"email": CSM, "password": PASSWORD})
    assert refused.headers["Retry-After"] == "900"


def test_a_stranger_cannot_lock_a_colleague_out(people):
    known = sign_in("csm", browser(HOME))
    known.post("/api/v1/auth/logout")
    stranger = browser(ELSEWHERE)
    for _ in range(6):
        attempt(stranger, CSM)
    assert attempt(stranger, CSM) == 429
    assert attempt(known, CSM, PASSWORD) == 204
    assert attempt(browser(HOME), CSM, PASSWORD) == 204  # nor on a new device in another network


def test_a_known_device_is_not_affected_by_guesses_from_its_own_network(people):
    known = sign_in("csm", browser(HOME))
    colleague = browser(HOME)
    for _ in range(5):
        attempt(colleague, CSM)
    assert attempt(browser(HOME), CSM, PASSWORD) == 429
    assert attempt(known, CSM, PASSWORD) == 204


def test_a_known_device_has_a_limit_too_and_only_for_its_own_people(people):
    known = sign_in("csm", browser(HOME))
    assert [attempt(known, CSM) for _ in range(6)] == [401] * 5 + [429]
    # For another email this browser is a stranger.
    assert [attempt(known, "admin@example.test") for _ in range(6)] == [401] * 5 + [429]
    assert events(people, "sign_in_failed")[-1].detail.keys() == {"network"}


def test_one_network_cannot_try_many_emails(people, monkeypatch):
    monkeypatch.setattr(accounts, "PER_NETWORK", 4)
    stranger = browser(ELSEWHERE)
    assert [attempt(stranger, f"person{n}@example.test") for n in range(5)] == [401] * 4 + [429]
    assert attempt(browser(HOME), CSM, PASSWORD) == 204


def test_many_networks_cannot_guess_one_password(people, monkeypatch):
    monkeypatch.setattr(accounts, "PER_EMAIL", 4)
    known = sign_in("csm", browser(HOME))
    assert [attempt(browser(f"203.0.113.{n}"), CSM) for n in range(5)] == [401] * 4 + [429]
    assert attempt(known, CSM, PASSWORD) == 204


def test_changing_the_last_half_of_an_ipv6_address_does_not_help(people):
    assert [attempt(browser(f"2001:db8::{n + 1}"), CSM) for n in range(6)] == [401] * 5 + [429]
    assert attempt(browser("2001:db8:0:1::1"), CSM, PASSWORD) == 204


def test_a_forwarded_address_is_ignored_unless_a_proxy_is_trusted(people):
    stranger = browser(ELSEWHERE)
    answers = []
    for n in range(6):
        stranger.headers["X-Forwarded-For"] = f"203.0.113.{n}"
        answers.append(attempt(stranger, CSM))
    assert answers == [401] * 5 + [429]


def test_guesses_sent_at_the_same_moment_are_all_counted(people):
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: attempt(browser(ELSEWHERE), CSM), range(12)))
    assert sorted(answers) == [401] * 5 + [429] * 7


# --- Sessions -------------------------------------------------------------------------------------


def test_signing_out_ends_the_session(people):
    client = sign_in("csm")
    cookie = client.cookies.get(accounts.SESSION_COOKIE)
    client.post("/api/v1/auth/logout")
    client.cookies.set(accounts.SESSION_COOKIE, cookie)
    assert client.get("/api/v1/me").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert len(events(people, "sign_out")) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"expires_at": timedelta(seconds=-1)},
        {"last_seen_at": timedelta(minutes=-121)},
        {"revoked_at": timedelta(seconds=-1)},
    ],
    ids=["expired", "left alone", "revoked"],
)
def test_an_old_session_is_refused(people, change):
    client = sign_in("csm")
    assert client.get("/api/v1/me").status_code == 200
    with people() as session:
        session.execute(update(UserSession).values({key: datetime.now(UTC) + by for key, by in change.items()}))
    assert client.get("/api/v1/me").status_code == 401


def test_using_a_session_keeps_it_open(people):
    client = sign_in("csm")
    an_hour_ago = datetime.now(UTC) - timedelta(hours=1)
    with people() as session:
        session.execute(update(UserSession).values(last_seen_at=an_hour_ago))
    assert client.get("/api/v1/me").status_code == 200
    with people() as session:
        assert session.scalar(select(UserSession.last_seen_at)) > an_hour_ago + timedelta(minutes=59)


def test_a_person_who_left_is_signed_out(people):
    client = sign_in("csm")
    with people() as session:
        session.execute(update(User).where(User.email == CSM).values(active=False))
    assert client.get("/api/v1/me").status_code == 401
    assert attempt(browser(), CSM, PASSWORD) == 401


def test_signing_out_everywhere(people):
    here, there, colleague = sign_in("csm"), sign_in("csm"), sign_in("admin")
    assert here.post("/api/v1/auth/logout-all").json() == {"ended": 2}
    assert [client.get("/api/v1/me").status_code for client in (here, there, colleague)] == [401, 401, 200]


def test_a_new_password_ends_the_other_sessions(people):
    here, there = sign_in("csm"), sign_in("csm")
    new = "a much better battery"

    def change(current, password):
        return here.post("/api/v1/auth/password", json={"current": current, "new": password})

    assert change(PASSWORD, "short").status_code == 422
    assert change("nope", new).json()["code"] == "wrong_password"
    assert change(PASSWORD, PASSWORD).json()["code"] == "same_password"
    assert there.get("/api/v1/me").status_code == 200  # nothing has changed yet
    assert change(PASSWORD, new).status_code == 204
    assert (here.get("/api/v1/me").status_code, there.get("/api/v1/me").status_code) == (200, 401)
    assert (attempt(browser(), CSM, PASSWORD), attempt(browser(), CSM, new)) == (401, 204)


def test_a_stolen_session_cannot_guess_the_password(people):
    client = sign_in("csm")
    body = {"current": "nope", "new": "a much better battery"}
    answers = [client.post("/api/v1/auth/password", json=body).status_code for _ in range(6)]
    assert answers == [422] * 5 + [429]


def test_only_an_admin_can_end_the_sessions_of_someone_else(people):
    csm, viewer, admin = sign_in("csm"), sign_in("viewer"), sign_in("admin")
    listed = {user["email"]: user for user in admin.get("/api/v1/settings").json()["users"]}
    assert listed[CSM]["open_sessions"] == 1
    route = f"/api/v1/users/{listed[CSM]['id']}/revoke-sessions"
    assert viewer.post(route).status_code == 403
    assert csm.get("/api/v1/me").status_code == 200
    assert admin.post(route).json() == {"ended": 1}
    assert csm.get("/api/v1/me").status_code == 401
    assert [event.detail["person"] for event in events(people, "sessions_revoked")] == [listed[CSM]["id"]]


def test_resetting_the_demo_passwords_ends_every_session(people, monkeypatch):
    from localops import cli, settings

    with people() as session:
        session.execute(update(User).where(User.email == CSM).values(email="csm@localops.example"))
    client = browser()
    assert attempt(client, "csm@localops.example", PASSWORD) == 204
    demo = {f"demo_{role}_password": "another good password" for role in ("admin", "csm", "viewer")}
    monkeypatch.setattr(settings, "get_settings", lambda: Settings(**demo))
    cli.seed_users()
    assert client.get("/api/v1/me").status_code == 401
    assert attempt(client, "csm@localops.example", "another good password") == 204


# --- The trail ------------------------------------------------------------------------------------


def test_refused_access_is_recorded_without_telling_the_person(world):
    csm, viewer = sign_in("csm"), sign_in("viewer")
    theirs, ours = item_id(world, "r-other"), item_id(world, "r-praise-1")
    missing = "00000000-0000-0000-0000-000000000000"
    hidden, absent = (csm.get(f"/api/v1/work-items/{item}") for item in (theirs, missing))
    assert (hidden.status_code, hidden.json()["message"]) == (absent.status_code, absent.json()["message"])
    csm.get("/api/v1/listings?client_id=T2")
    csm.post("/api/v1/work-items/bulk-approve", json={"items": [{"id": theirs, "version_no": 1}]})
    csm.get("/api/v1/settings")
    act(viewer, ours, "approve")
    with world() as session:
        names = dict(session.execute(select(User.id, User.role)).all())
    found = [(names[event.user_id], event.client_id, event.detail) for event in events(world, "access_refused")]
    assert found == [
        ("csm", "T2", {"method": "GET", "path": f"/api/v1/work-items/{theirs}"}),
        ("csm", "T2", {"method": "GET", "path": "/api/v1/listings"}),
        ("csm", "T2", {"method": "POST", "path": "/api/v1/work-items/bulk-approve"}),
        ("csm", None, {"method": "GET", "path": "/api/v1/settings"}),
        ("viewer", None, {"method": "POST", "path": f"/api/v1/work-items/{ours}/actions"}),
    ]


@pytest.mark.parametrize("table", [WorkItemVersion, WorkItemEvent, AuditEvent])
def test_the_database_refuses_to_change_history(world, table):
    sign_in("csm")  # leaves a row in the audit trail
    change = {"payload": {}} if table is WorkItemVersion else {"action": "nothing"}
    for statement in (update(table).values(change), delete(table)):
        with pytest.raises(IntegrityError, match="history and cannot be changed"), world() as session:
            session.execute(statement)


def test_a_check_gives_its_result_once_and_cannot_touch_the_words(world):
    item, result = item_id(world, "r-praise-1"), {"validation": "passed", "problems": []}
    with world() as session:
        session.add(WorkItemVersion(work_item_id=item, version_no=2, payload={"text": "Thanks"}))
    row = update(WorkItemVersion).where(WorkItemVersion.work_item_id == item, WorkItemVersion.version_no == 2)
    for change in ({"payload": {"text": "Mine"}}, result | {"created_by": None, "version_no": 9}, {"problems": [1]}):
        with pytest.raises(IntegrityError, match="history and cannot be changed"), world() as session:
            session.execute(row.values(**change))
    with pytest.raises(IntegrityError, match="passed_without_problems"), world() as session:
        session.execute(row.values(validation="passed", problems=[{"code": "medical", "message": "No"}]))
    with world() as session:
        session.execute(row.values(**result))
    with pytest.raises(IntegrityError, match="history and cannot be changed"), world() as session:
        session.execute(row.values(validation="pending"))


# --- Input ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["a\x00b", "a\x1b[2Jb", "a\x07", "\ud800"])
def test_hidden_characters_are_refused_and_never_an_error_of_the_server(world, bad):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    sent = json.dumps(bad)  # as a browser would escape it
    bodies = {
        f"work-items/{item}/actions": [
            f'{{"action": "edit", "version_no": 1, "payload": {{"text": {sent}}}}}',
            f'{{"action": "edit", "version_no": 1, "payload": {{{sent}: "x"}}}}',
            f'{{"action": "reject", "version_no": 1, "reason": {sent}}}',
        ],
        f"work-items/{item}/check": [f'{{"payload": {{"text": {sent}}}}}'],
        "runs": [f'{{"client_id": {sent}, "as_of": "2026-12-24", "parts": ["listings"]}}'],
        "auth/login": [f'{{"email": {sent}, "password": "x"}}'],
    }
    for path, contents in bodies.items():
        for content in contents:
            answer = client.post(f"/api/v1/{path}", content=content, headers={"Content-Type": "application/json"})
            assert (answer.status_code, answer.json()["code"]) == (422, "invalid_input"), (path, content)
    assert client.get(f"/api/v1/work-items/{item}").json()["item"]["current_version"] == 1


@pytest.mark.parametrize(
    "path", ["work-items?search=a%00b", "work-items?client_id=%00", "reviews/%00", "usage?client_id=%00"]
)
def test_hidden_characters_in_an_address_are_refused(world, path):
    assert sign_in("admin").get(f"/api/v1/{path}").status_code in (404, 422)


def test_ordinary_writing_is_not_refused(world):
    client, item = sign_in("csm"), item_id(world, "r-praise-1")
    text = "Thank you!\nआपका धन्यवाद, see you soon \N{WOMAN}\u200d\N{COOKING}"
    saved = act(client, item, "edit", payload={"text": text}).json()
    assert saved["payload"]["text"] == text


def test_a_request_has_a_size_limit(world):
    client = sign_in("csm")
    url = f"/api/v1/work-items/{item_id(world, 'r-praise-1')}/actions"
    huge = client.post(url, json={"action": "edit", "version_no": 1, "payload": {"text": "a" * 1_100_000}})
    assert (huge.status_code, huge.json()["code"]) == (413, "too_large")
    unknown = client.post(url, content=iter([b"{}"]), headers={"Content-Type": "application/json"})
    assert (unknown.status_code, unknown.json()["code"]) == (411, "length_required")


# --- Settings -------------------------------------------------------------------------------------


def test_a_public_address_needs_a_secure_cookie():
    with pytest.raises(ValidationError, match="COOKIE_SECURE=true"):
        Settings(allowed_origins=["https://localops.example"], cookie_secure=False)
    assert Settings(allowed_origins=["https://localops.example"], cookie_secure=True).cookie_secure


def test_the_api_does_not_describe_itself_by_default(people):
    client = browser()
    for path in ("/api/v1/openapi.json", "/api/v1/docs", "/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
