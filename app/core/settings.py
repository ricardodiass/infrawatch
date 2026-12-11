from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "InfraWatch"
    app_env: Literal["development", "testing", "production"] = "development"
    app_debug: bool = False

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://infrawatch:CHANGE_ME@127.0.0.1:5435/infrawatch"
    )
    api_key: SecretStr = SecretStr("")

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        raw_key = value.get_secret_value()

        if raw_key and (
            len(raw_key) != 64
            or any(
                character not in "0123456789abcdefABCDEF"
                for character in raw_key
            )
        ):
            raise ValueError(
                "API_KEY must be a 64-character hexadecimal string. "
                "Generate it with 'openssl rand -hex 32'."
            )

        return value

    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    metrics_port: int = Field(default=9100, ge=1, le=65535)
    metrics_host: str = "127.0.0.1"
    agent_collection_interval_seconds: int = Field(
        default=15,
        ge=1,
        le=3600,
    )

    monitor_allowed_hosts: str = ""
    monitor_allow_private_networks: bool = False
    monitor_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=60,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
