"""One research run, seen from outside: the steps a person watches and how it ended."""

from enum import StrEnum
from typing import Any

from pydantic import Field

from tuberia_agent.domain.answer import Answer
from tuberia_agent.domain.brief import Brief, CheckReport
from tuberia_agent.domain.evidence import Evidence, Frozen


class Outcome(StrEnum):
    """Set by code from what happened, never from what the model says happened."""

    SAVED = "saved"
    SAVED_NOT_COVERED = "saved_not_covered"
    CHECK_FAILED = "check_failed"
    INCOMPLETE = "incomplete"
    ANSWERED = "answered"
    """A list, a summary or a quick answer, shown as the library gave it."""
    NEEDS_CONFIRMATION = "needs_confirmation"
    """The agent proposed a change. Nothing has happened yet."""
    NOT_AVAILABLE = "not_available"


class Usage(Frozen):
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    seconds: float = 0.0


class ServerCall(Frozen):
    """One request to the MCP server of the library. Every try counts, so a retry is a second call."""

    tool: str
    error: str = ""
    """The code of the error, such as RATE_LIMITED. Empty when the server answered."""


class JudgedClaims(Frozen):
    """The claims a step sent to the judge. One it remembered, or that code refused first, was not sent."""

    judge: str
    claims: int
    unanswered: int = 0


class StepStarted(Frozen):
    step_id: str
    tool: str
    detail: str
    """One plain line for the person watching, such as the search text."""
    arguments: dict[str, Any] = Field(default_factory=dict)
    """What the model sent to the tool, as it sent it. Text from a model: data, and never instructions."""


class StepFinished(Frozen):
    step_id: str
    tool: str
    detail: str
    ok: bool = True
    evidence: tuple[Evidence, ...] = ()
    """The passages this step showed the agent, so a person can see where it looked."""
    calls: tuple[ServerCall, ...] = ()
    """The requests this step really made to the MCP server, in order."""
    judged: JudgedClaims | None = None
    seconds: float | None = None


class RunResult(Frozen):
    run_id: str
    question: str
    outcome: Outcome
    brief: Brief | None = None
    report: CheckReport | None = None
    answer: Answer | None = None
    message: str = ""
    usage: Usage = Usage()
    trace_id: str | None = None
    trace_url: str | None = None


RunEvent = StepStarted | StepFinished | RunResult
"""A run yields steps and ends with exactly one RunResult."""
