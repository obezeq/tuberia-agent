"""What each step of a run really did: the MCP tools it called, the claims it sent to the judge, and its time.

The calls are noted where they are made. A list of which MCP tool belongs to which tool of the agent would be
wrong as soon as a call fails, is tried again, or is not needed.
"""

import time
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from langchain.agents.middleware import AgentMiddleware

from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.domain.run import JudgedClaims, ServerCall
from tuberia_agent.ports import ClaimJudge


class StepRecord:
    """Filled while the step runs, by the thread of the tool and by those of the judge."""

    def __init__(self) -> None:
        self.calls: list[ServerCall] = []
        self.verdicts: list[Verdict] = []
        self.started = time.perf_counter()
        self.ended: float | None = None

    @property
    def seconds(self) -> float:
        """The end of a step is announced a moment before it is written down here."""
        return (self.ended or time.perf_counter()) - self.started

    @property
    def judged(self) -> JudgedClaims | None:
        if not self.verdicts:
            return None
        unanswered = sum(verdict.support is Support.UNANSWERED for verdict in self.verdicts)
        return JudgedClaims(judge=self.verdicts[0].judge, claims=len(self.verdicts), unanswered=unanswered)


_step: ContextVar[StepRecord | None] = ContextVar("step_record", default=None)
"""The record of the step that this code runs in. One library and one judge serve every run, and the tools of
one turn run at the same time: the context is what tells them apart. It holds nothing outside a step."""


def note_call(call: ServerCall) -> None:
    """The observer to give a library."""
    if (record := _step.get()) is not None:
        record.calls.append(call)


class NotedJudge:
    """A ClaimJudge that gives exactly the verdict of the one inside, and notes that it was asked."""

    def __init__(self, judge: ClaimJudge) -> None:
        self._judge = judge

    @property
    def name(self) -> str:
        return self._judge.name

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        verdict = self._judge.judge(claim, evidence)
        if (record := _step.get()) is not None:
            record.verdicts.append(verdict)
        return verdict


class StepRecorder(AgentMiddleware[Any, Any, Any]):
    """The records of one run. It stands around each tool call and changes nothing in it."""

    def __init__(self) -> None:
        super().__init__()
        self._records: dict[str, StepRecord] = {}

    def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
        record = self._records[request.tool_call["id"]] = StepRecord()
        token = _step.set(record)
        try:
            return handler(request)
        finally:
            record.ended = time.perf_counter()
            _step.reset(token)

    def of(self, step_id: str) -> StepRecord | None:
        return self._records.get(step_id)
