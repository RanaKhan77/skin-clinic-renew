"""Application settings from environment variables (TR-OPS-02).

The database address is one setting, SQLALCHEMY_DATABASE_URI. The application refuses to start
without it: there is no fallback database.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(RuntimeError):
    """A required setting is missing or invalid; the application must not start."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    SQLALCHEMY_DATABASE_URI: str = Field(min_length=1)
    JWT_SECRET: str = Field(min_length=32)
    ENVIRONMENT: Literal["development", "test", "staging", "production"] = "development"
    LOG_LEVEL: str = "INFO"
    # Private file storage (F-01-T06). A folder outside the web root; never served directly.
    FILE_STORAGE_DIR: str = "var/files"
    # Backup sets (F-01-T09). Git-ignored and outside any web root: a set holds the whole database.
    BACKUP_DIR: str = "var/backups"
    # Folder of the PostgreSQL client programs (pg_dump, pg_restore). Empty means PATH.
    PG_BIN_DIR: str = ""

    @property
    def is_production_like(self) -> bool:
        return self.ENVIRONMENT in ("staging", "production")

    @property
    def cookie_secure(self) -> bool:
        # Refresh cookies travel only over HTTPS outside local development and tests.
        return self.is_production_like


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        missing = ", ".join(str(e["loc"][0]) for e in exc.errors())
        raise ConfigError(
            f"Refusing to start: required settings missing or invalid ({missing}). "
            "Set them in the environment or backend/.env (see .env.example)."
        ) from None
