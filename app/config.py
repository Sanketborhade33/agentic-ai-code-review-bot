"""Application settings, loaded from environment variables and an optional .env file."""

from functools import lru_cache

from pydantic import Field, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_PREFIX = "your_"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    groq_api_key: str = Field(..., description="Groq API key (required)")
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    qdrant_url: str | None = None
    qdrant_api_key: str | None = None

    github_token: str | None = None
    github_webhook_secret: str = Field(..., description="Webhook HMAC secret (required)")

    skip_drafts: bool = True
    chunk_token_budget: int = Field(6000, ge=500)
    min_confidence: float = Field(0.5, ge=0.0, le=1.0)
    max_fixes: int = Field(3, ge=0)
    ledger_path: str = "review_ledger.sqlite3"
    log_level: str = "INFO"

    @field_validator("groq_api_key", "github_webhook_secret")
    @classmethod
    def _reject_missing_or_placeholder(cls, value: str, info: ValidationInfo) -> str:
        if not value.strip() or value.startswith(PLACEHOLDER_PREFIX):
            raise ValueError(f"{(info.field_name or '').upper()} is empty or still a placeholder")
        return value

    @field_validator("qdrant_url", "qdrant_api_key", "github_token", mode="before")
    @classmethod
    def _blank_to_none(cls, value: object) -> object:
        # `.env.example` ships empty optional values such as `QDRANT_API_KEY=`.
        if isinstance(value, str) and not value.strip():
            return None
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once, or exit with a readable message listing the problems."""
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise SystemExit(
            f"Configuration error ({problems}). Set the values in .env or the environment."
        ) from None
