"""A visitor's key against a server on this machine: what opens, what does not, and what is left behind."""

import gc
import logging
from collections.abc import Iterator
from threading import Thread
from threading import enumerate as running_threads
from time import monotonic, sleep
from typing import Any

import pytest
from account_server import ANA, LUIS, AccountServer, Empty, Problem, Refuses, account, account_server, key
from library_fakes import http_server
from pydantic import SecretStr
from starlette.applications import Starlette
from starlette.responses import HTMLResponse
from starlette.routing import Route

from tuberia_agent.bootstrap import build_connector, build_parts
from tuberia_agent.config import Settings
from tuberia_agent.connection import Account, ConnectionRefused, Connector, Reason

NO_MCP, OVER_LIMIT, BUSY, BUSY_TOOL = key("nomcp"), key("over"), key("busy"), key("busytool")
NO_CHANNELS, NO_SUMMARIES = key("nochannels"), key("nosummaries")
WORDS_ONLY, EMPTY = key("words"), key("empty")


@pytest.fixture(scope="module")
def server() -> Iterator[AccountServer]:
    ana = account("Ana")
    accounts: dict[str, Any] = {
        ANA: ana,
        LUIS: account("Luis"),
        WORDS_ONLY: account("Words", by_meaning=False),
        EMPTY: Empty(),
        NO_CHANNELS: Refuses("INSUFFICIENT_SCOPE", only=("channels",), otherwise=ana),
        NO_SUMMARIES: Refuses("INSUFFICIENT_SCOPE", only=("latest",), otherwise=ana),
        BUSY_TOOL: Refuses("RATE_LIMITED", "Too many requests. Retry in 17 s."),
        NO_MCP: Problem(403, {"code": "FEATURE_NOT_IN_PLAN", "detail": "No MCP."}),
        OVER_LIMIT: Problem(403, {"code": "RESOURCE_OVER_PLAN_LIMIT", "detail": "Too many keys."}),
        BUSY: Problem(429, {"code": "RATE_LIMITED", "detail": "Slow down."}, {"Retry-After": "41"}),
    }
    with account_server(accounts) as running:
        yield running


def connector(url: str, **changes: Any) -> Connector:
    settings = Settings(_env_file=None, openrouter_api_key="test", tuberia_mcp_url=url, **changes)
    return build_connector(settings, build_parts(settings))


def refused(url: str, typed: str) -> ConnectionRefused:
    with pytest.raises(ConnectionRefused) as caught:
        connector(url).connect(SecretStr(typed))
    return caught.value


def test_a_key_opens_the_library_of_its_account(server: AccountServer) -> None:
    visitor = Account(connector(server.url))
    connection = visitor.connect(SecretStr(f"  {ANA}\n"))
    try:
        assert visitor.connection is connection
        assert connection.overview.info.mode == "live"
        titles = {channel.title for channel in connection.overview.info.channels}
        assert titles == {"Ana Talk Channel", "Ana Bridge Channel"}
        assert connection.overview.videos[0].title == "Ana: Why Rome lasted"
        assert connection.by_meaning
    finally:
        visitor.disconnect()


@pytest.mark.parametrize(
    ("typed", "reason", "wait"),
    [
        (key("nobody"), Reason.WRONG_KEY, None),
        (NO_MCP, Reason.NO_PLAN, None),
        (OVER_LIMIT, Reason.NO_PLAN, None),
        (NO_CHANNELS, Reason.MISSING_CHANNELS, None),
        (NO_SUMMARIES, Reason.MISSING_SUMMARIES, None),
        (BUSY, Reason.RATE_LIMITED, 41),
        (BUSY_TOOL, Reason.RATE_LIMITED, 17),
    ],
)
def test_a_refusal_says_why_at_once(
    server: AccountServer, typed: str, reason: Reason, wait: int | None
) -> None:
    started = monotonic()
    error = refused(server.url, typed)
    assert (error.reason, error.wait_sec) == (reason, wait)
    assert monotonic() - started < 5


@pytest.mark.parametrize(
    "typed", ["", "hello", "sk-or-v1-0123456789abcdef", "tbr_test_short", f"{ANA}\r\nX: y", f"{ANA[:-1]}ñ"]
)
def test_what_is_not_a_tuberia_key_is_never_sent(server: AccountServer, typed: str) -> None:
    before = len(server.requests)
    assert refused(server.url, typed).reason is Reason.NOT_A_KEY
    assert len(server.requests) == before


def test_a_site_that_is_down_or_not_open_yet_is_not_the_fault_of_the_key() -> None:
    assert refused("http://127.0.0.1:9/mcp", ANA).reason is Reason.UNREACHABLE
    for status in (200, 401, 403, 404, 503):

        async def closed(_: object, status: int = status) -> HTMLResponse:
            return HTMLResponse("<h1>Coming soon</h1>", status)

        with http_server(Starlette(routes=[Route("/mcp", closed, methods=["POST", "GET"])])) as url:
            assert refused(f"{url}/mcp", ANA).reason is Reason.UNREACHABLE, status


