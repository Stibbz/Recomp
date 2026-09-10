from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str = "sqlite+aiosqlite:////data/app.db"
    photo_root: str = "/data/photos"
    static_root: str = "static"

    # Identity headers, injected by Authentik's outpost via Traefik forward-auth.
    # Names confirmed against traefik/rules/cloudserver/middlewares.yml.
    authentik_username_header: str = "X-authentik-username"
    authentik_email_header: str = "X-authentik-email"

    #: Defaults to False so that running this container with a published port,
    #: outside the Traefik middleware chain, fails loudly instead of silently
    #: exposing both users' data to anyone who can forge a header.
    trust_auth_headers: bool = False
    #: Only consulted when trust_auth_headers is False, for local development.
    dev_username: str | None = None

    #: A weigh-in before this local hour belongs to the previous day (§5.1).
    day_rollover_hour: int = 4
    #: Raw ingest payloads retained per user, beyond every non-ok payload (§5.2).
    ingest_raw_retention: int = 20
    #: Silence longer than this raises the staleness banner (§5.5).
    ingest_stale_after_hours: int = 48

    #: Development aid, off in normal operation: exposes the test-dataset
    #: controls on the Data tab and the endpoints behind them. Turning it off
    #: also forces any account still toggled into its sandbox back to real data,
    #: so the switch can never strand someone in a dataset they cannot leave.
    sandbox_enabled: bool = False

    def validate_auth_posture(self) -> None:
        if not self.trust_auth_headers and not self.dev_username:
            raise RuntimeError(
                "TRUST_AUTH_HEADERS is false and no DEV_USERNAME is configured. "
                "Behind Traefik set TRUST_AUTH_HEADERS=true; for local work set "
                "DEV_USERNAME. Refusing to start rather than serve unidentified "
                "requests."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
