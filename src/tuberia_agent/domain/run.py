"""One research run, seen from outside: the steps a person watches and how it ended."""

from enum import StrEnum

from tuberia_agent.domain.brief import Brief, CheckReport
from tuberia_agent.domain.evidence import Evidence, Frozen


class Outcome(StrEnum):
    """Set by code from what happened, never from what the model says happened."""

    SAVED = "saved"
    SAVED_NOT_COVERED = "saved_not_covered"
    CHECK_FAILED = "check_failed"
    INCOMPLETE = "incomplete"


class Usage(Frozen):
    model_calls: int = 0
    tool_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    seconds: float = 0.0


class StepStarted(Frozen):
    step_id: str
    tool: str
    detail: str
    """One plain line for the person watching, such as the search text."""


class StepFinished(Frozen):
    step_id: str
    tool: str
    detail: str
    ok: bool = True
    evidence: tuple[Evidence, ...] = ()
    """The passages this step showed the agent, so a person can see where it looked."""


class RunResult(Frozen):
    run_id: str
    question: str
    outcome: Outcome
    brief: Brief | None = None
    report: CheckReport | None = None
    message: str = ""
    usage: Usage = Usage()
    trace_id: str | None = None
    trace_url: str | None = None


RunEvent = StepStarted | StepFinished | RunResult
"""A run yields steps and ends with exactly one RunResult."""
