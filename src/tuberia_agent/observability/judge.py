"""Shows every judge call on the trace, next to the check that asked for it."""

from contextvars import ContextVar
from typing import Any, Protocol

from langfuse import Langfuse
from opentelemetry.trace import get_current_span

from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.judges import JudgeCall
from tuberia_agent.observability.tracer import never_raise
from tuberia_agent.ports import ClaimJudge

_model_call: ContextVar[Any] = ContextVar("judge_model_call", default=None)
"""The open span of the judge call in this thread. Claims are judged in parallel, each in its own context."""


def report_judge_call(call: JudgeCall) -> None:
    """The observer to give a judge, so its tokens and price reach the trace. A verdict has neither."""
    if (span := _model_call.get()) is not None:
        span.update(usage_details={"input": call.input_tokens, "output": call.output_tokens})
        if call.cost_usd is not None:
            span.update(cost_details={"total": call.cost_usd})


class HasClient(Protocol):
    @property
    def client(self) -> Langfuse | None: ...


class TracedJudge:
    """A ClaimJudge that gives exactly the verdict of the one inside."""

    def __init__(self, judge: ClaimJudge, tracer: HasClient) -> None:
        self._judge = judge
        self._client = tracer.client

    @property
    def name(self) -> str:
        return self._judge.name

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        call, model_call = self._start(claim, evidence)
        token = _model_call.set(model_call)
        verdict: Verdict | None = None
        try:
            verdict = self._judge.judge(claim, evidence)
            return verdict
        finally:
            _model_call.reset(token)
            if call is not None:
                with never_raise("record a verdict"):
                    model_call.end()
                    self._end(call, verdict)

    def _start(self, claim: Claim, evidence: tuple[Evidence, ...]) -> tuple[Any, Any]:
        """The claim, and inside it the model call: Langfuse only adds up prices of model calls.

        Outside a run there is no trace to add to, and a stray one would help nobody.
        """
        with never_raise("record a judge call"):
            if self._client is not None and get_current_span().get_span_context().is_valid:
                shown = [
                    {"id": piece.evidence_id, "text": piece.passage.text, "link": piece.passage.link}
                    for piece in evidence
                ]
                call = self._client.start_observation(
                    name="judge-claim",
                    as_type="evaluator",
                    input={"claim": claim.text, "evidence": shown},
                    metadata={"judge": self._judge.name},
                )
                return call, call.start_observation(
                    name="judge-model", as_type="generation", model=self._judge.name
                )
        return None, None

    @staticmethod
    def _end(call: Any, verdict: Verdict | None) -> None:
        if verdict is None or verdict.support is Support.UNANSWERED:
            call.update(level="WARNING", status_message="The judge gave no usable answer.")
        if verdict is not None:
            call.update(output={"support": verdict.support.value, "confidence": verdict.confidence})
        call.end()
