from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./rackline.db"
    extraction_provider: Literal["replay", "anthropic", "openai"] = "replay"
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    data_dir: Path = Path("data")
    replay_source: Literal["anthropic", "openai", "fixture"] = "fixture"
    anthropic_model: str = "claude-sonnet-4-6"
    openai_model: str = "gpt-4.1-mini"
    agent_provider: Literal["replay", "openai"] = "replay"
    demo_mode: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
