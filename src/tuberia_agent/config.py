"""Settings, read from the environment or a local .env file."""

from contextlib import suppress
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_THIS_MACHINE = ("localhost", "127.0.0.1", "::1")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )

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

    tuberia_mcp_url: str = "https://tuberia.app/mcp"
    """Where every TuberIA key is sent. Only the deployment sets it, never a visitor."""
    tuberia_api_key: SecretStr | None = None
    """Makes the command line read this live account. The web app never uses it: a visitor brings a key."""
    tuberia_preview_key: SecretStr | None = None
    """Only while the TuberIA site is a private preview."""

    account_changes: bool = False
    """Let connected people follow channels and summarize videos from the app, confirming each change."""

    app_access_code: SecretStr | None = None
    """Opens the demo in the web app. Separate several codes with commas. Without one the demo is closed."""
    demo_without_code: bool = False
    """For local development: open the demo when there is no code."""

    runs_per_account_per_day: int = Field(default=10, ge=0)
    runs_per_day: int = Field(default=100, ge=0)
    """Runs of the whole web app, in memory. Every run spends the credit of the OpenRouter key."""

    semantic_search: bool = True
    """Off means word search only, without loading the embedding model."""

    data_dir: Path = Path("data")
    briefs_dir: Path = Path("var/briefs")

    @field_validator("tuberia_mcp_url")
    @classmethod
    def _safe_for_a_key(cls, address: str) -> str:
        """A key is only sent encrypted, or to this machine."""
        with suppress(ValueError):
            parts = urlsplit(address)
            safe = parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _THIS_MACHINE)
            if parts.hostname and safe and "@" not in parts.netloc:
                return address
        raise ValueError("TUBERIA_MCP_URL must start with https://, or be http:// on localhost.")

    @property
    def tracing_enabled(self) -> bool:
        return self.langfuse_public_key is not None and self.langfuse_secret_key is not None

    @property
    def live(self) -> bool:
        """The library of the command line is the account of `tuberia_api_key`, not the snapshot."""
        return self.tuberia_api_key is not None
