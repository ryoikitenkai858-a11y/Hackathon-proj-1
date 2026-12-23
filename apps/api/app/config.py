"""VidyaQuest API configuration via pydantic-settings.

All secrets come from environment / .env — never hardcode credentials.
Optional provider keys degrade gracefully (see providers module warnings).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core infra
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/vidyaquest"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: Path = Path("./data/storage")

    # Tiered LLM routing (LiteLLM format)
    llm_heavy_model: str = "gemini/gemini-2.5-pro"
    llm_fast_model: str = "gemini/gemini-2.5-flash"
    vlm_model: str = "gemini/gemini-2.5-flash"
    gemini_api_key: str = ""
    openrouter_api_key: str = ""
    groq_api_key: str = ""
    openai_api_key: str = ""

    # Embeddings & reranker
    embedding_provider: str = "local_bgem3"
    embedding_model: str = "BAAI/bge-m3"
    reranker_provider: str = "local_bgem3"
    cohere_api_key: str = ""

    # Trusted academic web search (CRAG fallback)
    tavily_api_key: str = ""

    # Indic voice
    sarvam_api_key: str = ""

    # Observability (optional; no-op if blank)
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # App settings
    default_native_lang: str = "ta"
    allowed_origins: str = "http://localhost:3000"
    next_public_api_url: str = "http://localhost:8000"
    app_name: str = "VidyaQuest"

    # Phase 5/6 artifact dirs (relative paths resolve against the repo root)
    seed_pdfs_dir: Path = Path("data/seed_pdfs")
    evals_results_dir: Path = Path("evals/results")

    @property
    def repo_root(self) -> Path:
        # apps/api/app/config.py -> repo root
        return Path(__file__).resolve().parents[3]

    def resolve_dir(self, path: Path) -> Path:
        return path if path.is_absolute() else self.repo_root / path

    @property
    def allowed_origin_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def qdrant_headers(self) -> dict[str, str]:
        return {"api-key": self.qdrant_api_key} if self.qdrant_api_key else {}


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
