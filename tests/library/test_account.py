"""What `McpAccount` sends to an account, and what it makes of the answers."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from threading import Thread
from typing import Any

import pytest
from account_fakes import READ, FakeTuberia, still_running
from account_server import ANA, LUIS, account_server, settled
from library_fakes import BREAD, EXAMPLES, SNAPSHOT_DATE, http_server
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from tuberia_agent.domain.action import JobState
from tuberia_agent.domain.language import Language
from tuberia_agent.library import account_contract
from tuberia_agent.library.account import McpAccount, TimeLimits
from tuberia_agent.library.client import McpLibrary, live_target
from tuberia_agent.ports import AccountActions, LibraryError, QuickAnswers

NEW_VIDEO = "https://www.youtube.com/watch?v=Zz9yXw8vUt7"
SHORT = TimeLimits(follow=0.3, summarize=0.3, ask=0.3)

Act = Callable[[McpAccount], object]
ACTS = [
    pytest.param("follow_channel", lambda account: account.follow("@gridtalksexample"), id="follow"),
    pytest.param("summarize_video", lambda account: account.summarize(NEW_VIDEO), id="summarize"),
    pytest.param("ask", lambda account: account.ask("Is it cold?", language=Language.ENGLISH), id="ask"),
]


@contextmanager
def opened(target: Any, limits: TimeLimits | None = None) -> Iterator[McpAccount]:
    with McpLibrary(target, mode="live", as_of=SNAPSHOT_DATE, sleep=lambda _: None) as library:
        yield McpAccount(library, limits=limits)


def sent(fake: FakeTuberia, tool: str) -> list[dict[str, Any]]:
    return [arguments for name, arguments in fake.calls if name == tool]


def code_of(act: Callable[[], object]) -> str:
    with pytest.raises(LibraryError) as caught:
        act()
    return caught.value.code


def test_it_is_both_ports() -> None:
    with opened(FakeTuberia().server) as account:
        quick: QuickAnswers = account
        actions: AccountActions = account
    assert quick is actions


# What is sent


def test_only_the_arguments_that_mean_something_are_sent() -> None:
    fake = FakeTuberia()
    with opened(fake.server) as account:
        account.follow("@gridtalksexample")
        account.summarize(NEW_VIDEO)
        account.ask("¿Está fría?", language=Language.SPANISH)
        account.ask("Cold?", language=Language.PORTUGUESE, channel="@talkchannel")
    assert fake.calls == [
        ("follow_channel", {"channel": "@gridtalksexample"}),
        ("summarize_video", {"url": NEW_VIDEO, "waitSeconds": 25}),
        ("ask", {"question": "¿Está fría?", "language": "es"}),
        ("ask", {"question": "Cold?", "language": "pt-BR", "channel": "@talkchannel"}),
    ]


@pytest.mark.parametrize(("tool", "act"), ACTS)
@pytest.mark.parametrize(
    "error",
    [
        "RATE_LIMITED: Too many requests. Retry in 1 s.",
        "SERVICE_UNAVAILABLE: Try later.",
        "INTERNAL_ERROR: Something broke.",
        "COST_GUARD_PAUSED: A person is looking at this account.",
        "A_CODE_FROM_THE_FUTURE: Something new.",
    ],
)
def test_an_error_is_passed_on_after_one_call(tool: str, act: Act, error: str) -> None:
    fake = FakeTuberia()
    fake.fail(tool, error)
    with opened(fake.server) as account, pytest.raises(LibraryError) as caught:
        act(account)
    assert str(caught.value) == error
    assert len(sent(fake, tool)) == 1


@pytest.mark.parametrize(("tool", "act"), ACTS)
def test_an_answer_that_never_comes_is_not_asked_for_again(tool: str, act: Act) -> None:
    fake = FakeTuberia()
    fake.lose_answer(tool)
    with opened(fake.server, SHORT) as account:
        assert code_of(lambda: act(account)) == "CONNECTION_FAILED"
    assert len(sent(fake, tool)) == 1


# The same over HTTP, where the problem can come before MCP or in the middle of an answer


async def rate_limited(scope: Scope, receive: Receive, send: Send) -> None:
    problem = {"code": "RATE_LIMITED", "detail": "Too many requests."}
    await JSONResponse(problem, 429, {"Retry-After": "1"})(scope, receive, send)


async def unavailable(scope: Scope, receive: Receive, send: Send) -> None:
    await JSONResponse({}, 503)(scope, receive, send)


async def cut_off(scope: Scope, receive: Receive, send: Send) -> None:
    headers = [(b"content-type", b"application/json"), (b"content-length", b"500")]
    await send({"type": "http.response.start", "status": 200, "headers": headers})
    await send({"type": "http.response.body", "body": b'{"jsonrpc"'})


@pytest.mark.parametrize(("tool", "act"), ACTS)
@pytest.mark.parametrize(
    ("trouble", "code"),
    [
        (rate_limited, "RATE_LIMITED"),
        (unavailable, "SERVICE_UNAVAILABLE"),
        (cut_off, "CONNECTION_FAILED"),
    ],
)
def test_trouble_on_the_way_reaches_the_server_once(tool: str, act: Act, trouble: ASGIApp, code: str) -> None:
    inner = FakeTuberia().server.http_app(stateless_http=True, json_response=True)
    posts: list[str] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await inner(scope, receive, send)
            return
        body = await Request(scope, receive).body()
        if f'"name":"{tool}"'.encode() in body:
            posts.append(tool)
            await trouble(scope, receive, send)
            return

        async def again() -> dict[str, Any]:
            return {"type": "http.request", "body": body, "more_body": False}

        await inner(scope, again, send)

    with http_server(app) as url, opened(live_target(f"{url}/mcp", "key"), TimeLimits(3, 3, 3)) as account:
        assert code_of(lambda: act(account)) == code
        assert account.following("@talkchannel") is not None  # the session still works for reading back
    assert posts == [tool]


# Follow


def test_follow_names_the_channel_and_says_if_it_is_new() -> None:
    with opened(FakeTuberia().server) as account:
        first = account.follow("@gridtalksexample")
        again = account.follow("https://www.youtube.com/@GridTalksExample")
    assert (first.already_following, again.already_following) == (False, True)
    assert first.channel == again.channel
    assert first.channel.handle == "@gridtalksexample"
    assert first.channel.url == f"https://www.youtube.com/channel/{first.channel.youtube_id}"


def test_a_follow_whose_answer_was_lost_is_found_in_the_list() -> None:
    fake = FakeTuberia()
    fake.lose_answer("follow_channel")
    with opened(fake.server, SHORT) as account:
        assert code_of(lambda: account.follow("@gridtalksexample")) == "CONNECTION_FAILED"
        found = account.following("@gridtalksexample")
    assert found is not None
    assert fake.writes == [("follow_channel", "@gridtalksexample")]


def test_a_followed_channel_is_found_by_handle_or_id_only() -> None:
    with opened(FakeTuberia().server) as account:
        bread = account.follow("@QuietBreadExample").channel
        assert bread.youtube_id is not None
        assert account.following("@quietbreadexample") == bread
        assert account.following(bread.youtube_id) == bread
        assert account.following(bread.channel_id) == bread
        for other in (
            "@quietbread",
            bread.youtube_id.lower(),
            bread.title,
            "https://www.youtube.com/c/bread",
        ):
            assert account.following(other) is None


@pytest.mark.parametrize(
    ("fake", "channel", "code"),
    [
        (FakeTuberia(scopes=READ), "@gridtalksexample", "INSUFFICIENT_SCOPE"),
        (FakeTuberia(follow_limit=2), "@gridtalksexample", "PLAN_LIMIT_REACHED"),
        (FakeTuberia(), "Grid Talks", "INVALID_CHANNEL_INPUT"),
    ],
)
def test_a_refused_follow_changes_nothing(fake: FakeTuberia, channel: str, code: str) -> None:
    with opened(fake.server) as account:
        assert code_of(lambda: account.follow(channel)) == code
        assert account.following(channel) is None
    assert fake.writes == []


def test_a_channel_that_does_not_exist() -> None:
    fake = FakeTuberia()
    fake.missing.add("@nobodyexample")
    with opened(fake.server) as account:
        assert code_of(lambda: account.follow("@nobodyexample")) == "CHANNEL_NOT_FOUND"


# Summarize


def test_a_quick_summary_comes_with_the_answer() -> None:
    fake = FakeTuberia(credits=5, links=3)
    with opened(fake.server) as account:
        job = account.summarize(NEW_VIDEO)
        again = account.summarize(NEW_VIDEO)
    assert (job.state, job.credits) == (JobState.READY, 1)
    assert job.summary is not None
    assert job.summary.video.link() == NEW_VIDEO
    assert again.state is JobState.READY
    assert (fake.credits, fake.links, len(fake.writes)) == (4, 2, 1)


def test_a_video_of_the_library_costs_nothing() -> None:
    fake = FakeTuberia()
    with opened(fake.server) as account:
        job = account.summarize(f"https://www.youtube.com/watch?v={BREAD}")
    assert (job.state, job.credits, fake.writes) == (JobState.READY, 0, [])


def test_a_slow_summary_is_read_until_it_is_ready() -> None:
    fake = FakeTuberia()
    fake.job("Zz9yXw8vUt7", ready_after_reads=3)
    with opened(fake.server) as account:
        assert account.video_job(NEW_VIDEO).state is JobState.NOT_STARTED
        assert account.summarize(NEW_VIDEO).state is JobState.PROCESSING
        states = [account.video_job(NEW_VIDEO).state for _ in range(3)]
        summary = account.video_job(NEW_VIDEO).summary
    assert states == [JobState.PROCESSING, JobState.PROCESSING, JobState.READY]
    assert summary is not None
    assert len(sent(fake, "summarize_video")) == 1


@pytest.mark.parametrize(("patient", "reads"), [(True, 2), (False, 1)])
def test_a_quick_look_at_a_summary_is_not_tried_again(patient: bool, reads: int) -> None:
    fake = FakeTuberia()
    fake.fail("get_summary", "RATE_LIMITED: Too many requests. Retry in 20 s.")
    with opened(fake.server) as account, suppress(LibraryError):
        account.video_job(NEW_VIDEO, patient=patient)
    assert len(sent(fake, "get_summary")) == reads


def test_a_long_video_says_when_to_come_back() -> None:
    fake = FakeTuberia()
    fake.job("Zz9yXw8vUt7", wait=still_running("2026-12-14T09:00:00.000Z"))
    with opened(fake.server) as account:
        jobs = [account.summarize(NEW_VIDEO), account.video_job(NEW_VIDEO)]
    assert [(job.state, job.ready_at) for job in jobs] == [
        (JobState.PROCESSING, "2026-12-14T09:00:00.000Z")
    ] * 2


def test_a_summary_that_fails_later_is_not_an_error_but_a_failed_job() -> None:
    fake = FakeTuberia(credits=1)
    fake.job("Zz9yXw8vUt7", ends="failed", code="VIDEO_TOO_LONG")
    with opened(fake.server) as account:
        job = account.summarize(NEW_VIDEO)
        assert (job.state, job.code) == (JobState.FAILED, "VIDEO_TOO_LONG")
        assert account.video_job(NEW_VIDEO).state is JobState.FAILED
    assert fake.credits == 1


def test_a_summary_whose_answer_was_lost_can_be_read() -> None:
    fake = FakeTuberia()
    fake.lose_answer("summarize_video")
    with opened(fake.server, SHORT) as account:
        assert code_of(lambda: account.summarize(NEW_VIDEO)) == "CONNECTION_FAILED"
        assert account.video_job(NEW_VIDEO).state is JobState.READY
    assert fake.writes == [("summarize_video", "Zz9yXw8vUt7")]


@pytest.mark.parametrize(
    ("fake", "url", "code"),
    [
        (FakeTuberia(scopes=READ), NEW_VIDEO, "INSUFFICIENT_SCOPE"),
        (FakeTuberia(credits=0), NEW_VIDEO, "INSUFFICIENT_CREDITS"),
        (FakeTuberia(links=0), NEW_VIDEO, "PLAN_LIMIT_REACHED"),
        (FakeTuberia(), "Zz9yXw8vUt7", "INVALID_VIDEO_URL"),
    ],
)
def test_a_refused_summary_changes_nothing(fake: FakeTuberia, url: str, code: str) -> None:
    with opened(fake.server) as account:
        assert code_of(lambda: account.summarize(url)) == code
        assert account.video_job(NEW_VIDEO).state is JobState.NOT_STARTED
    assert fake.writes == []


# Ask


def test_a_question_uses_the_allowance_of_the_day() -> None:
    fake = FakeTuberia(asks=1)
    with opened(fake.server) as account:
        answer = account.ask("Is it cold?", language=Language.ENGLISH)
        assert (answer.question, answer.left_today, len(answer.moments)) == ("Is it cold?", 0, 1)
        assert code_of(lambda: account.ask("And now?", language=Language.ENGLISH)) == "ASK_LIMIT_REACHED"


def test_a_question_has_one_scope() -> None:
    with opened(FakeTuberia().server) as account:
        both = {"video": NEW_VIDEO, "channel": "@talkchannel"}
        code = code_of(lambda: account.ask("Cold?", language=Language.ENGLISH, **both))
    assert code == "VALIDATION_FAILED"


# One account each, and one that is gone


def test_two_people_at_once_change_only_their_own_account() -> None:
    ana, luis = FakeTuberia(), FakeTuberia()
    before = len(ana.followed)
    with (
        account_server({ANA: ana, LUIS: luis}) as server,
        opened(live_target(server.url, ANA)) as of_ana,
        opened(live_target(server.url, LUIS)) as of_luis,
        ThreadPoolExecutor(4) as pool,
    ):
        for each in [
            pool.submit(account.follow, f"@{name}example{i}")
            for i in range(5)
            for name, account in (("ana", of_ana), ("luis", of_luis))
        ]:
            each.result()
        assert of_ana.following("@luisexample1") is None
    for name, fake in (("ana", ana), ("luis", luis)):
        assert {channel for _, channel in fake.writes} == {f"@{name}example{i}" for i in range(5)}
        assert len(fake.followed) == before + 5


def test_a_key_that_was_deleted_changes_nothing() -> None:
    fake = FakeTuberia()
    with opened(fake.server) as account:
        fake.revoke()
        assert code_of(lambda: account.follow("@gridtalksexample")) == "API_KEY_INVALID"
        assert code_of(lambda: account.following("@gridtalksexample")) == "API_KEY_INVALID"
    assert fake.writes == []


def test_a_closed_account_sends_nothing() -> None:
    fake = FakeTuberia()
    with opened(fake.server) as account:
        pass
    for act in (
        lambda: account.follow("@gridtalksexample"),
        lambda: account.following("@gridtalksexample"),
        lambda: account.summarize(NEW_VIDEO),
        lambda: account.video_job(NEW_VIDEO),
        lambda: account.ask("Is it cold?", language=Language.ENGLISH),
    ):
        assert code_of(act) == "CONNECTION_FAILED"
    assert fake.calls == []


def test_leaving_during_a_change_ends_the_call() -> None:
    fake = FakeTuberia()
    fake.lose_answer("follow_channel", for_sec=30)
    library = McpLibrary(fake.server, mode="live", as_of=SNAPSHOT_DATE).__enter__()
    codes: list[str] = []
    change = Thread(
        target=lambda: codes.append(code_of(lambda: McpAccount(library).follow("@gridtalksexample")))
    )
    change.start()
    assert settled(lambda: bool(fake.writes))
    library.close()
    change.join(5)
    assert codes == ["CONNECTION_FAILED"]
    assert len(sent(fake, "follow_channel")) == 1


# The published shapes


@pytest.mark.parametrize(
    ("tool", "shape"),
    [
        ("follow_channel", account_contract.FollowAnswer),
        ("summarize_video", account_contract.JobAnswer),
        ("ask", account_contract.AskAnswer),
    ],
)
def test_every_field_we_read_is_in_the_published_example(tool: str, shape: Any) -> None:
    ours = shape.model_validate(EXAMPLES[tool]).model_dump(mode="json", by_alias=True)
    assert _is_part_of(ours, EXAMPLES[tool])


def _is_part_of(ours: Any, published: Any) -> bool:
    if isinstance(ours, dict):
        return all(key in published and _is_part_of(value, published[key]) for key, value in ours.items())
    if isinstance(ours, list):
        return len(ours) == len(published) and all(map(_is_part_of, ours, published))
    return bool(ours == published)
