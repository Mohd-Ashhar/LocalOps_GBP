"""Settings from the environment, and rules from the YAML files in backend/config."""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self
from zoneinfo import ZoneInfo

import yaml
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "backend" / "config"
INDIA = ZoneInfo("Asia/Kolkata")  # every location is there, so its days begin and end there


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    source_database_url: SecretStr | None = None
    database_url: SecretStr = SecretStr("postgresql+psycopg://localops:localops@127.0.0.1:55432/localops")
    anthropic_api_key: SecretStr | None = None

    demo_admin_password: SecretStr | None = None
    demo_csm_password: SecretStr | None = None
    demo_viewer_password: SecretStr | None = None

    cookie_secure: bool = False
    session_hours: int = 12
    session_idle_minutes: int = 120
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    api_docs: bool = False
    web_url: str = "http://localhost:3000"  # where people open LocalOps, for links that an AI assistant shows them
    mcp_url: str = "http://127.0.0.1:8100/mcp"  # where an AI assistant connects, shown with a new access token
    mcp_hosts: list[str] = ["localhost:*", "127.0.0.1:*"]  # the addresses that the MCP server answers to

    # off: publishing is simulated and nothing calls Google. mock: all calls go to the mock server. live: to Google.
    google_mode: Literal["off", "mock", "live"] = "off"
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_token_key: SecretStr | None = None  # encrypts the saved tokens. Several keys: newest first, with commas
    google_redirect_url: str = "http://localhost:3000/api/v1/google/callback"
    google_mock_url: str = "http://127.0.0.1:8200"
    google_mock_browser_url: str = "http://127.0.0.1:8200"  # the same server, as the browser reaches it

    alert_to: str = ""  # who gets an email about serious items, separated by commas. Empty: alerts are off
    alert_from: str = "LocalOps <onboarding@resend.dev>"  # Resend's test sender, which only reaches its account owner
    resend_api_key: SecretStr | None = None

    @model_validator(mode="after")
    def _https_needs_a_secure_cookie(self) -> Self:
        if not self.cookie_secure and any(origin.startswith("https:") for origin in self.allowed_origins):
            raise ValueError("Set COOKIE_SECURE=true, because ALLOWED_ORIGINS has an https address")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_config(name: str) -> dict[str, Any]:
    with (CONFIG_DIR / f"{name}.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)
