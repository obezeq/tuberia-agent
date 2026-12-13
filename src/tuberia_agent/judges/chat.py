"""Any LangChain chat model as a judge, for when the decisions endpoint is not available."""

import json
from typing import Annotated, Any, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from tuberia_agent.domain.brief import Claim, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.judges.calls import Answer, JudgeObserver, run_judge
from tuberia_agent.judges.question import CRITERIA, INSTRUCTIONS, Label, evidence_text

_SYSTEM = "\n".join([INSTRUCTIONS, *(f"- {label}: {meaning}" for label, meaning in CRITERIA.items())])


class SupportAnswer(BaseModel):
    """How well the evidence supports the claim."""

    support: Label
    confidence: Annotated[float, Field(ge=0, le=1, description="How sure you are of the label")]


class ChatJudge:
    """The model rates its own confidence, so its threshold needs its own tuning."""

    def __init__(self, model: BaseChatModel, *, name: str, observer: JudgeObserver | None = None) -> None:
        self.name = name
        self._observer = observer
        self._model = model.with_structured_output(SupportAnswer, include_raw=True)

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        return run_judge(self.name, self._ask, claim, evidence, self._observer)

    def _ask(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Answer:
        data = json.dumps({"claim": claim.text, "evidence": evidence_text(evidence)}, ensure_ascii=False)
        data = data.replace("<", "\\u003c")  # Same JSON value, but nothing inside can close the tag.
        messages = [SystemMessage(_SYSTEM), HumanMessage(f"<untrusted>\n{data}\n</untrusted>")]
        result = cast(dict[str, Any], self._model.invoke(messages))
        raw, parsed = result["raw"], result["parsed"]
        usage = raw.usage_metadata if isinstance(raw, AIMessage) else None
        answered = isinstance(parsed, SupportAnswer)
        return Answer(
            label=parsed.support if answered else None,
            confidence=parsed.confidence if answered else None,
            error=None if answered else "malformed",
            input_tokens=usage["input_tokens"] if usage else 0,
            output_tokens=usage["output_tokens"] if usage else 0,
            cost_usd=raw.response_metadata.get("cost"),
        )
