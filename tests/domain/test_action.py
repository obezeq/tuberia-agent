import pytest
from pydantic import ValidationError

from tuberia_agent.domain.action import MAX_TARGETS, ActionKind, Proposal
from tuberia_agent.domain.answer import ChannelList
from tuberia_agent.domain.run import Outcome, RunResult


def follow(*targets: str, run_id: str = "r1") -> Proposal:
    return Proposal(run_id=run_id, action=ActionKind.FOLLOW, targets=targets)


def test_a_proposal_is_its_exact_content() -> None:
    assert follow("@a").proposal_id == follow("@a").proposal_id
    assert follow("@a").proposal_id != follow("@a", "@b").proposal_id
    assert follow("@a").proposal_id != follow("@a", run_id="r2").proposal_id


def test_a_proposal_is_small() -> None:
    with pytest.raises(ValidationError):
        follow()
    with pytest.raises(ValidationError):
        follow(*(f"@c{i}" for i in range(MAX_TARGETS + 1)))
    with pytest.raises(ValidationError, match="one video"):
        Proposal(run_id="r1", action=ActionKind.SUMMARIZE, targets=("a", "b"))


@pytest.mark.parametrize("answer", [follow("@a"), ChannelList(as_of="2026-10-24", channels=())])
def test_a_result_keeps_the_kind_of_its_answer(answer: Proposal | ChannelList) -> None:
    result = RunResult(run_id="r1", question="?", outcome=Outcome.ANSWERED, answer=answer)

    assert RunResult.model_validate_json(result.model_dump_json()).answer == answer
