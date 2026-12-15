from decimal import Decimal
from typing import Self

from pydantic import (
    EmailStr,
    Field,
    HttpUrl,
    PostgresDsn,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Use top level .env file (one level above ./backend/)
        env_file="../.env",
        env_ignore_empty=True,
        extra="ignore",
    )
    API_V1_STR: str = "/api/v1"
    UPLOAD_DIR: str = "/app/uploads"
    SECRET_KEY: str
    # 60 minutes * 24 hours * 8 days = 8 days
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    FRONTEND_HOST: str = "http://127.0.0.1:8000"

    PROJECT_NAME: str
    MODEL_PROVIDER: str | None = None
    MODEL_NAME: str | None = None
    MODEL_INPUT_CNY_PER_MILLION: Decimal | None = None
    MODEL_OUTPUT_CNY_PER_MILLION: Decimal | None = None
    MODEL_MAX_OUTPUT_TOKENS: int = 4096
    MODEL_TIMEOUT_SECONDS: int = 60
    MODEL_EVALUATION_AUTHORIZED: bool = False
    MODEL_EVALUATION_CANDIDATES: dict[str, dict] = {}
    MODEL_SELECTION_VERIFIED: bool = False
    MODEL_CALLS_AUTHORIZED: bool = False
    MODEL_PRICE_SOURCE: str | None = None
    MODEL_PRICE_VERIFIED_ON: str | None = None
    DASHSCOPE_API_KEY: str | None = Field(default=None, repr=False)
    BAILIAN_WORKSPACE_ID: str | None = None
    BAILIAN_IPV4_ONLY: bool = False
    BAILIAN_WINDOWS_RELAY: bool = False
    DEEPSEEK_API_KEY: str | None = Field(default=None, repr=False)
    WORKER_API_TOKEN: str | None = Field(default=None, repr=False)
    SENTRY_DSN: HttpUrl | None = None
    DATABASE_URL: PostgresDsn

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _use_psycopg_driver(cls, value: str | PostgresDsn) -> str:
        database_url = str(value)
        for scheme in ("postgres://", "postgresql://"):
            if database_url.startswith(scheme):
                return database_url.replace(scheme, "postgresql+psycopg://", 1)
        return database_url

    EMAIL_TEST_USER: EmailStr = "test@example.com"
    FIRST_SUPERUSER: EmailStr | None = None
    FIRST_SUPERUSER_PASSWORD: str | None = None

    def _check_default_secret(self, var_name: str, value: str | None) -> None:
        if value == "changethis":
            message = (
                f'The value of {var_name} is "changethis", '
                "for security, please change it, at least for deployments."
            )
            raise ValueError(message)

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        self._check_default_secret("SECRET_KEY", self.SECRET_KEY)
        for host in self.DATABASE_URL.hosts():
            self._check_default_secret("DATABASE_URL password", host["password"])
        if bool(self.FIRST_SUPERUSER) != bool(self.FIRST_SUPERUSER_PASSWORD):
            raise ValueError("Both first administrator credentials are required for initialization")
        self._check_default_secret("FIRST_SUPERUSER_PASSWORD", self.FIRST_SUPERUSER_PASSWORD)

        return self


settings = Settings()  # type: ignore # ty: ignore[unused-ignore-comment]
