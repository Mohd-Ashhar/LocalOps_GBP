"""Connecting a client to Google: who may, what is kept, and what ends it."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import func, select

from localops.db.models import AuditEvent, GoogleCall, GoogleConnection, GoogleSignIn, User
from localops.domain.enums import ConnectionState
from localops.google import oauth, vault
from localops.google.client import GoogleError, Trouble
from localops.settings import get_settings
from tests.google_world import at_google, connect
from tests.people import add_people, browser, sign_in
from tests.world import load_world

pytestmark = pytest.mark.db
PAGE = "/clients?client=T1&google="
T1 = "/api/v1/clients/T1/google"


@pytest.fixture
def people(db, claude, google):
    load_world(db)
    with db() as session:
        add_people(session)
    return db


@pytest.fixture
def connected(people, google):
    assert connect(sign_in("admin"), google) == f"{PAGE}connected"
    return people


def saved(db, client_id="T1") -> GoogleConnection:
    with db() as session:
        return session.get(GoogleConnection, client_id)


def change(db, client_id="T1", **values) -> None:
    with db() as session:
        row = session.get_one(GoogleConnection, client_id)
        for key, value in values.items():
            setattr(row, key, value)


# --- Connecting -----------------------------------------------------------------------------------


def test_an_admin_connects_a_client_and_the_token_works(connected, google):
    seen = sign_in("viewer").get(T1).json()
    assert (seen["state"], seen["connected_to"], seen["connected_by"]) == ("connected", "mock", "Admin")
    assert seen["publishing"] is False
    api = oauth.google_for("T1")
    assert [account["name"] for account in api.accounts()] == ["accounts/1"]
    with connected() as session:
        operations = session.scalars(select(GoogleCall.operation).order_by(GoogleCall.id)).all()
        assert operations == ["oauth.code", "accounts.list"]
        assert session.scalar(select(func.count()).select_from(GoogleSignIn)) == 0


def test_only_an_admin_may_connect_change_or_disconnect(connected):
    for role in ("csm", "viewer"):
        person = sign_in(role)
        assert person.post(T1).status_code == 403
        assert person.delete(T1).status_code == 403
        assert person.put(f"{T1}/publishing", json={"agreed": True, "note": "x"}).status_code == 403
        assert person.get("/api/v1/clients/T2/google").status_code == 404
    assert saved(connected).state == ConnectionState.CONNECTED


def test_a_server_without_google_settings_says_so(people, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_token_key", None)
    admin = sign_in("admin")
    assert admin.get(T1).json()["ready"] is False
    assert admin.post(T1).json()["code"] == "google_not_configured"


def test_an_answer_from_google_counts_once_and_only_in_the_same_session(people, google):
    admin = sign_in("admin")
    back = at_google(google, admin.post(T1).json()["address"])
    other = sign_in("admin", browser("198.51.100.9"))  # the same person, but not the browser that asked
    assert other.get(back, follow_redirects=False).headers["location"] == "/clients?google=unknown"
    assert browser().get(back, follow_redirects=False).headers["location"] == "/login"
    assert saved(people) is None
    assert admin.get(back, follow_redirects=False).headers["location"] == f"{PAGE}connected"
    assert admin.get(back, follow_redirects=False).headers["location"] == "/clients?google=unknown"


@pytest.mark.parametrize("state", ["", "made-up", "a" * 500])
def test_a_forged_answer_changes_nothing(people, google, state):
    reply = sign_in("admin").get(f"/api/v1/google/callback?state={state}&code=x", follow_redirects=False)
    assert reply.headers["location"] == "/clients?google=unknown"
    assert google.requests == []
    assert saved(people) is None


def test_a_slow_answer_is_refused(people, google):
    admin = sign_in("admin")
    back = at_google(google, admin.post(T1).json()["address"])
    with people() as session:
        session.scalars(select(GoogleSignIn)).one().expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert admin.get(back, follow_redirects=False).headers["location"].endswith("google=expired")
    assert google.calls("POST", "/token") == 0


def test_someone_who_is_no_longer_an_admin_cannot_finish(people, google):
    admin = sign_in("admin")
    back = at_google(google, admin.post(T1).json()["address"])
    with people() as session:
        session.scalars(select(User).filter_by(role="admin")).one().role = "viewer"
    assert admin.get(back, follow_redirects=False).headers["location"] == f"{PAGE}not_allowed"
    assert saved(people) is None


def test_saying_no_at_google_or_a_code_that_fails_connects_nothing(people, google):
    admin = sign_in("admin")
    assert connect(admin, google, decision="deny") == f"{PAGE}denied"
    google.fail("/token", 503, times=9)
    assert connect(admin, google) == f"{PAGE}failed"
    google.faults.clear()
    assert saved(people) is None
    with people() as session:
        reasons = session.scalars(select(AuditEvent.detail).filter_by(action="google_connect_failed")).all()
        assert [detail["reason"] for detail in reasons] == ["denied", "failed"]


@pytest.mark.parametrize(
    ("given", "outcome"),
    [({"scope": "openid"}, "not_allowed"), ({"refresh_token": None}, "no_refresh_token")],
)
def test_half_a_permission_is_not_enough(people, google, monkeypatch, given, outcome):
    real = oauth._ask_for_tokens
    monkeypatch.setattr(oauth, "_ask_for_tokens", lambda *asked: real(*asked) | given)
    assert connect(sign_in("admin"), google) == f"{PAGE}{outcome}"
    assert saved(people) is None


# --- Keeping it alive -----------------------------------------------------------------------------


def test_a_token_is_renewed_shortly_before_it_ends(connected, google):
    first = oauth.access_token("T1")
    assert oauth.access_token("T1") == first
    change(connected, access_ends_at=datetime.now(UTC) + timedelta(minutes=1))
    second = oauth.access_token("T1")
    assert second != first
    assert oauth.access_token("T1") == second


def test_a_token_that_google_refuses_is_renewed_at_once(connected, google):
    google.access_tokens.clear()
    assert list(oauth.google_for("T1").accounts())
    assert google.calls("POST", "/token") == 2  # the first connection, and one renewal


def test_many_at_once_renew_it_one_time(connected, google):
    refused = oauth.access_token("T1")
    with ThreadPoolExecutor(8) as pool:
        tokens = set(pool.map(lambda _: oauth.access_token("T1", refused), range(8)))
    assert len(tokens) == 1
    assert google.calls("POST", "/token") == 2


def test_a_permission_that_ended_at_google_needs_a_person(connected, google):
    google.revoke_everything()
    for _ in range(2):
        with pytest.raises(GoogleError) as caught:
            list(oauth.google_for("T1").accounts())
        assert caught.value.trouble is Trouble.RECONNECT
    assert google.calls("POST", "/token") == 2  # nobody asks again with a permission that is known to be gone
    admin = sign_in("admin")
    seen = admin.get(T1).json()
    assert seen["state"] == "needs_reconnect"
    assert "connect it again" in seen["problem"]
    assert connect(admin, google) == f"{PAGE}connected"
    assert admin.get(T1).json()["problem"] is None
    assert list(oauth.google_for("T1").accounts())


def test_google_being_busy_does_not_end_a_connection(connected, google):
    change(connected, access_ends_at=datetime.now(UTC))
    google.fail("/token", 503, times=9)
    with pytest.raises(GoogleError) as caught:
        oauth.access_token("T1")
    assert caught.value.trouble is Trouble.BUSY
    assert saved(connected).state == ConnectionState.CONNECTED


# --- Keeping it secret ----------------------------------------------------------------------------


def test_tokens_do_not_open_for_another_client_mode_or_key(connected, google, monkeypatch):
    sealed = saved(connected).tokens
    assert "mock-" not in sealed
    for client_id, mode in (("T2", "mock"), ("T1", "live")):
        with pytest.raises(vault.VaultError):
            vault.unseal(client_id, mode, sealed)
    assert connect(sign_in("admin"), google, "T2").endswith("connected")
    change(connected, "T2", tokens=sealed)
    with pytest.raises(GoogleError):
        oauth.access_token("T2")
    assert saved(connected, "T2").state == ConnectionState.NEEDS_RECONNECT

    old = get_settings().google_token_key.get_secret_value()
    new = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "google_token_key", SecretStr(f"{new},{old}"))
    assert oauth.access_token("T1")  # a new key in front of the old one: nobody has to connect again
    monkeypatch.setattr(get_settings(), "google_token_key", SecretStr(new))
    with pytest.raises(GoogleError):
        oauth.access_token("T1")


def test_a_mock_connection_is_never_used_with_google(connected, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_mode", "live")
    monkeypatch.setattr("localops.google.client.new_http", lambda: pytest.fail("called Google"))
    with pytest.raises(GoogleError):
        oauth.access_token("T1")
    admin = sign_in("admin")
    assert admin.post(T1).json()["code"] == "google_other_mode"
    assert admin.delete(T1).json() == {"confirmed_by_google": False}
    assert saved(connected) is None


def test_no_token_or_secret_leaves_the_server(people, google, caplog):
    caplog.set_level(logging.DEBUG)
    admin = sign_in("admin")
    asked = admin.post(T1)
    page = connect(admin, google)
    list(oauth.google_for("T1").accounts())
    google.fail("/accounts", 403)
    with pytest.raises(GoogleError) as caught:
        list(oauth.google_for("T1").accounts())
    answers = [asked.text, page, admin.get(T1).text, admin.get("/api/v1/clients/T1").text, str(caught.value)]
    answers.append(admin.delete(T1).text)
    with people() as session:
        trail = [json.dumps(detail) for detail in session.scalars(select(AuditEvent.detail))]
    said = "\n".join([*answers, *trail, *(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)])
    secrets = [google.client_secret, "mock-refresh-", "mock-access-"]
    assert [secret for secret in secrets if secret in said] == []


# --- Ending it ------------------------------------------------------------------------------------


def test_disconnecting_ends_the_permission_at_google_too(connected, google):
    admin = sign_in("admin")
    assert admin.delete(T1).json() == {"confirmed_by_google": True}
    assert google.refresh_tokens == set()
    assert saved(connected) is None
    assert admin.get(T1).json()["state"] is None
    with pytest.raises(GoogleError):
        oauth.access_token("T1")


@pytest.mark.parametrize(("status", "code", "confirmed"), [(503, "x", False), (400, "invalid_token", True)])
def test_the_tokens_are_deleted_whatever_google_answers(connected, google, status, code, confirmed):
    google.fail("/revoke", status, times=9, code=code)
    assert sign_in("admin").delete(T1).json()["confirmed_by_google"] is confirmed
    assert saved(connected) is None


def test_publishing_needs_a_written_agreement(connected):
    admin = sign_in("admin")
    assert admin.put(f"{T1}/publishing", json={"agreed": True, "note": " "}).json()["code"] == "note_needed"
    allowed = admin.put(f"{T1}/publishing", json={"agreed": True, "note": "The owner, by email"}).json()
    assert (allowed["publishing"], allowed["publishing_agreed_by"]) == (True, "Admin")
    stopped = admin.put(f"{T1}/publishing", json={"agreed": False}).json()
    assert (stopped["publishing"], stopped["publishing_note"]) == (False, None)
    assert admin.put("/api/v1/clients/T2/google/publishing", json={"agreed": True, "note": "x"}).status_code == 409
    with connected() as session:
        actions = session.scalars(select(AuditEvent.action).order_by(AuditEvent.id)).all()
        assert actions[-2:] == ["publishing_allowed", "publishing_stopped"]
