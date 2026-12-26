"""Passwords, limits on guessing them, and sessions that can be ended."""

import hashlib
import ipaddress
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from localops.api.audit import record
from localops.api.errors import ApiError
from localops.db.models import AccessToken, AuditEvent, User, UserSession
from localops.db.session import session_scope
from localops.settings import get_settings

SESSION_COOKIE = "localops_session"
DEVICE_COOKIE = "localops_device"
DEVICE_LIFE = timedelta(days=90)

WINDOW = timedelta(minutes=15)
# Wrong passwords allowed within the window. A device the person has used before has a count of its own,
# so nobody else can lock them out. Everyone else is counted by network, by email, and by both together.
PER_DEVICE = 5
PER_EMAIL_AND_NETWORK = 5
PER_NETWORK = 30
PER_EMAIL = 50

hasher = PasswordHasher()
# Checked when an email is unknown, so the answer takes as long as it does for a real user.
_NOBODY = hasher.hash(secrets.token_hex(16))


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _network(request: Request) -> str:
    """The caller's address. uvicorn reads X-Forwarded-For only from the proxies in FORWARDED_ALLOW_IPS."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return digest(host)
    # One IPv6 customer usually has a whole /64, so the last half would be free to change.
    return digest(str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else host)


def _known_device(session: Session, request: Request, user: User | None) -> str | None:
    """The digest of this browser's device cookie, if this person has signed in with it before."""
    device = digest(request.cookies.get(DEVICE_COOKIE, ""))
    seen = select(UserSession.token_hash).where(
        UserSession.user_id == (user.id if user else None),
        UserSession.device_hash == device,
        UserSession.created_at > datetime.now(UTC) - DEVICE_LIFE,
    )
    return device if session.scalar(seen.limit(1)) else None


def _too_many_guesses(session: Session, email: str, network: str, device: str | None) -> bool:
    same_email = AuditEvent.entity_id == email
    same_network = AuditEvent.detail["network"].astext == network
    guesses = AuditEvent.detail["device"].astext
    recent = (AuditEvent.action == "sign_in_failed", AuditEvent.created_at > datetime.now(UTC) - WINDOW)
    if device:
        mine = select(func.count()).select_from(AuditEvent).where(*recent, same_email, guesses == device)
        return session.scalar(mine) >= PER_DEVICE
    both, by_network, by_email = session.execute(
        select(
            func.count().filter(same_email, same_network),
            func.count().filter(same_network),
            func.count().filter(same_email),
        )
        .select_from(AuditEvent)
        .where(*recent, guesses.is_(None))
    ).one()
    return both >= PER_EMAIL_AND_NETWORK or by_network >= PER_NETWORK or by_email >= PER_EMAIL


def _matches(user: User | None, password: str) -> bool:
    try:
        hasher.verify(user.password_hash if user else _NOBODY, password)
    except (VerificationError, InvalidHashError):
        return False
    return user is not None


def check_password(request: Request, email: str, password: str) -> User | None:
    """The person this password belongs to. A wrong one is counted at once, whatever the caller does next."""
    email = email.strip().casefold()
    key, network = digest(email), _network(request)
    with session_scope() as session:
        # Guesses sent at the same moment wait for each other, so each one is counted before the next.
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"password:{key}"))))
        user = session.scalars(select(User).where(User.email == email, User.active)).one_or_none()
        device = _known_device(session, request, user)
        if _too_many_guesses(session, key, network, device):
            message = "Too many wrong passwords. Try again in 15 minutes"
            raise ApiError(429, "too_many_attempts", message, retry_after=int(WINDOW.total_seconds()))
        if _matches(user, password):
            return user
        session.add(
            AuditEvent(
                user_id=user.id if user else None,
                action="sign_in_failed",
                entity_id=key,
                request_id=request.state.request_id,
                detail={"network": network} | ({"device": device} if device else {}),
            )
        )
    return None


def sign_in(request: Request, email: str, password: str) -> tuple[str, str]:
    """Returns a session token and a device token. Only their digests are stored, so a copy of the database
    cannot be used to sign in."""
    user = check_password(request, email, password)
    if user is None:
        raise ApiError(401, "wrong_credentials", "The email or password is not right")
    token = secrets.token_urlsafe(32)
    device = request.cookies.get(DEVICE_COOKIE) or secrets.token_urlsafe(32)
    with session_scope() as session:
        session.add(
            UserSession(
                token_hash=digest(token),
                user_id=user.id,
                expires_at=datetime.now(UTC) + timedelta(hours=get_settings().session_hours),
                device_hash=digest(device),
            )
        )
        record(session, request, "sign_in", user)
    return token, device


def who_is(request: Request) -> User | None:
    """The person behind the session cookie, unless the session has expired, was ended, or was left alone."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now = datetime.now(UTC)
    mine = UserSession.token_hash == digest(token)
    with session_scope() as session:
        user = session.scalars(
            select(User).join(UserSession, UserSession.user_id == User.id).where(mine, *_open(now), User.active)
        ).one_or_none()
        if user:
            # Once a minute is enough to know whether a session is in use.
            stale = UserSession.last_seen_at < now - timedelta(minutes=1)
            session.execute(update(UserSession).where(mine, stale).values(last_seen_at=now))
        return user


def _open(now: datetime) -> tuple:
    idle = timedelta(minutes=get_settings().session_idle_minutes)
    return UserSession.revoked_at.is_(None), UserSession.expires_at > now, UserSession.last_seen_at > now - idle


def open_sessions(session: Session) -> dict[uuid.UUID, int]:
    rows = select(UserSession.user_id, func.count()).where(*_open(datetime.now(UTC))).group_by(UserSession.user_id)
    return dict(session.execute(rows).all())


def sign_out(session: Session, request: Request) -> None:
    row = session.get(UserSession, digest(request.cookies.get(SESSION_COOKIE, "")))
    if row and row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        record(session, request, "sign_out", session.get_one(User, row.user_id))


def end_sessions(session: Session, user_id: uuid.UUID, keep: str | None = None) -> int:
    """Signs a person out everywhere, except in the browser whose session token is given. AI assistants that work
    for this person are stopped as well."""
    mine = (AccessToken.user_id == user_id, AccessToken.revoked_at.is_(None))
    session.execute(update(AccessToken).where(*mine).values(revoked_at=datetime.now(UTC)))
    ended = session.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.token_hash != digest(keep or ""),
            *_open(datetime.now(UTC)),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    return ended.rowcount


def set_password(session: Session, user: User, password: str, keep: str | None = None) -> int:
    """A new password ends the sessions that were opened with the old one."""
    user.password_hash = hasher.hash(password)
    return end_sessions(session, user.id, keep)


def change_password(request: Request, user: User, current: str, new: str) -> None:
    if check_password(request, user.email, current) is None:
        raise ApiError(422, "wrong_password", "The current password is not right")
    if new == current:
        raise ApiError(422, "same_password", "Choose a password that is different from the current one")
    with session_scope() as session:
        ended = set_password(session, session.get_one(User, user.id), new, request.cookies.get(SESSION_COOKIE))
        record(session, request, "password_changed", user, sessions_ended=ended)
