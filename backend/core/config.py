"""Environment-based application configuration without secret leakage."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.domain.common import OperatingMode


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    veritas_operating_mode: OperatingMode = OperatingMode.SYNTHETIC_TWIN
    veritas_database_url: str = (
        "postgresql+psycopg://veritas:veritas_dev_password@localhost:5432/veritas_erp"
    )
    veritas_test_database_url: str = ""

    # SAP Business Accelerator Hub Sandbox (read-only)
    sap_sandbox_base_url: str = "https://sandbox.api.sap.com/s4hanacloud"
    sap_sandbox_api_key: SecretStr | None = None
    sap_sandbox_rate_limit_rps: float = Field(default=2.0, gt=0.0, le=20.0)
    sap_timeout_seconds: float = Field(default=15.0, gt=0.5, le=120.0)

    # SAP Live Tenant (write-disabled by default)
    sap_live_base_url: str = ""
    sap_live_auth_type: Literal["oauth2", "basic"] = "oauth2"
    sap_live_client_id: str = ""
    sap_live_client_secret: SecretStr | None = None
    sap_live_token_url: str = ""
    veritas_allow_sap_writes: bool = False

    # Logging
    veritas_log_level: str = "INFO"
    veritas_log_json: bool = True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
