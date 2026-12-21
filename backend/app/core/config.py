from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Enterprise Agentic AI"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    debug: bool = True
    database_url: str = "postgresql+asyncpg://postgres:Hitman%4045@localhost:5433/agentic_ai"
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384


    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()