"""What the application needs from the outside world. Adapters implement these; bootstrap.py picks them."""

from collections.abc import Iterator
from typing import Literal, Protocol

from tuberia_agent.domain.brief import Brief, Claim, Review, Verdict
from tuberia_agent.domain.evidence import Evidence, LibraryInfo, SearchHit, Video, VideoSummary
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
