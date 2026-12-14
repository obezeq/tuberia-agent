"""Settings that protect a visitor: where a key may be sent, and what is off unless someone turns it on."""

from typing import Any

import pytest
from pydantic import ValidationError

from tuberia_agent.config import Settings


@pytest.fixture(autouse=True)
def nothing_from_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def settings(**changes: Any) -> Settings:
    return Settings(_env_file=None, **changes)


def test_keys_go_to_tuberia_unless_the_deployment_says_otherwise(monkeypatch: pytest.MonkeyPatch) -> None:
    assert settings().tuberia_mcp_url == "https://tuberia.app/mcp"
    monkeypatch.setenv("TUBERIA_MCP_URL", "")
    assert settings().tuberia_mcp_url == "https://tuberia.app/mcp"


@pytest.mark.parametrize(
    "address",
    ["https://library.test/mcp", "http://localhost:8000/mcp", "http://127.0.0.1:9/mcp", "http://[::1]:9/mcp"],
)
def test_https_or_this_machine_is_accepted(address: str) -> None:
    assert settings(tuberia_mcp_url=address).tuberia_mcp_url == address


@pytest.mark.parametrize(
    "address",
    [
        "http://tuberia.app/mcp",
        "http://localhost.evil.test/mcp",
        "http://localhost@evil.test/mcp",
        "https://user:secret@library.test/mcp",
        "ftp://library.test/mcp",
        "tuberia.app/mcp",
        "https:///mcp",
        "https://[broken/mcp",
    ],
)
def test_any_other_address_is_refused_without_repeating_it(address: str) -> None:
    with pytest.raises(ValidationError) as caught:
        settings(tuberia_mcp_url=address)
    assert "TUBERIA_MCP_URL" in str(caught.value)
    assert "secret" not in str(caught.value)


def test_the_demo_is_closed_and_the_runs_are_limited_by_default() -> None:
    assert settings().app_access_code is None
    assert settings().demo_without_code is False
    assert settings().runs_per_account_per_day == 10
    assert settings().runs_per_day == 100


def test_only_the_key_turns_on_the_live_library_of_the_command_line() -> None:
    assert settings().live is False
    assert settings(tuberia_api_key="k").live is True
