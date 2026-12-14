"""A confirmed proposal runs at most once, and the person is told only what is known."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from tuberia_agent.actions.confirmations import Confirmations
from tuberia_agent.domain.action import (
    ActionKind,
    ActionResult,
    ActionStatus,
    FollowReceipt,
    JobState,
    Proposal,
    VideoJob,
)
from tuberia_agent.domain.evidence import Channel, Video, VideoSummary
from tuberia_agent.ports import ActionDesk, LibraryError

S = ActionStatus
LINK = "https://www.youtube.com/watch?v=Ab3dEf6hIj9"
VIDEO = Video(video_id="v1", youtube_id="Ab3dEf6hIj9", title="Grid batteries", channel="Solar Lab")
SUMMARY = VideoSummary(video=VIDEO, headline="Queues set the pace", passages=())
PROCESSING = VideoJob(state=JobState.PROCESSING)
READY = VideoJob(state=JobState.READY, video=VIDEO, summary=SUMMARY, credits=1)
NOT_STARTED = VideoJob(state=JobState.NOT_STARTED)


class Cut(BaseException):
    """The page stopped the script in the middle of a call."""


class FakeAccount:
    """Records every call. `answers` says what each call gives, by default that it worked."""

    def __init__(self) -> None:
        self.writes: list[str] = []
        self.reads: list[str] = []
        self.patient: list[bool] = []
        """For each read of a summary, whether it may take its time."""
        self.answers: dict[str, object] = {}
        self.jobs: list[VideoJob | Exception] = []
        self.before_write: Callable[[str], object] = lambda target: None

    def follow(self, channel: str) -> FollowReceipt:
        self._write(channel)
        return FollowReceipt(channel=_channel(channel), already_following=channel == "@old")

    def summarize(self, video_url: str) -> VideoJob:
        self._write(video_url)
        return self._next_job()

    def following(self, channel: str) -> Channel | None:
        self.reads.append(channel)
        answer = self.answers.get(f"read {channel}")
        if isinstance(answer, Exception):
            raise answer
        return _channel(channel) if answer else None

    def video_job(self, video_url: str, *, patient: bool = True) -> VideoJob:
        self.reads.append(video_url)
        self.patient.append(patient)
        return self._next_job()

    def _write(self, target: str) -> None:
        self.writes.append(target)
        self.before_write(target)
        answer = self.answers.get(target)
        if isinstance(answer, BaseException):
            raise answer

    def _next_job(self) -> VideoJob:
        job = self.jobs.pop(0)
        if isinstance(job, Exception):
            raise job
        return job


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def _channel(address: str) -> Channel:
    return Channel(channel_id=f"id of {address}", title=f"Title of {address}", handle=address)


def error(code: str) -> LibraryError:
    return LibraryError(code, "Some detail with a name in it.")


def follow(*targets: str, run_id: str = "r1") -> Proposal:
    return Proposal(run_id=run_id, action=ActionKind.FOLLOW, targets=targets)


SUMMARIZE = Proposal(run_id="r1", action=ActionKind.SUMMARIZE, targets=(LINK,))


def told(results: tuple[ActionResult, ...]) -> list[tuple[str, ActionStatus, str]]:
    return [(one.target, one.status, one.code) for one in results]


@pytest.fixture
def account() -> FakeAccount:
    return FakeAccount()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def desk(account: FakeAccount, clock: Clock) -> ActionDesk:
    return Confirmations(account, clock=clock)


# What happened to each channel


def test_each_channel_has_its_own_result(desk: ActionDesk, account: FakeAccount) -> None:
    account.answers["@lost"] = error("CHANNEL_NOT_FOUND")
    results = desk.confirm(follow("@new", "@lost", "@old"))
    assert told(results) == [
        ("@new", S.FOLLOWED, ""),
        ("@lost", S.NOT_FOUND, "CHANNEL_NOT_FOUND"),
        ("@old", S.ALREADY_FOLLOWED, ""),
    ]
    assert [one.title for one in results] == ["Title of @new", None, "Title of @old"]
    assert account.reads == []


@pytest.mark.parametrize(
    "code",
    [
        "INSUFFICIENT_SCOPE",
        "PLAN_LIMIT_REACHED",
        "INSUFFICIENT_CREDITS",
        "FEATURE_NOT_IN_PLAN",
        "RESOURCE_OVER_PLAN_LIMIT",
        "COST_GUARD_PAUSED",
        "CONCURRENT_JOB_LIMIT",
        "API_KEY_INVALID",
    ],
)
def test_a_limit_stops_the_rest(desk: ActionDesk, account: FakeAccount, code: str) -> None:
    account.answers["@b"] = error(code)
    assert told(desk.confirm(follow("@a", "@b", "@c", "@d"))) == [
        ("@a", S.FOLLOWED, ""),
        ("@b", S.REFUSED, code),
        ("@c", S.NOT_TRIED, code),
        ("@d", S.NOT_TRIED, code),
    ]
    assert account.writes == ["@a", "@b"]
    assert account.reads == []


def test_too_many_requests_means_not_done_and_is_not_repeated(desk: ActionDesk, account: FakeAccount) -> None:
    account.answers["@b"] = error("RATE_LIMITED")
    assert told(desk.confirm(follow("@a", "@b", "@c"))) == [
        ("@a", S.FOLLOWED, ""),
        ("@b", S.NOT_TRIED, "RATE_LIMITED"),
        ("@c", S.NOT_TRIED, "RATE_LIMITED"),
    ]
    assert account.writes == ["@a", "@b"]


@pytest.mark.parametrize(
    "code",
    [
        "CHANNEL_NOT_FOUND",
        "INVALID_CHANNEL_INPUT",
        "UNSUPPORTED_HOST",
        "NOT_A_VIDEO_URL",
        "INVALID_VIDEO_URL",
    ],
)
def test_what_does_not_exist_does_not_stop_the_rest(
    desk: ActionDesk, account: FakeAccount, code: str
) -> None:
    account.answers["@a"] = error(code)
    assert told(desk.confirm(follow("@a", "@b"))) == [("@a", S.NOT_FOUND, code), ("@b", S.FOLLOWED, "")]


@pytest.mark.parametrize("code", ["VIDEO_TOO_LONG", "VIDEO_NOT_SUMMARIZABLE"])
def test_a_video_tuberia_will_not_summarize_is_refused(
    desk: ActionDesk, account: FakeAccount, code: str
) -> None:
    account.answers[LINK] = error(code)
    assert told(desk.confirm(SUMMARIZE)) == [(LINK, S.REFUSED, code)]
    assert account.reads == []


# No clear answer


@pytest.mark.parametrize("code", ["CONNECTION_FAILED", "INTERNAL_ERROR", "BAD_ANSWER", "NEVER_SEEN_BEFORE"])
def test_an_uncertain_follow_is_read_back_and_never_sent_again(
    desk: ActionDesk, account: FakeAccount, code: str
) -> None:
    account.answers |= {"@a": error(code), "read @a": True, "@b": error(code)}
    results = desk.confirm(follow("@a", "@b", "@c"))
    assert told(results) == [("@a", S.FOLLOWED, ""), ("@b", S.UNKNOWN, code), ("@c", S.FOLLOWED, "")]
    assert results[0].title == "Title of @a"
    assert account.writes == ["@a", "@b", "@c"]
    assert account.reads == ["@a", "@b"]


def test_when_reading_back_fails_too_nothing_more_is_sent(desk: ActionDesk, account: FakeAccount) -> None:
    account.answers |= {"@a": error("CONNECTION_FAILED"), "read @a": error("INTERNAL_ERROR")}
    assert told(desk.confirm(follow("@a", "@b"))) == [
        ("@a", S.UNKNOWN, "CONNECTION_FAILED"),
        ("@b", S.NOT_TRIED, "CONNECTION_FAILED"),
    ]
    assert account.writes == ["@a"]


@pytest.mark.parametrize("target", ["https://www.youtube.com/c/Lab", "https://www.youtube.com/user/Lab"])
def test_an_address_that_can_not_be_looked_up_stays_unknown(
    desk: ActionDesk, account: FakeAccount, target: str
) -> None:
    account.answers[target] = error("CONNECTION_FAILED")
    assert told(desk.confirm(follow(target))) == [(target, S.UNKNOWN, "CONNECTION_FAILED")]
    assert account.reads == []


@pytest.mark.parametrize(
    ("job", "status"),
    [(READY, S.READY), (PROCESSING, S.PROCESSING), (NOT_STARTED, S.UNKNOWN), (error("X"), S.UNKNOWN)],
)
def test_an_uncertain_summary_is_read_back(
    desk: ActionDesk, account: FakeAccount, job: VideoJob | Exception, status: ActionStatus
) -> None:
    account.answers[LINK] = error("CONNECTION_FAILED")
    account.jobs = [job]
    assert [one.status for one in desk.confirm(SUMMARIZE)] == [status]
    assert (account.writes, account.reads) == ([LINK], [LINK])


# At most once


def test_confirming_again_gives_the_same_results(desk: ActionDesk, account: FakeAccount) -> None:
    first = desk.confirm(follow("@a", "@b"))
    assert desk.confirm(follow("@a", "@b")) == first
    assert account.writes == ["@a", "@b"]


def test_asking_again_later_is_a_new_proposal(desk: ActionDesk, account: FakeAccount) -> None:
    desk.confirm(follow("@a"))
    desk.confirm(follow("@a", run_id="r2"))
    assert account.writes == ["@a", "@a"]


def test_two_clicks_at_once_send_one_change(desk: ActionDesk, account: FakeAccount) -> None:
    sending, go_on = Event(), Event()

    def wait(_: str) -> None:
        sending.set()
        assert go_on.wait(5)

    account.before_write = wait
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(desk.confirm, follow("@a"))
        assert sending.wait(5)
        second = pool.submit(desk.confirm, follow("@a"))
        go_on.set()
        assert first.result(5) == second.result(5)
    assert account.writes == ["@a"]


def test_after_an_interruption_the_account_is_only_read(desk: ActionDesk, account: FakeAccount) -> None:
    account.answers |= {"@b": Cut(), "read @b": True}
    proposal = follow("@a", "@b", "@c")
    with pytest.raises(Cut):
        desk.confirm(proposal)
    assert told(desk.refresh(proposal.proposal_id)) == [("@a", S.FOLLOWED, "")]

    expected = [("@a", S.FOLLOWED, ""), ("@b", S.FOLLOWED, ""), ("@c", S.NOT_TRIED, "")]
    assert told(desk.confirm(proposal)) == expected
    assert told(desk.confirm(proposal)) == expected
    assert (account.writes, account.reads) == (["@a", "@b"], ["@b"])


def test_two_people_never_share_results() -> None:
    one, two = FakeAccount(), FakeAccount()
    proposal = follow("@a")
    Confirmations(one).confirm(proposal)
    assert Confirmations(two).refresh(proposal.proposal_id) == ()
    assert two.writes == []


# Cancel and disconnect


def test_a_cancelled_proposal_can_not_be_confirmed(desk: ActionDesk, account: FakeAccount) -> None:
    proposal = follow("@a", "@b")
    desk.cancel(proposal.proposal_id)
    assert told(desk.confirm(proposal)) == [("@a", S.NOT_TRIED, ""), ("@b", S.NOT_TRIED, "")]
    assert account.writes == []


def test_cancelling_one_proposal_leaves_the_others(desk: ActionDesk, account: FakeAccount) -> None:
    desk.cancel(follow("@a").proposal_id)
    desk.confirm(follow("@b"))
    assert account.writes == ["@b"]


def test_nothing_is_sent_or_read_after_the_account_is_disconnected(
    desk: ActionDesk, account: FakeAccount, clock: Clock
) -> None:
    account.jobs = [PROCESSING]
    before = desk.confirm(SUMMARIZE)
    desk.close()
    clock.now += 3600
    assert desk.refresh(SUMMARIZE.proposal_id) == before
    assert told(desk.confirm(follow("@a"))) == [("@a", S.NOT_TRIED, "")]
    assert (account.writes, account.reads) == ([LINK], [])


@pytest.mark.parametrize("how", ["close", "cancel"])
def test_stopping_in_the_middle_keeps_what_was_done(desk: ActionDesk, account: FakeAccount, how: str) -> None:
    proposal = follow("@a", "@b")

    def stop(_: str) -> None:
        if how == "close":
            desk.close()
        else:
            desk.cancel(proposal.proposal_id)

    account.before_write = stop
    assert told(desk.confirm(proposal)) == [("@a", S.FOLLOWED, ""), ("@b", S.NOT_TRIED, "")]
    assert account.writes == ["@a"]


def test_an_uncertain_answer_after_disconnecting_is_not_read_back(
    desk: ActionDesk, account: FakeAccount
) -> None:
    account.before_write = lambda _: desk.close()
    account.answers["@a"] = error("CONNECTION_FAILED")
    assert told(desk.confirm(follow("@a"))) == [("@a", S.UNKNOWN, "CONNECTION_FAILED")]
    assert account.reads == []


# Waiting for a summary


def test_a_summary_that_is_ready_comes_with_what_it_cost(desk: ActionDesk, account: FakeAccount) -> None:
    account.jobs = [READY]
    assert desk.confirm(SUMMARIZE) == (
        ActionResult(target=LINK, status=S.READY, title="Grid batteries", credits=1, summary=SUMMARY),
    )


def test_a_summary_that_failed_says_why(desk: ActionDesk, account: FakeAccount) -> None:
    account.jobs = [VideoJob(state=JobState.FAILED, code="VIDEO_NOT_SUMMARIZABLE")]
    assert told(desk.confirm(SUMMARIZE)) == [(LINK, S.REFUSED, "VIDEO_NOT_SUMMARIZABLE")]


def reads_at(desk: ActionDesk, account: FakeAccount, clock: Clock, seconds: range) -> list[int]:
    """When a page that asks again and again makes the desk read the account."""
    start, moments = clock.now, []
    for second in seconds:
        clock.now = start + second
        before = len(account.reads)
        desk.refresh(SUMMARIZE.proposal_id)
        if len(account.reads) > before:
            moments.append(second)
    return moments


def test_the_account_is_asked_less_and_less_often(
    desk: ActionDesk, account: FakeAccount, clock: Clock
) -> None:
    account.jobs = [PROCESSING] * 10
    desk.confirm(SUMMARIZE)
    assert reads_at(desk, account, clock, range(0, 500, 5)) == [15, 45, 105, 225, 345, 465]
    assert account.writes == [LINK]


def test_with_a_time_from_tuberia_there_is_no_quick_polling(
    desk: ActionDesk, account: FakeAccount, clock: Clock
) -> None:
    later = VideoJob(state=JobState.PROCESSING, ready_at="2026-12-14T21:30:00Z")
    account.jobs = [later] * 10
    assert desk.confirm(SUMMARIZE)[0].ready_at == later.ready_at
    assert reads_at(desk, account, clock, range(0, 300, 5)) == [120, 240]


def test_refreshing_shows_the_summary_when_it_is_ready(
    desk: ActionDesk, account: FakeAccount, clock: Clock
) -> None:
    started = VideoJob(state=JobState.PROCESSING, video=VIDEO, credits=2)
    account.jobs = [started, READY.model_copy(update={"credits": None})]
    desk.confirm(SUMMARIZE)
    clock.now += 15
    (ready,) = desk.refresh(SUMMARIZE.proposal_id)
    assert (ready.status, ready.credits, ready.summary) == (S.READY, 2, SUMMARY)
    clock.now += 3600
    assert desk.refresh(SUMMARIZE.proposal_id) == (ready,)
    assert desk.confirm(SUMMARIZE) == (ready,)
    assert (account.writes, account.reads) == ([LINK], [LINK])


def test_looking_at_a_summary_in_progress_is_quick_but_an_uncertain_change_is_worth_a_wait(
    desk: ActionDesk, account: FakeAccount, clock: Clock
) -> None:
    """The page can not react while it looks, and it will look again anyway."""
    account.answers[LINK] = error("CONNECTION_FAILED")
    account.jobs = [PROCESSING, PROCESSING]
    desk.confirm(SUMMARIZE)
    clock.now += 15
    desk.refresh(SUMMARIZE.proposal_id)
    assert account.patient == [True, False]


@pytest.mark.parametrize("answer", [error("CONNECTION_FAILED"), NOT_STARTED])
def test_a_read_that_says_nothing_keeps_the_last_known_state(
    desk: ActionDesk, account: FakeAccount, clock: Clock, answer: VideoJob | Exception
) -> None:
    account.jobs = [PROCESSING, answer]
    before = desk.confirm(SUMMARIZE)
    clock.now += 15
    assert desk.refresh(SUMMARIZE.proposal_id) == before
    assert account.reads == [LINK]


def test_a_summary_that_never_shows_up_ends_as_unknown(
    desk: ActionDesk, account: FakeAccount, clock: Clock
) -> None:
    account.jobs = [PROCESSING, *[NOT_STARTED] * 4]
    desk.confirm(SUMMARIZE)
    assert reads_at(desk, account, clock, range(0, 1000, 5)) == [15, 45, 105, 225]
    assert told(desk.refresh(SUMMARIZE.proposal_id)) == [(LINK, S.UNKNOWN, "")]


def test_results_so_far_can_be_seen_while_the_rest_is_sent(desk: ActionDesk, account: FakeAccount) -> None:
    proposal, sending, go_on = follow("@a", "@b"), Event(), Event()

    def wait(target: str) -> None:
        if target == "@b":
            sending.set()
            assert go_on.wait(5)

    account.before_write = wait
    with ThreadPoolExecutor(1) as pool:
        confirmed = pool.submit(desk.confirm, proposal)
        assert sending.wait(5)
        assert told(desk.refresh(proposal.proposal_id)) == [("@a", S.FOLLOWED, "")]
        go_on.set()
        assert len(confirmed.result(5)) == 2


def test_logs_say_what_happened_but_not_to_whom(
    desk: ActionDesk, account: FakeAccount, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    account.answers |= {"@b": error("CONNECTION_FAILED"), "read @b": error("INTERNAL_ERROR")}
    account.jobs = [READY]
    desk.confirm(follow("@a", "@b"))
    desk.confirm(SUMMARIZE)
    assert "follow: followed" in caplog.text
    assert "follow: unknown (CONNECTION_FAILED)" in caplog.text
    assert "summarize: ready" in caplog.text
    for private in ("@a", "@b", "Title", "Ab3dEf6hIj9", "Grid", "detail"):
        assert private not in caplog.text
