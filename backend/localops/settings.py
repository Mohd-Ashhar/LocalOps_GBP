"""Settings from the environment, and rules from the YAML files in backend/config."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "backend" / "config"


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
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    retention_days: int = 365


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_config(name: str) -> dict[str, Any]:
    with (CONFIG_DIR / f"{name}.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)
