"""Connecting a client to Google, keeping the connection alive, and ending it.

Reference: https://developers.google.com/identity/protocols/oauth2/web-server
"""

import base64
import hashlib
import logging
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from localops import logs
from localops.db.models import GoogleCall, GoogleConnection, GoogleSignIn
from localops.db.session import session_scope
from localops.domain.enums import ConnectionState
from localops.google import client, expiry, vault
from localops.google.client import EXPLAINED, SCOPE, Call, Google, GoogleError, Trouble
from localops.settings import get_settings, load_config

EARLY = timedelta(minutes=2)  # a token that ends this soon is renewed first


class SignInFailed(Exception):
    """The person came back from Google without a usable permission. `code` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def is_configured() -> bool:
    settings = get_settings()
    secret = settings.google_client_secret
    known = settings.google_client_id and secret and secret.get_secret_value()
    return settings.google_mode != "off" and bool(known) and vault.has_key()


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# --- Connecting -----------------------------------------------------------------------------------


def start(session: Session, client_id: str, session_hash: str) -> str:
    """Google's address where the person gives permission. Only the same browser session can use the answer."""
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    settings, now = get_settings(), datetime.now(UTC)
    session.execute(delete(GoogleSignIn).where(GoogleSignIn.expires_at < now))
    session.add(
        GoogleSignIn(
            state_hash=_digest(state),
            client_id=client_id,
            session_hash=session_hash,
            verifier=verifier,
            mode=settings.google_mode,
            expires_at=now + timedelta(minutes=load_config("google")["sign_in_minutes"]),
        )
    )
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    question = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_url,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",  # asks for a refresh token
        "prompt": "consent",  # Google gives a refresh token only when the person agrees again
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{client.address('consent')}?{urlencode(question)}"


def take_sign_in(session: Session, state: str, session_hash: str) -> GoogleSignIn:
    """What this answer from Google belongs to. It can be used once, by the browser session that asked."""
    waiting = session.get(GoogleSignIn, _digest(state), with_for_update=True)
    if waiting is None or not secrets.compare_digest(waiting.session_hash, session_hash):
        raise SignInFailed("unknown")
    session.delete(waiting)
    if waiting.expires_at < datetime.now(UTC) or waiting.mode != get_settings().google_mode:
        raise SignInFailed("expired")
    return waiting


def trade_code(waiting: GoogleSignIn, code: str) -> dict[str, Any]:
    """Turns the code from the browser into tokens. This happens between our server and Google."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": waiting.verifier,
        "redirect_uri": get_settings().google_redirect_url,
    }
    answer = _ask_for_tokens("oauth.code", form, waiting.client_id)
    if SCOPE not in str(answer.get("scope", "")).split():
        raise SignInFailed("not_allowed")  # the person can untick a permission on Google's page
    if not answer.get("refresh_token"):
        raise SignInFailed("no_refresh_token")
    return answer


def save_connection(session: Session, waiting: GoogleSignIn, answer: dict[str, Any], user_id: uuid.UUID) -> None:
    """Connecting again keeps the locations and the client's agreement. Only the tokens are new."""
    row = session.get(GoogleConnection, waiting.client_id, with_for_update=True)
    if row and row.mode != waiting.mode:
        raise SignInFailed("other_mode")
    if row is None:
        row = GoogleConnection(client_id=waiting.client_id, mode=waiting.mode)
        session.add(row)
    _keep(row, {"refresh": answer["refresh_token"], "access": answer["access_token"]}, answer)
    row.state, row.problem = ConnectionState.CONNECTED, None
    row.connected_by, row.connected_at = user_id, datetime.now(UTC)
    logs.once_saved(session, "google_connected", client_id=waiting.client_id, user_id=user_id)


def _keep(row: GoogleConnection, tokens: dict[str, str], answer: dict[str, Any]) -> None:
    row.tokens = vault.seal(row.client_id, row.mode, tokens)
    row.access_ends_at = datetime.now(UTC) + timedelta(seconds=int(answer.get("expires_in", 0)))


