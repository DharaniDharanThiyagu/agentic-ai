from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    app_name: str = "Enterprise Agentic AI"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    debug: bool = True
    database_url: str = (
        "postgresql+asyncpg://postgres:postgrespassword@localhost:5432/agentic_ai"
    )
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    enable_prompt_guard_model: bool = False  # Set True to also call meta-llama/llama-prompt-guard-2-86m
    prompt_guard_model: str = "meta-llama/llama-prompt-guard-2-86m"
    redis_url: str = "redis://localhost:6379/0"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    cache_ttl_seconds: int = 300
    llm_api_key: str = ""
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"
    seed_token: str = ""
    admin_api_token: str = ""
    rag_top_k: int = 4
    rag_min_similarity: float = 0.25
    rag_retrieval_strategy: str = "hybrid"
    rag_candidate_limit: int = 20
    rag_rrf_k: int = 60
    rag_semantic_cache_ttl_seconds: int = 300
    rag_semantic_cache_threshold: float = 0.92
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "enterprise-agentic-ai"
    jwt_audience: str = "enterprise-agentic-ai-users"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    secure_cookies: bool = False
    bootstrap_token: str = ""
    file_storage_root: str = "uploads"
    max_upload_size_bytes: int = 25 * 1024 * 1024

    model_config = SettingsConfigDict(
        env_file=ROOT_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()