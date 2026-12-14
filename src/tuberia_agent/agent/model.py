"""The chat model, through OpenRouter."""

import httpx
from langchain_openrouter import ChatOpenRouter
from openrouter.errors import NoResponseError, OpenRouterError
from openrouter.utils import RetryConfig
from pydantic import SecretStr

from tuberia_agent.deadline import TotalDeadline

REQUEST_TIMEOUT_MS = 60_000
_TRANSIENT = {408, 429}


def build_model(name: str, api_key: SecretStr, *, effort: str) -> ChatOpenRouter:
    model = ChatOpenRouter(
        model_name=name,
        api_key=api_key,
        timeout=REQUEST_TIMEOUT_MS,
        app_title="TuberIA Research",
        reasoning={"effort": effort},
        # Only providers that honour every parameter. No temperature: the default model does not accept one.
        openrouter_provider={"require_parameters": True},
    )
    # `max_retries` is a time budget here, and 0 does not turn retries off. The agent retries instead.
    no_retries = RetryConfig("none", None, False)  # type: ignore[arg-type]
    model.client.sdk_configuration.retry_config = no_retries
    # The SDK takes no transport from LangChain, so it is replaced here. A test notices if this stops working.
    http: httpx.Client = model.client.sdk_configuration.client
    http._transport = TotalDeadline(http._transport, REQUEST_TIMEOUT_MS / 1000)
    return model


def is_refused(error: Exception) -> bool:
    """The key is wrong or has no credit. Asking again never helps."""
    return isinstance(error, OpenRouterError) and error.status_code in (401, 402, 403)


def is_transient(error: Exception) -> bool:
    """Worth asking again: the network, a busy provider or a server error. Never a refused key or credit."""
    if isinstance(error, OpenRouterError):
        return error.status_code in _TRANSIENT or error.status_code >= 500
    return isinstance(error, httpx.TransportError | NoResponseError)
