"""Settings, read from the environment or a local .env file."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    openrouter_api_key: SecretStr | None = None
    agent_model: str = "openai/gpt-6-luna"
    agent_effort: Literal["none", "low", "medium", "high"] = "low"
    """How much the agent model thinks. Always sent, so a provider default can not change it."""
    judge_model: str = "typesafe/jev-1.14"
    judge_threshold: float = Field(default=0.8, ge=0, le=1)

    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://cloud.langfuse.com"

    share_traces: bool = False
    """Give every snapshot run a public trace link. A live account is never shared."""

    tuberia_mcp_url: str | None = None
    tuberia_api_key: SecretStr | None = None
    tuberia_preview_key: SecretStr | None = None
    """Only while the TuberIA site is a private preview."""

    app_access_code: SecretStr | None = None
    """When set, the web app asks for it before running the agent or recording a review."""

    semantic_search: bool = True
    """Off means word search only, without loading the embedding model."""

    data_dir: Path = Path("data")
    briefs_dir: Path = Path("var/briefs")

    @property
    def tracing_enabled(self) -> bool:
        return self.langfuse_public_key is not None and self.langfuse_secret_key is not None

    @property
    def live(self) -> bool:
        return self.tuberia_mcp_url is not None and self.tuberia_api_key is not None
