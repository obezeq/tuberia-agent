"""What one judge call cost and how it ended, for tracing."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter

from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.judges.question import Label

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Answer:
    """What an adapter got back. Without a label the verdict is `unanswered` and `error` says why."""

    label: Label | None = None
    confidence: float | None = None
    error: str | None = None
    """A short code such as `timeout` or `http_429`, never a message, which could hold a secret."""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None


@dataclass(frozen=True)
class JudgeCall:
    claim: Claim
    evidence: tuple[Evidence, ...]
    verdict: Verdict
    seconds: float
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    error: str | None


JudgeObserver = Callable[[JudgeCall], None]
"""Called in the thread of the judge call, after each answer or failure."""


def run_judge(
    name: str,
    ask: Callable[[Claim, tuple[Evidence, ...]], Answer],
    claim: Claim,
    evidence: tuple[Evidence, ...],
    observer: JudgeObserver | None,
) -> Verdict:
    """Time one call, turn its answer into a verdict and report it. Anything unexpected is `unanswered`."""
    started = perf_counter()
    try:
        answer = ask(claim, evidence)
    except Exception as error:
        answer = Answer(error=type(error).__name__)
    if answer.label is None:
        verdict = Verdict(support=Support.UNANSWERED, judge=name)
    else:
        verdict = Verdict(support=Support(answer.label), confidence=answer.confidence, judge=name)
    if observer is not None:
        call = JudgeCall(
            claim=claim,
            evidence=evidence,
            verdict=verdict,
            seconds=perf_counter() - started,
            input_tokens=answer.input_tokens,
            output_tokens=answer.output_tokens,
            cost_usd=answer.cost_usd,
            error=answer.error,
        )
        try:
            observer(call)
        except Exception as error:
            log.warning("The judge observer failed: %s", type(error).__name__)
    return verdict
