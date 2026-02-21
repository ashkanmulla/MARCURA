"""
Configuration management using pydantic-settings.
Reads from environment variables and .env file.
"""
from pydantic_settings import BaseSettings
from pydantic import Field
from pathlib import Path
from functools import lru_cache


class Settings(BaseSettings):
    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_version: str = "1.0.0"

    # LLM
    llm_provider: str = "ollama"  # ollama | openai | gemini
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:latest"
    openai_api_key: str = ""
    gemini_api_key: str = ""

    # Embeddings
    embedding_model: str = "all-MiniLM-L6-v2"

    # Storage
    index_dir: Path = Path("./storage/indexes")
    cache_dir: Path = Path("./storage/cache")

    # Logging
    log_level: str = "INFO"

    # VAT
    default_vat_rate: float = 0.15

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
