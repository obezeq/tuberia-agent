"""Small domain objects for the tracing tests."""

from datetime import UTC, datetime

from tuberia_agent.domain.answer import Answer
from tuberia_agent.domain.brief import (
    Brief,
    BriefDraft,
    CheckReport,
    Claim,
    ClaimProblem,
    Section,
    Support,
    Verdict,
)
from tuberia_agent.domain.evidence import Evidence, Passage, PassageKind, Video
from tuberia_agent.domain.run import Outcome, RunResult

VIDEO = Video(video_id="v1", youtube_id="abc", title="On sleep", channel="Lab", duration_sec=600)


def evidence(number: int = 1, *, second: int = 60) -> Evidence:
    passage = Passage(video=VIDEO, text="Adults need rest.", kind=PassageKind.KEY_POINT, start_sec=second)
    return Evidence(evidence_id=f"E{number}", passage=passage)


def verdict(support: Support = Support.SUPPORTED) -> Verdict:
    return Verdict(support=support, confidence=0.9, judge="jev")


def draft(*cited: str) -> BriefDraft:
    claims = tuple(Claim(text=f"Claim about {one}", evidence_ids=(one,)) for one in cited)
    if not claims:
        return BriefDraft(title="Sleep", not_covered=("Naps are not covered.",))
    return BriefDraft(title="Sleep", sections=(Section(heading="Findings", claims=claims),))


def saved(*cited: str, pieces: tuple[Evidence, ...] = (), verdicts: tuple[Verdict, ...] = ()) -> RunResult:
    body = draft(*cited)
    report = CheckReport(draft_id=body.draft_id, passed=True, verdicts=verdicts, checks_left=2)
    brief = Brief(
        brief_id="b1",
        run_id="run-1",
        question="How much sleep?",
        draft=body,
        evidence=pieces,
        report=report,
        created_at=datetime(2026, 12, 13, tzinfo=UTC),
    )
    outcome = Outcome.SAVED if cited else Outcome.SAVED_NOT_COVERED
    return RunResult(run_id="run-1", question=brief.question, outcome=outcome, brief=brief, report=report)


def failed(*, verdicts: tuple[Verdict, ...] = ()) -> RunResult:
    problem = ClaimProblem(claim="Claim about E9", evidence_ids=("E9",), reason="E9 was never shown.")
    report = CheckReport(draft_id="d1", passed=False, problems=(problem,), verdicts=verdicts, checks_left=0)
    return RunResult(run_id="run-1", question="How much sleep?", outcome=Outcome.CHECK_FAILED, report=report)


def answered(answer: Answer, outcome: Outcome = Outcome.ANSWERED) -> RunResult:
    return RunResult(run_id="run-1", question="What is new?", outcome=outcome, answer=answer)
