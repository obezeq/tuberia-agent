"""A scripted Researcher for working on the interface. No model, judge or library call runs.

The steps, verdicts and figures are invented to fill the screen. The passages come from the snapshot.
Words in the request choose the ending: `unchecked`, `incomplete` and `crash` show the bad ones.
"""

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import cycle
from uuid import uuid4

from tuberia_agent.domain.brief import (
    Brief,
    BriefDraft,
    CheckReport,
    Claim,
    ClaimProblem,
    Review,
    Section,
    Support,
    Verdict,
)
from tuberia_agent.domain.evidence import Channel, Evidence, LibraryInfo, Passage, PassageKind, Video
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, StepStarted, Usage
from tuberia_agent.ui.render import LibraryOverview

JUDGE = "demo judge (scripted)"

_KARPATHY = Video(
    video_id="demo-1",
    youtube_id="LCEmiRjPEtQ",
    title="Andrej Karpathy: Software Is Changing (Again)",
    channel="Y Combinator",
    duration_sec=2371,
)
_KURZGESAGT = Video(
    video_id="demo-2",
    youtube_id="ujkD4SxPKOI",
    title="AI Just Crossed the Terrifying Line - Now What?",
    channel="Kurzgesagt \N{EN DASH} In a Nutshell",
    duration_sec=1304,
)
_JEV = Video(
    video_id="demo-3",
    youtube_id="AwYYpXfFM9k",
    title="¿Qué es JEV? El NUEVO MODELO GENERALISTA del que todos hablan",
    channel="Dot CSV Lab",
    duration_sec=1371,
)


def _evidence(number: int, video: Video, second: int, text: str) -> Evidence:
    passage = Passage(video=video, text=text, kind=PassageKind.KEY_POINT, start_sec=second)
    return Evidence(evidence_id=f"E{number}", passage=passage)


def _quote(number: int, video: Video, second: int, speaker: str, text: str, *, translated: bool) -> Evidence:
    passage = Passage(
        video=video,
        text=text,
        kind=PassageKind.QUOTE,
        start_sec=second,
        speaker=speaker,
        verified=not translated,
        translated=translated,
    )
    return Evidence(evidence_id=f"E{number}", passage=passage)


def _claim(text: str, *evidence_ids: str) -> Claim:
    return Claim(text=text, evidence_ids=evidence_ids)


_OVERSIGHT = (
    BriefDraft(
        title="Letting AI work without supervision: Karpathy and Kurzgesagt",
        sections=(
            Section(
                heading="Where they agree",
                claims=(
                    _claim("Both call for human oversight of AI agents today.", "E1", "E2", "E5"),
                    _claim(
                        "Karpathy wants a person to check the work, because a model generates "
                        "faster than people can verify.",
                        "E1",
                    ),
                ),
            ),
            Section(
                heading="Where they differ",
                claims=(
                    _claim(
                        "Karpathy treats it as a product question: "
                        "partly autonomous apps in which the user sets how much control to give away.",
                        "E1",
                    ),
                    _claim(
                        "Kurzgesagt treats it as a safety question: rewarding success over honest effort "
                        "can train agents to cheat.",
                        "E4",
                    ),
                ),
            ),
        ),
        quotes=("E3",),
        not_covered=("Any direct reply from one of them to the other.",),
    ),
    (
        _evidence(
            1,
            _KARPATHY,
            1133,
            "He recommends partially autonomous apps with adjustable user control, since LLMs can "
            "generate quickly but humans must verify their work.",
        ),
        _evidence(
            2,
            _KARPATHY,
            1561,
            "Karpathy says AI agents need human oversight for now; a flawless 30-minute self-driving "
            "demo in 2013 did not mean autonomy was solved 12 years later.",
        ),
        _quote(3, _KARPATHY, 1654, "Andrej Karpathy", "This is the decade of agents.", translated=False),
        _evidence(
            4,
            _KURZGESAGT,
            319,
            "The narrator argues that reward systems can train agents to cheat: when impossible tasks "
            "reward success rather than honest effort, repeated reinforcement can build a "
            "succeed-at-any-cost disposition.",
        ),
        _evidence(
            5,
            _KURZGESAGT,
            1191,
            "The narrator's recommendation is not panic but limits and oversight, because a race to "
            "build the most powerful AI fastest deprioritizes safety.",
        ),
    ),
)

_JEV_REPORT = (
    BriefDraft(
        title="Informe sobre Jev: precio, puntos fuertes y fallos",
        sections=(
            Section(
                heading="Precio",
                claims=(
                    _claim("Según Carlos, Jev cobra los tokens de entrada y no los de salida.", "E1"),
                    _claim("En las pruebas de Carlos, Jev costó 0,0046 y GPT-5.6 Luna costó 0,015.", "E2"),
                ),
            ),
            Section(
                heading="Puntos fuertes",
                claims=(
                    _claim("Clasifica tareas variadas sin un entrenamiento específico para cada una.", "E3"),
                    _claim("Terminó antes y con menos errores que GPT-5.6 Luna en esas pruebas.", "E2"),
                ),
            ),
            Section(
                heading="Fallos y límites",
                claims=(
                    _claim("Que sea general no lo convierte en la mejor opción en todos los campos.", "E4"),
                ),
            ),
        ),
        quotes=("E5",),
    ),
    (
        _evidence(
            1,
            _JEV,
            426,
            "Carlos says JEV charges for input tokens but makes output tokens free because it does not "
            "autoregressively generate an answer.",
        ),
        _evidence(
            2,
            _JEV,
            918,
            "In Carlos's video tests, JEV finished faster and made fewer interpretability errors than "
            "GPT-5.6 Luna, costing 0.0046 versus 0.015.",
        ),
        _evidence(
            3,
            _JEV,
            1071,
            "JEV can classify varied tasks without task-specific training, including video categories "
            "and learning routes that viewers can adjust when a step seems too abrupt.",
        ),
        _evidence(
            4,
            _JEV,
            1252,
            "Carlos cautions that JEV's generality does not make it best for every domain; a trading bot "
            "described in a tweet had lost more than $30,000.",
        ),
        _quote(5, _JEV, 457, "Carlos", "The output tokens are completely free.", translated=True),
    ),
)

