from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings, read from the environment (see .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "production" turns on guards: for example the as-of date override below is refused.
    app_env: Literal["development", "test", "production"] = "development"

    database_url: str = "postgresql+psycopg://intake:intake@localhost:5432/intake"
    cors_origins: str = "http://localhost:3000"
    storage_dir: str = "./storage"
    anthropic_api_key: str = ""
    extraction_model: str = "claude-sonnet-5"
    bank_encryption_key: str = ""

    # Auth (interim static token until real login in M8). Empty means all protected routes refuse.
    api_token: str = ""
    default_tenant_id: str = "00000000-0000-4000-8000-00000000d3a0"

    # Reviewer login (M8): one demo user. Empty password or secret means nobody can log in.
    reviewer_username: str = "reviewer"
    reviewer_password: str = ""
    session_secret: str = ""
    session_ttl_s: int = Field(default=8 * 3600, ge=60)
    # Proxies (the web server) whose X-Forwarded-For is believed, e.g. "172.16.0.0/12". Empty: none,
    # and the login throttle then sees the web server as the only client.
    trusted_proxies: str = ""

    # Accounting hand-off (Project B). Creates draft bills only; a person approves them in the
    # accounting system. "mock" is an in-memory stand-in: no network, nothing real is contacted.
    accounting_provider: Literal["mock", "xero"] = "mock"
    # Fernet key for the stored OAuth tokens. Separate from the bank key. Empty: no connecting.
    accounting_encryption_key: str = ""
    # JSON: tax rate in basis points -> the accounting system's tax type, e.g. {"1000": "INPUT"}.
    # A rate that is not listed stops the handoff; nothing is guessed.
    accounting_tax_types: str = ""
    xero_client_id: str = ""
    xero_client_secret: str = ""
    xero_redirect_uri: str = ""
    # Broad or granular, depending on when the Xero app was created: set what the app was given.
    xero_scopes: str = "offline_access accounting.transactions accounting.contacts.read"
    # Only needed when the sign-in grants access to more than one organisation.
    xero_organisation_id: str = ""

    # Ingestion limits (playbook §6.1)
    max_upload_bytes: int = 15 * 1024 * 1024
    max_pages: int = 10
    render_dpi: int = 200
    max_image_pixels: int = 25_000_000

    # Which model backend reads invoices. "ollama" and "openrouter" are optional, demo/manual-
    # testing-only backends (never the reference build the eval report is based on). "recorded"
    # replays saved answers from RECORDED_DIR (browser tests and CI; never production).
    llm_provider: Literal["anthropic", "ollama", "openrouter", "recorded"] = "anthropic"
    recorded_dir: str = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_num_ctx: int = 8192
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Extraction (playbook §6.2). Money is Decimal dollars here, integer micros everywhere else.
    extraction_prompt_version: str = "v1"
    extract_max_output_tokens: int = 8000
    extract_max_input_tokens: int = 100_000
    extract_timeout_s: float = 120.0
    daily_spend_cap_usd: Decimal = Decimal("5")  # 0 pauses all extraction
    extract_not_configured_retry_s: int = 300
    field_confidence_min: Decimal = Decimal("0.8")  # playbook §6.3

    # Validation (M4). The rule settings (tolerances, age limit) live in each tenant's settings.
    # A fixed "as of" date for the date checks; empty means today. Keeps tests and demos stable.
    validation_today: date | None = None

    # Duplicate check (M5): wait for earlier invoices that are not read yet, then give up waiting.
    dedupe_poll_s: int = Field(default=10, ge=1)
    dedupe_max_wait_s: int = Field(default=300, ge=1)

    # 3-way match (M6): wait for earlier invoices that are not read or matched yet, then give up.
    match_poll_s: int = Field(default=10, ge=1)
    match_max_wait_s: int = Field(default=300, ge=1)

    # Job queue
    job_max_attempts: int = 3
    job_backoff_base_s: int = 10
    job_backoff_cap_s: int = 600
    job_visibility_timeout_s: int = 300
    worker_poll_interval_s: float = 2.0

    @model_validator(mode="after")
    def _reviewer_login_is_sound(self) -> "Settings":
        from intake.api.auth import parse_networks  # a bad address fails at start-up, not at login

        parse_networks(self.trusted_proxies)
        name = self.reviewer_username.strip()
        if not name or name.lower() == "system":  # "system" is who the pipeline acts as
            raise ValueError("REVIEWER_USERNAME must be a real name and not 'system'")
        if self.reviewer_password and len(self.reviewer_password) < 8:
            raise ValueError("REVIEWER_PASSWORD must be at least 8 characters")
        if self.session_secret and len(self.session_secret) < 16:
            raise ValueError("SESSION_SECRET must be at least 16 characters")
        return self

    @model_validator(mode="after")
    def _no_date_override_in_production(self) -> "Settings":
        if self.app_env == "production" and self.validation_today is not None:
            raise ValueError("VALIDATION_TODAY must not be set when APP_ENV=production")
        return self

    @model_validator(mode="after")
    def _no_recorded_answers_in_production(self) -> "Settings":
        if self.app_env == "production" and self.llm_provider == "recorded":
            raise ValueError("LLM_PROVIDER=recorded must not be used when APP_ENV=production")
        return self

    @property
    def daily_spend_cap_micros(self) -> int:
        return int(self.daily_spend_cap_usd * 1_000_000)


@lru_cache
def get_settings() -> Settings:
    return Settings()
