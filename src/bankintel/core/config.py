from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BANKINTEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        frozen=True,
        hide_input_in_errors=True,
    )

    app_name: str = "BankIntel AI"
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    api_version: str = "v1"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    db_host: Annotated[str, Field(min_length=1)] = "127.0.0.1"
    db_port: Annotated[int, Field(ge=1, le=65535)] = 5433
    db_name: Annotated[str, Field(min_length=1)] = "bankintel"
    db_user: Annotated[str, Field(min_length=1)] = "bankintel"
    db_password: SecretStr | None = None
    db_connect_timeout: Annotated[int, Field(ge=2, le=60)] = 3
    db_pool_size: Annotated[int, Field(ge=1)] = 5
    db_max_overflow: Annotated[int, Field(ge=0)] = 5
    db_pool_timeout: Annotated[float, Field(gt=0, le=60)] = 3
    live_profile: Path | None = None
    live_artifacts: Path | None = None
    live_models: Path | None = None
    live_origin: Literal["http://127.0.0.1:3000", "http://127.0.0.1:3417"] = "http://127.0.0.1:3000"
    live_analyst_secret: SecretStr | None = None
    live_reviewer_secret: SecretStr | None = None

    @model_validator(mode="after")
    def live_operator_configuration(self) -> Self:
        if self.live_profile is not None:
            secrets = (self.live_analyst_secret, self.live_reviewer_secret)
            if (
                self.environment not in {"development", "test"}
                or self.live_artifacts is None
                or any(value is None or len(value.get_secret_value()) < 24 for value in secrets)
                or self.live_analyst_secret == self.live_reviewer_secret
            ):
                raise ValueError("Live mode requires local operator paths and distinct credentials")
        return self

    @model_validator(mode="after")
    def validate_production_settings(self) -> Self:
        if self.environment != "production":
            return self
        if self.debug:
            raise ValueError("Debug mode cannot be enabled in production")
        if self.db_user.strip().lower() in {"", "bankintel", "postgres"}:
            raise ValueError("Production requires a dedicated database username")
        if self.db_password is None or len(self.db_password.get_secret_value().strip()) < 16:
            raise ValueError("Production requires a database password of at least 16 characters")
        return self

    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value() if self.db_password is not None else None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
