"""The result shapes of the three MCP tools that change an account or spend something.

Only a live server has them: the bundled snapshot does not, so nothing there can pretend to do it.
"""

from tuberia_agent.library import contract
from tuberia_agent.library.contract import _Shape


class NewChannel(contract.ChannelRef):
    url: str | None = None


class FollowAnswer(_Shape):
    channel: NewChannel
    already_following: bool


class JobError(_Shape):
    code: str
    message: str = ""


class JobAnswer(_Shape):
    """A job that failed is a normal answer, not a tool error."""

    status: str
    """queued, running, succeeded, failed or canceled."""
    credits_charged: int = 0
    summary: contract.Summary | None = None
    video: contract.VideoCard | None = None
    error: JobError | None = None
    wait: contract.Wait | None = None


class Segment(_Shape):
    text: str
    refs: tuple[int, ...] = ()
    """Numbers of citations, from 1."""
    style: str = "paragraph"
    paragraph_start: bool = False


class Citation(_Shape):
    ref: int
    moment: contract.Moment
    video: contract.VideoCard


class AskedAnswer(_Shape):
    question: str
    segments: tuple[Segment, ...]
    citations: tuple[Citation, ...] = ()
    covered: bool


class Quota(_Shape):
    remaining: int | None = None
    """Null means that there is no limit."""


class AskAnswer(_Shape):
    answer: AskedAnswer
    quota: Quota = Quota()