def _ask_for_tokens(operation: str, form: dict[str, str], client_id: str) -> dict[str, Any]:
    settings = get_settings()
    form |= {
        "client_id": settings.google_client_id or "",
        "client_secret": settings.google_client_secret.get_secret_value() if settings.google_client_secret else "",
    }
    with client.new_http() as http:
        # A code works once, so it is never sent twice. Asking for a new access token twice does no harm.
        once = operation == "oauth.code"
        url = client.address("oauth", "/token")
        answer = client.send(http, operation, "POST", url, changes=once, note=noted(client_id), data=form)
    if not isinstance(answer.get("access_token"), str):
        raise GoogleError(Trouble.BAD_ANSWER)
    return answer


# --- Using the connection -------------------------------------------------------------------------


def noted(client_id: str, run_id: uuid.UUID | None = None) -> Callable[[Call], None]:
    """Saves each request in its own transaction, so that a step that fails later still shows what it did."""

    def note(call: Call) -> None:
        with session_scope() as session:
            row = GoogleCall(client_id=client_id, run_id=run_id, mode=get_settings().google_mode)
            row.operation, row.attempt, row.ms = call.operation, call.attempt, call.ms
            row.status, row.trouble = call.status, call.trouble
            session.add(row)

    return note


def google_for(client_id: str, run_id: uuid.UUID | None = None) -> Google:
    """The Google APIs with this client's own permission, and no other's."""
    return Google(lambda refused: access_token(client_id, refused), client.new_http(), noted(client_id, run_id))


def access_token(client_id: str, refused: str | None = None) -> str:
    """A token that works now. One thread renews it, and the others wait and then use the new one."""
    lost: GoogleError | None = None
    with session_scope() as session:
        row = session.scalars(
            select(GoogleConnection).where(GoogleConnection.client_id == client_id).with_for_update()
        ).one_or_none()
        if row is None or row.mode != get_settings().google_mode or row.state != ConnectionState.CONNECTED:
            raise GoogleError(Trouble.RECONNECT)
        try:
            tokens = vault.unseal(client_id, row.mode, row.tokens)
            if tokens["access"] != refused and row.access_ends_at > datetime.now(UTC) + EARLY:
                return tokens["access"]
            form = {"grant_type": "refresh_token", "refresh_token": tokens["refresh"]}
            answer = _ask_for_tokens("oauth.refresh", form, client_id)
        except vault.VaultError:
            lost = GoogleError(Trouble.RECONNECT)
            logs.event("google_tokens_unreadable", logging.ERROR, client_id=client_id)
        except GoogleError as error:
            if error.trouble is not Trouble.RECONNECT:
                raise
            lost = error
        if lost is None:
            # Google may send a new refresh token as well. The old one can then stop working.
            tokens = {"refresh": answer.get("refresh_token") or tokens["refresh"], "access": answer["access_token"]}
            _keep(row, tokens, answer)
            return tokens["access"]
        row.state, row.problem = ConnectionState.NEEDS_RECONNECT, EXPLAINED[Trouble.RECONNECT]
        logs.once_saved(session, "google_reconnect_needed", logging.WARNING, client_id=client_id)
    raise lost


# --- Ending it ------------------------------------------------------------------------------------


def disconnect(client_id: str) -> bool:
    """Deletes the tokens and what was read with them. Returns whether Google confirmed the end of the permission."""
    with session_scope() as session:
        row = session.get(GoogleConnection, client_id, with_for_update=True)
        if row is None:
            return True
        mode, sealed = row.mode, row.tokens
        session.delete(row)
        expiry.forget_client(session, client_id)
        logs.once_saved(session, "google_disconnected", client_id=client_id)
    if mode != get_settings().google_mode:
        return False
    try:
        token = vault.unseal(client_id, mode, sealed)["refresh"]
        with client.new_http() as http:
            url = client.address("oauth", "/revoke")
            client.send(
                http, "oauth.revoke", "POST", url, changes=False, note=noted(client_id), data={"token": token}
            )
    except GoogleError as error:
        return error.reason == "invalid_token"  # it had already ended
    except vault.VaultError:
        return False
    return True