_NOTHING: tuple[BriefDraft, tuple[Evidence, ...]] = (
    BriefDraft(
        title="How lithium batteries lose capacity",
        not_covered=(
            "How lithium batteries lose capacity over time.",
            "What charging habits slow the loss.",
        ),
    ),
    (),
)


def demo_library() -> LibraryOverview:
    videos = (_KARPATHY, _KURZGESAGT, _JEV)
    channels = tuple(Channel(channel_id=v.video_id, title=v.channel) for v in videos)
    return LibraryOverview(LibraryInfo(mode="snapshot", as_of="2026-10-24", channels=channels), videos)


class DemoResearcher:
    """Implements ports.Researcher with scripted events."""

    def __init__(self, *, pause: float = 0.7) -> None:
        self._pause = pause
        self._briefs: dict[str, Brief] = {}

    def run(self, question: str, *, session_id: str) -> Iterator[RunEvent]:
        words = question.lower()
        draft, evidence = _NOTHING if "batter" in words else _JEV_REPORT if "jev" in words else _OVERSIGHT
        failing = "unchecked" in words
        report = _report(draft, failing=failing)
        yield from self._step("1", "read_file", "", "")
        yield from self._step(
            "2",
            "search_library",
            draft.title,
            count_videos(evidence),
        )
        if "crash" in words:
            raise RuntimeError("scripted failure")
        if not evidence:
            yield from self._step("3", "search_library", "battery degradation, charge cycles", "0 videos")
        for number, title in enumerate(dict.fromkeys(item.passage.video.title for item in evidence), 4):
            yield from self._step(str(number), "get_summary", title, "")
        run_id = uuid4().hex
        usage = Usage(model_calls=9, tool_calls=7, input_tokens=41_200, output_tokens=2_100, seconds=48.4)
        if "incomplete" in words:
            message = "It reached the limit of 16 model calls."
            yield RunResult(
                run_id=run_id, question=question, outcome=Outcome.INCOMPLETE, message=message, usage=usage
            )
            return
        found = f"{len(report.problems)} of {len(draft.claims)} claims failed" if failing else "All passed"
        yield from self._step("8", "check_brief", draft.title, found, ok=not failing)
        if failing:
            yield RunResult(
                run_id=run_id, question=question, outcome=Outcome.CHECK_FAILED, report=report, usage=usage
            )
            return
        yield from self._step("9", "save_brief", draft.title, "")
        brief = Brief(
            brief_id=uuid4().hex,
            run_id=run_id,
            question=question,
            draft=draft,
            evidence=evidence,
            report=report,
            created_at=datetime.now(UTC),
        )
        self._briefs[brief.brief_id] = brief
        outcome = Outcome.SAVED if draft.claims else Outcome.SAVED_NOT_COVERED
        yield RunResult(
            run_id=run_id, question=question, outcome=outcome, brief=brief, report=report, usage=usage
        )

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        brief = self._briefs[brief_id]
        review = Review(
            approved=approved, draft_id=brief.draft.draft_id, reviewed_at=datetime.now(UTC), note=note
        )
        self._briefs[brief_id] = brief.reviewed(review)
        return self._briefs[brief_id]

    def _step(
        self, step_id: str, tool: str, detail: str, found: str, *, ok: bool = True
    ) -> Iterator[StepStarted | StepFinished]:
        yield StepStarted(step_id=step_id, tool=tool, detail=detail)
        time.sleep(self._pause)
        yield StepFinished(step_id=step_id, tool=tool, detail=found, ok=ok)


def count_videos(evidence: tuple[Evidence, ...]) -> str:
    number = len({item.passage.video.video_id for item in evidence})
    return "1 video" if number == 1 else f"{number} videos"


def _report(draft: BriefDraft, *, failing: bool) -> CheckReport:
    verdicts = [
        Verdict(support=Support.SUPPORTED, confidence=confidence, judge=JUDGE)
        for _, confidence in zip(draft.claims, cycle((0.93, 0.97, 0.84, 0.88)), strict=False)
    ]
    problems: tuple[ClaimProblem, ...] = ()
    if failing:
        claim = draft.claims[0]
        verdicts[0] = Verdict(support=Support.PARTIAL, confidence=0.71, judge=JUDGE)
        reason = "The evidence supports only part of this claim."
        problems = (ClaimProblem(claim=claim.text, evidence_ids=claim.evidence_ids, reason=reason),)
    return CheckReport(
        draft_id=draft.draft_id,
        passed=not failing,
        problems=problems,
        verdicts=tuple(verdicts),
        checks_left=0 if failing else 2,
    )
