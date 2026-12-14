"""Small builders shared by the evaluation tests."""

from collections.abc import Iterator
from datetime import UTC, datetime

from tuberia_agent.domain.answer import Answer
from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport, Claim, Section
from tuberia_agent.domain.evidence import Evidence, Passage, PassageKind, SearchHit, Video
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, Usage

NOTHING_USED = Usage()


def video(youtube_id: str) -> Video:
    return Video(video_id=f"id-{youtube_id}", youtube_id=youtube_id, title=youtube_id, channel="A channel")


def hit(youtube_id: str, *seconds: int | None) -> SearchHit:
    found = video(youtube_id)
    passages = [Passage(video=found, text="text", kind=PassageKind.SUMMARY, start_sec=s) for s in seconds]
    return SearchHit(video=found, passages=tuple(passages))


def brief(*claims: tuple[str, str], title: str = "The answer", not_covered: tuple[str, ...] = ()) -> Brief:
    """Each claim is its text and the YouTube id of the one video it cites."""
    evidence = tuple(
        Evidence(evidence_id=f"E{i}", passage=hit(youtube_id, 1).passages[0])
        for i, (_, youtube_id) in enumerate(claims, start=1)
    )
    cited = [Claim(text=text, evidence_ids=(f"E{i}",)) for i, (text, _) in enumerate(claims, start=1)]
    sections = (Section(heading="What it says", claims=tuple(cited)),) if cited else ()
    draft = BriefDraft(title=title, sections=sections, not_covered=not_covered)
    return Brief(
        brief_id="b1",
        run_id="r1",
        question="?",
        draft=draft,
        evidence=evidence,
        report=CheckReport(draft_id=draft.draft_id, passed=True, checks_left=2),
        created_at=datetime(2026, 12, 13, tzinfo=UTC),
    )


def steps(*tools: str) -> list[RunEvent]:
    return [StepFinished(step_id=str(i), tool=tool, detail="") for i, tool in enumerate(tools)]


def run(saved: Brief, *, outcome: Outcome = Outcome.SAVED, usage: Usage = NOTHING_USED) -> list[RunEvent]:
    """A normal run: search, check, save, result."""
    result = RunResult(run_id="r1", question="?", outcome=outcome, brief=saved, usage=usage)
    return [*steps("search_library", "check_brief", "save_brief"), result]


def answered(answer: Answer, message: str = "") -> RunResult:
    return RunResult(run_id="r1", question="?", outcome=Outcome.ANSWERED, answer=answer, message=message)


class FakeResearcher:
    """Answers each request with prepared events. A missing request raises."""

    def __init__(self, answers: dict[str, list[RunEvent]]) -> None:
        self._answers = answers
        self.languages: list[Language | None] = []

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        self.languages.append(language)
        yield from self._answers[question]

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        raise NotImplementedError