def test_an_account_without_search_by_meaning_still_opens(server: AccountServer) -> None:
    visitor = Account(connector(server.url))
    assert visitor.connect(SecretStr(WORDS_ONLY)).by_meaning is False
    visitor.disconnect()


def test_a_new_account_opens_empty(server: AccountServer) -> None:
    visitor = Account(connector(server.url))
    overview = visitor.connect(SecretStr(EMPTY)).overview
    assert (overview.info.channels, overview.videos) == ((), ())
    visitor.disconnect()


def test_a_word_search_setting_for_the_small_host_does_not_limit_a_visitor(server: AccountServer) -> None:
    """The model that uses the memory belongs to the snapshot. An account searches on its own server."""
    visitor = Account(connector(server.url, semantic_search=False))
    assert visitor.connect(SecretStr(ANA)).by_meaning
    visitor.disconnect()


def test_the_same_key_is_the_same_account_until_the_process_ends(server: AccountServer) -> None:
    one, other = connector(server.url), connector(server.url)
    names = []
    for opener, typed in ((one, ANA), (one, ANA), (one, LUIS), (other, ANA)):
        connection = opener.connect(SecretStr(typed))
        names.append(connection.account)
        connection.close()
    assert names[0] == names[1]
    assert len(set(names)) == 3
    assert ANA not in "".join(names)


def test_the_key_is_not_in_any_text_or_log(server: AccountServer, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    opener = connector(server.url, tuberia_preview_key="preview-secret")
    visitor = Account(opener)
    connection = visitor.connect(SecretStr(ANA))
    texts = [repr(each) for each in (opener, visitor, connection, connection.researcher, vars(connection))]
    visitor.disconnect()
    for typed in (NO_MCP, key("nobody"), NO_SUMMARIES):
        error = refused(server.url, typed)
        texts += [str(error), repr(error), repr(error.__cause__), repr(error.args)]
    everything = "\n".join([*texts, caplog.text])
    assert "tbr_test_" not in everything
    assert "preview-secret" not in everything
    assert server.requests[-1].get("x-preview-key") is None
    assert any(headers.get("x-preview-key") == "preview-secret" for headers in server.requests)


def settled(condition: Any) -> bool:
    end = monotonic() + 5
    while not condition() and monotonic() < end:
        gc.collect()
        sleep(0.05)
    return bool(condition())


def holds(secret: str) -> bool:
    """A SecretStr with the key is still alive somewhere in the process."""
    return any(isinstance(each, SecretStr) and each.get_secret_value() == secret for each in gc.get_objects())


def test_disconnecting_ends_the_session_and_forgets_the_key(server: AccountServer) -> None:
    threads = {thread.ident for thread in running_threads()}
    visitor = Account(connector(server.url))
    visitor.connect(SecretStr(ANA))
    assert holds(ANA), "the search below would find it"
    visitor.disconnect()
    assert visitor.connection is None
    assert settled(lambda: {thread.ident for thread in running_threads()} <= threads)
    assert settled(lambda: not holds(ANA))


def test_a_session_that_ends_while_connecting_keeps_nothing(server: AccountServer) -> None:
    visitor = Account(connector(server.url))
    visitor.release()
    with pytest.raises(ConnectionRefused):
        visitor.connect(SecretStr(ANA))
    assert visitor.connection is None


def test_connecting_again_closes_the_account_before(server: AccountServer) -> None:
    visitor = Account(connector(server.url))
    first = visitor.connect(SecretStr(ANA))
    second = visitor.connect(SecretStr(LUIS))
    assert visitor.connection is second
    assert first.id != second.id
    visitor.disconnect()


def test_leaving_does_not_wait_for_the_network(server: AccountServer) -> None:
    """Streamlit ends a session on the thread that serves everyone."""

    class Slow:
        def close(self) -> None:
            sleep(3)

    visitor = Account(connector(server.url))
    connection = visitor.connect(SecretStr(ANA))
    library = connection.library
    object.__setattr__(connection, "library", Slow())
    started = monotonic()
    visitor.release()
    assert monotonic() - started < 0.5
    library.close()


def test_two_accounts_at_once_read_only_their_own_library(server: AccountServer) -> None:
    opener = connector(server.url)
    seen: dict[str, set[str]] = {}

    def visit(name: str, typed: str) -> None:
        connection = opener.connect(SecretStr(typed))
        titles: set[str] = set()
        for _ in range(10):
            titles |= {hit.video.title.split(":")[0] for hit in connection.library.search_summaries("bread")}
        seen[name] = titles
        connection.close()

    visits = [Thread(target=visit, args=pair) for pair in (("Ana", ANA), ("Luis", LUIS))]
    for thread in visits:
        thread.start()
    for thread in visits:
        thread.join(20)
    assert seen == {"Ana": {"Ana"}, "Luis": {"Luis"}}
