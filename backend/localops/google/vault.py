"""Keeps Google's tokens encrypted. Each box names its client, so it does not open for another one."""

import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from localops.settings import get_settings


class VaultError(Exception):
    """The tokens cannot be read: wrong key, damaged, or made for another client."""


def _keys() -> MultiFernet:
    saved = get_settings().google_token_key
    keys = [key.strip() for key in (saved.get_secret_value() if saved else "").split(",") if key.strip()]
    if not keys:
        raise VaultError("GOOGLE_TOKEN_KEY is not set")
    try:
        return MultiFernet([Fernet(key) for key in keys])
    except ValueError:
        raise VaultError("GOOGLE_TOKEN_KEY is not a valid key") from None


def has_key() -> bool:
    try:
        _keys()
    except VaultError:
        return False
    return True


def seal(client_id: str, mode: str, tokens: dict[str, str]) -> str:
    """Closed with the newest key. Older keys still open what they closed."""
    box = {"client_id": client_id, "mode": mode, "tokens": tokens}
    return _keys().encrypt(json.dumps(box).encode()).decode()


def unseal(client_id: str, mode: str, sealed: str) -> dict[str, str]:
    try:
        box = json.loads(_keys().decrypt(sealed.encode()))
    except InvalidToken:
        raise VaultError("The saved tokens cannot be read with this key") from None
    if (box["client_id"], box["mode"]) != (client_id, mode):
        raise VaultError("These tokens belong to another client")
    return box["tokens"]
