from pydantic_settings import BaseSettings
from pydantic import EmailStr, Field, SecretStr, field_validator
from typing import List
from urllib.parse import urlsplit
import os


class Settings(BaseSettings):
    # App
    APP_ENV: str = "development"
    APP_NAME: str = "PropertyHub"
    APP_VERSION: str = "1.0.0"

    # Server
    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000

    # Security
    SECRET_KEY: str = "dev-secret-key-change-in-production"
    JWT_SECRET_KEY: str = "dev-jwt-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_EXPIRE_DAYS: int = 7

    # Startup account provisioning
    BOOTSTRAP_ACCOUNTS: bool = False
    BOOTSTRAP_SUPERADMIN_EMAIL: EmailStr = "superadmin@propertyhub.dev"
    BOOTSTRAP_OWNER_EMAIL: EmailStr = "owner@propertyhub.dev"
    BOOTSTRAP_TENANT_EMAIL: EmailStr = "tenant@propertyhub.dev"
    BOOTSTRAP_SUPERADMIN_PASSWORD: SecretStr | None = None
    BOOTSTRAP_OWNER_PASSWORD: SecretStr | None = None
    BOOTSTRAP_TENANT_PASSWORD: SecretStr | None = None

    # MongoDB
    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DATABASE: str = "propertyhub"

    # Redis
    REDIS_URL: str = "redis://localhost:6379"

    # File Storage
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 10

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # Central WhatsApp integration (server-level emergency stop; org-level feature_whatsapp controls entitlement)
    WHATSAPP_DELIVERY_ENABLED: bool = False
    WHATSAPP_API_BASE_URL: str = "https://bot.skillscanjobs.site/api/v1/integrations/"
    WHATSAPP_MASTER_KEY: SecretStr | None = None
    WHATSAPP_SYNC_INTERVAL_SECONDS: int = Field(default=300, ge=30, le=86400)

    @field_validator("WHATSAPP_API_BASE_URL")
    @classmethod
    def whatsapp_https_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("WhatsApp API base URL must be an HTTPS URL without credentials, query, or fragment")
        return value.rstrip("/") + "/"

    WHATSAPP_SEND_HOUR: int = Field(default=9, ge=0, le=23)

    # Email
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_TLS: bool = True
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = "PropertyHub <noreply@propertyhub.app>"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
