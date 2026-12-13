"""Jev, a decision model, through the OpenRouter decisions endpoint (alpha)."""

from typing import Annotated

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from tuberia_agent.deadline import TotalDeadline
from tuberia_agent.domain.brief import Claim, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.judges.calls import Answer, JudgeObserver, run_judge
from tuberia_agent.judges.question import CRITERIA, INSTRUCTIONS, Label, evidence_text


class _Decision(BaseModel):
    type: str
    choice: Label | None = None
    confidence: Annotated[float, Field(strict=True, ge=0, le=1)] | None = None


class _Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None


class _Response(BaseModel):
    answers: dict[str, _Decision]
    usage: _Usage = _Usage()


class JevJudge:
    """Fails closed: a refusal, a timeout, an error or an odd answer is an `unanswered` verdict."""

    def __init__(
        self,
        api_key: SecretStr,
        *,
        model: str = "typesafe/jev-1.14",
        timeout: float = 20.0,
        observer: JudgeObserver | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = model
        self._observer = observer
        self._client = httpx.Client(
            base_url="https://openrouter.ai",
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            timeout=timeout,
            transport=TotalDeadline(transport or httpx.HTTPTransport(), timeout),
        )

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        return run_judge(self.name, self._ask, claim, evidence, self._observer)

    def _ask(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Answer:
        question = {"type": "choice", "instructions": INSTRUCTIONS, "criteria": CRITERIA}
        body = {
            "model": self.name,
            "state": {"claim": claim.text, "evidence": evidence_text(evidence)},
            "questions": {"support": question},
        }
        try:
            response = self._client.post("/api/alpha/decisions", json=body)
            if not response.is_success:
                return Answer(error=f"http_{response.status_code}")
            parsed = _Response.model_validate_json(response.content)
        except httpx.TimeoutException:
            return Answer(error="timeout")
        except httpx.HTTPError:
            return Answer(error="network")
        except ValidationError:
            return Answer(error="malformed")
        decision = parsed.answers.get("support")
        answered = decision is not None and decision.type == "choice" and decision.choice is not None
        return Answer(
            label=decision.choice if decision and answered else None,
            confidence=decision.confidence if decision and answered else None,
            error=None if answered else "refusal",
            input_tokens=parsed.usage.input_tokens,
            output_tokens=parsed.usage.output_tokens,
            cost_usd=parsed.usage.cost,
        )
