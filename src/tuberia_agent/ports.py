"""What the application needs from the outside world. Adapters implement these; bootstrap.py picks them."""

from collections.abc import Iterator
from typing import Literal, Protocol

from tuberia_agent.domain.action import ActionResult, FollowReceipt, Proposal, VideoJob
from tuberia_agent.domain.answer import QuickAnswer
from tuberia_agent.domain.brief import Brief, Claim, Review, Verdict
from tuberia_agent.domain.evidence import Channel, Evidence, LibraryInfo, SearchHit, Video, VideoSummary
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import RunEvent


class LibraryError(Exception):
    """A library call failed. `code` is the TuberIA error code, such as VIDEO_NOT_FOUND."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class Library(Protocol):
    """Read access to video summaries through the TuberIA MCP contract. Raises LibraryError."""

    def info(self) -> LibraryInfo: ...

    def search_moments(self, query: str, *, channel: str | None = None, limit: int = 20) -> list[SearchHit]:
        """Search by meaning, best first."""
        ...

    def search_summaries(self, query: str, *, channel: str | None = None, limit: int = 25) -> list[SearchHit]:
        """Search by words, best first."""
        ...

    def get_summary(self, video: str, *, detail: Literal["full", "compact"] = "full") -> VideoSummary: ...

    def latest(self, *, days: int, channel: str | None = None, limit: int = 50) -> list[Video]: ...

    def latest_summaries(
        self, *, days: int, channel: str | None = None, limit: int = 20
    ) -> list[VideoSummary]:
        """Like `latest`, with the overview and key points of each video."""
        ...


class QuickAnswers(Protocol):
    """TuberIA's own question answering. Uses the person's daily allowance. Raises LibraryError."""

    def ask(
        self, question: str, *, language: Language, video: str | None = None, channel: str | None = None
    ) -> QuickAnswer: ...


class AccountActions(Protocol):
    """Changes to the person's account. Never given to the agent. Raises LibraryError.

    `follow` and `summarize` are sent once and never repeated: the caller reads back what happened.
    """

    def follow(self, channel: str) -> FollowReceipt: ...

    def summarize(self, video_url: str) -> VideoJob: ...

    def following(self, channel: str) -> Channel | None:
        """Read: the channel with this handle or id, if the account follows it."""
        ...

    def video_job(self, video_url: str, *, patient: bool = True) -> VideoJob:
        """Read: where the summary of this video stands. Not patient: one short try, to ask again later."""
        ...


class ActionDesk(Protocol):
    """Where a person confirms a proposal. Each one runs at most once."""

    def confirm(self, proposal: Proposal) -> tuple[ActionResult, ...]: ...

    def refresh(self, proposal_id: str) -> tuple[ActionResult, ...]:
        """The results so far. Asks TuberIA about a summary in progress only when it is time to."""
        ...

    def cancel(self, proposal_id: str) -> None: ...

    def close(self) -> None:
        """The account was disconnected: nothing can be confirmed any more."""
        ...


class ClaimJudge(Protocol):
    """Decides whether evidence supports a claim. Never raises: a failure is an `unanswered` verdict."""

    @property
    def name(self) -> str: ...

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict: ...


class BriefStore(Protocol):
    def save(self, brief: Brief) -> None: ...

    def get(self, brief_id: str) -> Brief | None: ...

    def list(self) -> list[Brief]:
        """Newest first."""
        ...

    def review(self, brief_id: str, review: Review) -> Brief: ...


class Researcher(Protocol):
    """The agent as the interface sees it."""

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        """Without a language, the brief follows the question, and is in English when that is not clear."""
        ...

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        """Record a person's decision on a saved brief, and on its trace."""
        ...
