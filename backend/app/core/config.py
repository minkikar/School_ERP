from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    app_database_url: str
    platform_database_url: str
    owner_database_url: str
    redis_url: str
    secret_key: SecretStr
    public_url: str = "http://localhost:4300"

    access_token_minutes: int = 15
    refresh_token_days: int = 14
    invite_days: int = 7

    s3_endpoint: str = "storage:8333"
    s3_access_key: str = ""
    s3_secret_key: SecretStr = SecretStr("")
    s3_bucket: str = "satrika-files"
    max_upload_mb: int = 25
    max_video_mb: int = 200

    smtp_host: str = "mail"
    smtp_port: int = 1025
    mail_from: str = "Satrika <no-reply@satrika.example>"

    sms_provider: str = "local"
    whatsapp_provider: str = "local"
    push_provider: str = "local"
    payment_provider: str = "local"
    demo_password: SecretStr = SecretStr("")

    @property
    def is_test(self) -> bool:
        return self.environment == "test"

    @property
    def cookie_secure(self) -> bool:
        return self.public_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
