"""What a connected person can do in their TuberIA account, over the session their library already holds."""

from collections.abc import Iterator
from concurrent.futures import CancelledError
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial

from tuberia_agent.domain.action import FollowReceipt, JobState, VideoJob
from tuberia_agent.domain.answer import QuickAnswer
from tuberia_agent.domain.evidence import Channel
from tuberia_agent.domain.language import Language
from tuberia_agent.library import account_contract, contract, parsing
from tuberia_agent.library.client import McpLibrary
from tuberia_agent.ports import LibraryError

_SERVER_WAIT_SEC = 25
"""How long TuberIA may hold the answer of `summarize_video`, to send the finished summary in it."""


@dataclass(frozen=True)
class TimeLimits:
    """Seconds to wait for an answer. Each is longer than the server takes to give up by itself."""

    follow: float = 20
    summarize: float = 40
    ask: float = 45
    look: float = 10


class McpAccount:
    """Implements `ports.QuickAnswers` and `ports.AccountActions`.

    `ask`, `follow` and `summarize` are sent once. CONNECTION_FAILED or INVALID_RESPONSE from them means
    that nobody knows whether it happened: `following` and `video_job` read it back.
    """

    def __init__(self, library: McpLibrary, *, limits: TimeLimits | None = None) -> None:
        self._library = library
        self._limits = limits or TimeLimits()

    def ask(
        self, question: str, *, language: Language, video: str | None = None, channel: str | None = None
    ) -> QuickAnswer:
        with _closed_is_a_library_error():
            answer = self._library.call_once(
                "ask",
                account_contract.AskAnswer,
                timeout_sec=self._limits.ask,
                question=question,
                language=language.value,
                video=video,
                channel=channel,
            )
        return parsing.quick_answer(answer)

    def follow(self, channel: str) -> FollowReceipt:
        # Without `notify`: for a channel already followed, it would change the person's setting.
        with _closed_is_a_library_error():
            answer = self._library.call_once(
                "follow_channel",
                account_contract.FollowAnswer,
                timeout_sec=self._limits.follow,
                channel=channel,
            )
        return FollowReceipt(
            channel=parsing.channel(answer.channel), already_following=answer.already_following
        )

    def summarize(self, video_url: str) -> VideoJob:
        # Without `language`: another one than the account's could be a translation that costs credits.
        with _closed_is_a_library_error():
            answer = self._library.call_once(
                "summarize_video",
                account_contract.JobAnswer,
                timeout_sec=self._limits.summarize,
                url=video_url,
                waitSeconds=_SERVER_WAIT_SEC,
            )
        return parsing.submitted_job(answer)

    def following(self, channel: str) -> Channel | None:
        """An old /c/ or /user/ link is never found: the list does not have those names."""
        with _closed_is_a_library_error():
            followed = self._library.channels()
        return next((each for each in followed if _is_named(each, channel)), None)

    def video_job(self, video_url: str, *, patient: bool = True) -> VideoJob:
        read = (
            self._library.read if patient else partial(self._library.call_once, timeout_sec=self._limits.look)
        )
        try:
            with _closed_is_a_library_error():
                answer = read("get_summary", contract.SummaryAnswer, video=video_url)
        except LibraryError as error:
            if error.code == "VIDEO_NOT_FOUND":
                return VideoJob(state=JobState.NOT_STARTED)
            raise
        return parsing.read_job(answer)


def _is_named(channel: Channel, name: str) -> bool:
    """Handles ignore letter case. Ids do not."""
    if name.startswith("@"):
        return channel.handle is not None and channel.handle.casefold() == name.casefold()
    return name in (channel.youtube_id, channel.channel_id)


@contextmanager
def _closed_is_a_library_error() -> Iterator[None]:
    """The person can disconnect at any moment, also from another thread while a call is running."""
    try:
        yield
    except (CancelledError, ValueError) as error:
        raise LibraryError("CONNECTION_FAILED", "The account was disconnected.") from error
