"""The commands as a person types them, with a fake agent. Nothing here reads .env or the network."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from typer.testing import CliRunner

from tuberia_agent import bootstrap
from tuberia_agent.cli import app
from tuberia_agent.config import Settings
from tuberia_agent.data import embedding, pipeline
from tuberia_agent.domain.action import ActionKind, Proposal
from tuberia_agent.domain.answer import (
    Answer,
    AnswerPart,
    ChannelList,
    CitedMoment,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport, Claim, ClaimProblem, Review, Section
from tuberia_agent.domain.evidence import (
    Channel,
    Evidence,
    Passage,
    PassageKind,
    SearchHit,
    Video,
    VideoSummary,
)
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, StepStarted, Usage

VIDEO = Video(video_id="v1", youtube_id="abcdefghijk", title="On naps", channel="Sleep Lab")
EVIDENCE = Evidence(
    evidence_id="E1", passage=Passage(video=VIDEO, text="Naps help.", kind=PassageKind.SUMMARY, start_sec=60)
)
CLAIM = Claim(text="Short naps help.", evidence_ids=("E1",))
DRAFT = BriefDraft(title="Naps", sections=(Section(heading="Findings", claims=(CLAIM,)),))
BRIEF = Brief(
    brief_id="b1",
    run_id="r1",
    question="Do naps help?",
    draft=DRAFT,
    evidence=(EVIDENCE,),
    report=CheckReport(draft_id=DRAFT.draft_id, passed=True, checks_left=2),
    created_at=datetime(2026, 12, 13, tzinfo=UTC),
)
SAVED = RunResult(
    run_id="r1",
    question="Do naps help?",
    outcome=Outcome.SAVED,
    brief=BRIEF,
    message="Saved as a draft.",
    usage=Usage(model_calls=8, tool_calls=6, cost_usd=0.0022, seconds=27),
    trace_url="https://trace.test/1",
)
PROBLEM = ClaimProblem(
    claim="Naps cure all.", evidence_ids=("E1",), reason='Remove this claim.\nE1 says "Naps help."'
)
REFUSED = RunResult(
    run_id="r1",
    question="Do naps help?",
    outcome=Outcome.CHECK_FAILED,
    report=CheckReport(draft_id="d1", passed=False, problems=(PROBLEM,), checks_left=0),
    message="Nothing was saved.",
)

ANSWERED = RunResult(
    run_id="r1", question="What is new?", outcome=Outcome.ANSWERED, message="From the library."
)
MOMENT = "https://www.youtube.com/watch?v=abcdefghijk&t=60s"
SUMMARY = VideoSummary(video=VIDEO, headline="Sleep after lunch", passages=(EVIDENCE.passage,))


class FakeResearcher:
    def __init__(self, result: RunResult) -> None:
        self.result = result
        self.asked: list[str] = []
        self.languages: list[Language | None] = []
        self.reviews: list[tuple[str, bool, str]] = []

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        self.asked.append(question)
        self.languages.append(language)
        yield StepStarted(step_id="1", tool="search_library", detail="naps")
        yield StepFinished(step_id="1", tool="search_library", detail="1 video, 1 passage")
        yield StepFinished(step_id="2", tool="get_summary", detail="No such video", ok=False)
        yield self.result

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        if brief_id != BRIEF.brief_id:
            raise LookupError(f"There is no saved brief with the id {brief_id!r}.")
        self.reviews.append((brief_id, approved, note))
        decision = Review(approved=approved, draft_id=DRAFT.draft_id, reviewed_at=BRIEF.created_at, note=note)
        return BRIEF.reviewed(decision)


@pytest.fixture(autouse=True)
def nothing_from_this_machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # so a local .env is not found
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def use(monkeypatch: pytest.MonkeyPatch, result: RunResult = SAVED) -> tuple[FakeResearcher, list[Settings]]:
    researcher, given = FakeResearcher(result), list[Settings]()

    def build(settings: Settings | None = None) -> FakeResearcher:
        given.append(settings or Settings())
        return researcher

    monkeypatch.setattr(bootstrap, "build_researcher", build)
    return researcher, given


def run(*args: str) -> Any:
    return CliRunner().invoke(app, args)


def test_ask_prints_the_brief_apart_from_the_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    researcher, given = use(monkeypatch)

    result = run("ask", "Do naps help?")

    assert result.exit_code == 0
    assert researcher.asked == ["Do naps help?"]
    assert "Short naps help." in result.stdout
    assert Settings().agent_model in result.stdout
    assert "https://www.youtube.com/watch?v=abcdefghijk&t=60s" in result.stdout
    assert "search_library" not in result.stdout
    assert "  search_library: naps\n    ok: 1 video, 1 passage\n    failed: No such video" in result.stderr
    assert "saved: Saved as a draft." in result.stderr
    assert "8 model calls, 6 tool calls, 27 s, agent model cost $0.0022" in result.stderr
    assert "Brief id: b1" in result.stderr
    assert "Trace: https://trace.test/1" in result.stderr
    assert not given[0].share_traces


def test_the_language_can_be_chosen(monkeypatch: pytest.MonkeyPatch) -> None:
    researcher, _ = use(monkeypatch)

    run("ask", "Do naps help?")
    run("ask", "Do naps help?", "--language", "pt-BR")

    assert researcher.languages == [None, Language.PORTUGUESE]


def test_a_rejection_needs_a_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    researcher, _ = use(monkeypatch)

    result = run("review", "b1", "--reject")

    assert result.exit_code == 2
    assert "Say why" in result.stderr
    assert researcher.reviews == []


def test_a_trace_is_public_only_when_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    _, given = use(monkeypatch)

    assert run("ask", "Do naps help?", "--share").exit_code == 0

    assert given[0].share_traces


def test_ask_fails_and_names_the_claims_when_nothing_was_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, REFUSED)

    result = run("ask", "Do naps help?")

    assert result.exit_code == 1
    assert result.stdout == '- Naps cure all.\n  Remove this claim.\n  E1 says "Naps help."\n'
    assert "check_failed: Nothing was saved." in result.stderr
    assert "agent model cost unknown" in result.stderr


@pytest.mark.parametrize(
    ("answer", "printed"),
    [
        (
            ChannelList(as_of="2026-10-24", channels=(Channel(channel_id="c1", title="Sleep Lab"),)),
            ["Channels: 1, as of 2026-10-24", "- Sleep Lab"],
        ),
        (
            LatestList(as_of="2026-10-24", days=7, channel=None, items=(SUMMARY,)),
            [
                "New videos: 1, last 7 days",
                "- Sleep Lab, On naps: https://www.youtube.com/watch?v=abcdefghijk",
            ],
        ),
        (SummaryView(summary=SUMMARY), ["Summary: Sleep after lunch", f"- Naps help. ({MOMENT})"]),
        (
            MomentList(query="naps", hits=(SearchHit(video=VIDEO, passages=(EVIDENCE.passage,)),)),
            ["Moments: 1 in 1 video for: naps", f"- Naps help. ({MOMENT})"],
        ),
        (
            QuickAnswer(
                question="Do naps help?",
                parts=(AnswerPart(text="Yes.", cites=(1,)), AnswerPart(text="Short ones.", bullet=True)),
                moments=(CitedMoment(number=1, video=VIDEO, start_sec=60),),
                covered=True,
            ),
            ["not checked by this agent", f"- [1] Sleep Lab, On naps: {MOMENT}", "Yes. [1]\n- Short ones."],
        ),
        (
            NotAvailable(topic=LimitTopic.NEEDS_VIDEO_LINK),
            ["Not available: needs_video_link"],
        ),
    ],
    ids=lambda one: "" if isinstance(one, list) else one.kind,
)
def test_ask_prints_every_kind_of_answer(
    answer: Answer, printed: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use(monkeypatch, ANSWERED.model_copy(update={"answer": answer}))

    result = run("ask", "What is new?")

    assert result.exit_code == 0
    for text in printed:
        assert text in result.stdout
    assert "answered: From the library." in result.stderr


def test_a_proposal_is_shown_and_never_confirmed(monkeypatch: pytest.MonkeyPatch) -> None:
    proposal = Proposal(run_id="r1", action=ActionKind.FOLLOW, targets=("@sleeplab",))
    use(monkeypatch, ANSWERED.model_copy(update={"answer": proposal, "outcome": Outcome.NEEDS_CONFIRMATION}))

    result = run("ask", "Follow @sleeplab")

    assert result.exit_code == 0
    assert result.stdout == "Proposed, not done: follow 1\n- @sleeplab\n"
    assert "The command line can not confirm a change. Nothing was changed." in result.stderr


@pytest.mark.parametrize("command", [("ask", "Do naps help?"), ("review", "b1", "--approve")])
def test_a_missing_key_is_explained_without_a_traceback(command: tuple[str, ...]) -> None:
    result = run(*command)

    assert result.exit_code == 2
    assert result.stderr.startswith("OPENROUTER_API_KEY is not set.")
    assert isinstance(result.exception, SystemExit)


@pytest.mark.parametrize(("flag", "status"), [("--approve", "approved"), ("--reject", "rejected")])
def test_review_records_the_decision(flag: str, status: str, monkeypatch: pytest.MonkeyPatch) -> None:
    researcher, _ = use(monkeypatch)

    result = run("review", "b1", flag, "--note", "Read it twice.")

    assert (result.exit_code, result.stdout) == (0, f"b1: {status}\n")
    assert researcher.reviews == [("b1", flag == "--approve", "Read it twice.")]


def test_review_needs_a_decision_and_a_brief_that_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    researcher, _ = use(monkeypatch)

    assert run("review", "b1").exit_code == 2
    unknown = run("review", "b2", "--approve")

    assert unknown.exit_code == 1
    assert "There is no saved brief with the id 'b2'." in unknown.stderr
    assert researcher.reviews == []


def test_rebuild_says_what_it_made(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[Path] = []

    def build_library(folder: Path, embedder: object) -> Any:
        built.append(folder)
        return SimpleNamespace(counts={"videos": 12, "chunks": 605})

    monkeypatch.setattr(embedding, "FastEmbedEmbedder", object)
    monkeypatch.setattr(pipeline, "build_library", build_library)

    result = run("rebuild", "--data-dir", "library")

    assert (result.exit_code, result.stdout) == (0, "12 videos, 605 chunks\n")
    assert built == [Path("library")]


def test_library_shows_what_the_agent_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", str(Path(__file__).parents[1] / "data"))
    monkeypatch.setenv("SEMANTIC_SEARCH", "false")

    result = run("library", "--search", "sourdough")

    assert result.exit_code == 0
    assert "snapshot library, as of 2026-10-24: 9 channels" in result.stdout
    assert "By words: Bake the Perfect Sourdough Bread" in result.stdout


def test_library_explains_a_connection_that_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUBERIA_MCP_URL", "http://127.0.0.1:9/mcp")
    monkeypatch.setenv("TUBERIA_API_KEY", "key")

    result = run("library")

    assert result.exit_code == 1
    assert "CONNECTION_FAILED" in result.stderr
