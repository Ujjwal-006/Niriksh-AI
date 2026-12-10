from functools import lru_cache
import logging
from pathlib import Path
from typing import Annotated
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent

DEFAULT_INSECURE_SECRETS = {
    "change-me-in-production-use-64-char-random-secret",
    "replace-with-a-64-char-random-secret-before-production",
    "secret",
    "changeme",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Niriksh AI"
    APP_VERSION: str = "0.2.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_PREFIX: str = "/api"
    LOG_FORMAT: str = "text"  # text | json

    # Security & JWT
    SECRET_KEY: str = "change-me-in-production-use-64-char-random-secret"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    ALLOW_ROLE_SELF_ASSIGN: bool = True

    # Rate Limiting (Phase 6)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_RPM: int = 240
    RATE_LIMIT_AUTH_RPM: int = 40
    WS_RATE_LIMIT_MPS: int = 60

    # Database (PostgreSQL + pgvector in Docker/prod; SQLite supported for local dev/tests)
    DATABASE_URL: str = "sqlite:///./pulsedesk.db"
    AUTO_CREATE_TABLES: bool = True
    BACKUP_DIR: str = "./backups"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # CORS
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # AI Provider Configuration (Phases 2-6)
    LLM_PROVIDER: str = "auto"
    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    AUTO_REPLY_ENABLED: bool = True
    AUTO_REPLY_DELAY_SECONDS: float = 10.0
    AUTO_REPLY_GUARANTEED_FALLBACK: bool = True
    HYBRID_RAG_PRELOADED_THRESHOLD: float = 0.48
    HYBRID_RAG_PARTIAL_THRESHOLD: float = 0.24
    HYBRID_RAG_SAVE_UNIQUE_CANDIDATES: bool = True
    EMBEDDING_PROVIDER: str = "auto"  # auto | sentence_transformers | deterministic_fallback
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    EMBEDDING_ALLOW_DOWNLOAD: bool = False

    # Voice STT & TTS Configuration (Phase 6 + Gnani Live Mic)
    STT_PROVIDER: str = "auto"  # auto | gnani | deepgram | openai_whisper | dev_fallback
    DEEPGRAM_API_KEY: str = ""
    DEEPGRAM_MODEL: str = "nova-2"
    GNANI_API_KEY: str = ""
    GNANI_API_BASE: str = "https://api.vachana.ai"
    GNANI_ASR_MODEL: str = "prisma-v3.0"
    GNANI_ASR_LANGUAGE: str = "hi-IN"
    GNANI_ASR_FORMAT: str = "transliterate"
    GNANI_TTS_MODEL: str = "timbre-v3.0"
    GNANI_TTS_VOICE: str = "Shivani"
    GNANI_TTS_LANGUAGE: str = "auto"
    GNANI_TTS_SPEED: float = 1.0
    MAX_KNOWLEDGE_FILE_BYTES: int = 10 * 1024 * 1024

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(v) for v in value]
        return ["http://localhost:3000"]

    def validate_secrets(self) -> None:
        """Verify secret hygiene; enforce strong secrets when ENVIRONMENT == production."""
        is_default = self.SECRET_KEY.strip() in DEFAULT_INSECURE_SECRETS or len(self.SECRET_KEY.strip()) < 32
        if is_default:
            if self.ENVIRONMENT.lower() == "production":
                raise RuntimeError(
                    "Refusing to start in production with default or short SECRET_KEY (<32 chars)"
                )
            logger.warning(
                "Using development SECRET_KEY; set a 64-char random SECRET_KEY before production deployment."
            )

    def masked_secrets_status(self) -> dict:
        """Return safe configuration status without exposing any raw secret values."""
        return {
            "secret_key_configured": self.SECRET_KEY.strip() not in DEFAULT_INSECURE_SECRETS
            and len(self.SECRET_KEY.strip()) >= 32,
            "openai_configured": bool(self.OPENAI_API_KEY.strip()),
            "gemini_configured": bool(self.GEMINI_API_KEY.strip()),
            "deepgram_configured": bool(self.DEEPGRAM_API_KEY.strip()),
            "gnani_configured": bool(self.GNANI_API_KEY.strip()),
            "allow_role_self_assign": self.ALLOW_ROLE_SELF_ASSIGN,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
