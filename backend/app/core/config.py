from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", extra="ignore", hide_input_in_errors=True
    )

    app_environment: Literal["development", "test", "demo"] = "development"
    database_url: SecretStr
    readiness_timeout_seconds: float = Field(default=3, gt=0, le=10)
    auth_signing_key: SecretStr | None = Field(default=None, min_length=32)
    auth_origin: str = "http://localhost:3000"
    axi_enabled: bool = False
    axi_voice_enabled: bool = False
    axi_voice_confirmation_enabled: bool = False
    sarvam_api_key: SecretStr | None = None
    axi_speech_calls_per_minute: int = Field(default=8, ge=1, le=60)
    llm_provider: Literal["groq", "openai_compatible"] = "groq"
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = Field(default=None, min_length=1)
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_top_p: float | None = Field(default=None, gt=0, le=1)
    llm_top_k: int | None = Field(default=None, gt=0)
    llm_max_tokens: int = Field(default=800, ge=1, le=8192)
    llm_timeout_seconds: float = Field(default=20, gt=0, le=45)
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-20b"
    axi_local_turns_per_minute: int = Field(default=30, ge=1, le=300)
    axi_turns_per_minute: int = Field(default=4, ge=1, le=60)
    axi_groq_calls_per_minute: int = Field(default=12, ge=1, le=120)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        validate_async_dsn(value.get_secret_value())
        return value


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", extra="ignore", hide_input_in_errors=True
    )

    migration_database_url: SecretStr

    @field_validator("migration_database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        validate_async_dsn(value.get_secret_value())
        return value


def validate_async_dsn(value: str) -> None:
    try:
        url = PostgresDsn(value)
    except ValueError:
        raise ValueError("Expected a PostgreSQL URL using asyncpg") from None
    if url.scheme != "postgresql+asyncpg" or not url.path or url.path == "/":
        raise ValueError("Expected a postgresql+asyncpg URL with a database name")
