from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.

    Settings can be overridden by setting environment variables with the same name.
    For example, to set the API token, set the PERSEUS_API_TOKEN environment variable.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Andromeda Configuration
    andromeda_url: str = "http://andromeda.localhost:6173"
    andromeda_profile_path: str = "/profile"

    # PERSEUS API Configuration
    perseus_api_token: str = "perseus_api_key"
    perseus_base_url: str = "http://perseus.localhost"
    perseus_request_timeout: int = 15  # timeout in seconds for requests to Perseus API
    allowed_endpoints_config_path: str = "allowed_endpoints.json"

    # FastAPI Configuration
    fastapi_root_path: str = "/gateway"

    # Session Configuration
    session_cookie_name: str = "perseus_session"
    session_cookie_samesite: Literal["lax", "strict", "none"] | None = (
        "lax"  # could also be "strict"
    )
    session_cookie_secure: bool = True
    session_cookie_domain: str | None = None
    session_ttl_seconds: int = Field(
        default=86400, description="Session lifetime in seconds"
    )
    session_secret_key: str = "perseus_session_secret"

    # Keycloak Configuration
    keycloak_url: str = "http://localhost:8080"
    keycloak_realm: str = "pc2"
    keycloak_client_id: str = "perseus-gateway"
    keycloak_client_secret: str = "perseus-gateway-secret"
    keycloak_consolidate_ldap_accounts: bool = False

    # Database Configuration
    database_url: str = "sqlite:///./perseus_gateway.db"

    # rate limiting
    rate_limit_per_minute: int = 5

    # cache
    cache_expire_seconds: int = 60
    validate_cache_seconds: int = 5

    # Login Options
    login_options: str = "KEYCLOAK"
    login_options_path: str = "login_options.json"
    username_safe_idp: str = "ldap"


# Global settings instance
settings = Settings()
