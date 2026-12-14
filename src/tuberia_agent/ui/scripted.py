"""A scripted Researcher for working on the interface. No model, judge or library call runs.

The steps, verdicts and figures are invented to fill the screen. The passages come from the snapshot.
Words in the request choose the ending: `unchecked`, `incomplete` and `crash` show the bad ones.
"""

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import cycle
from pathlib import Path
from uuid import uuid4

from tuberia_agent.domain.brief import (
    Brief,
    BriefDraft,
    CheckReport,
    ClaimProblem,
    Review,
    Support,
    Verdict,
)
from tuberia_agent.domain.evidence import Evidence, Passage
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, StepStarted, Usage
from tuberia_agent.ui.labels import count
from tuberia_agent.ui.scripted_texts import DIABETES, JEV, OVERSIGHT, Hits
from tuberia_agent.ui.snapshot import passages_of, snapshot_overview

JUDGE = "no judge (scripted)"
_FIRST_FREE_NUMBER = 100
"""Passages that no script cites are numbered from here, so they never share a number with one that is."""


class ScriptedResearcher:
    """Implements ports.Researcher with scripted events."""

    def __init__(self, data_dir: Path, *, pause: float = 0.7) -> None:
        self._pause = pause
        self._briefs: dict[str, Brief] = {}
        self._passages = passages_of(data_dir, snapshot_overview(data_dir))

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        """The scripts have one fixed text each, so `language` changes nothing. The page says so."""
        words = question.lower()
        script = DIABETES if "diabet" in words else JEV if "jev" in words else OVERSIGHT
        draft, evidence = script.draft, script.evidence
        failing = "unchecked" in words
        report = _report(draft, failing=failing)
        yield from self._step("1", "read_file", "Reading the research method", "Done")
        for number, (asked, hits) in enumerate(script.searches, 1):
            found = self._found(hits)
            line = f"{count(len(hits), 'video')}, {count(len(found), 'passage')}"
            yield from self._step(f"search-{number}", "search_library", asked, line, evidence=found)
        if "crash" in words:
            raise RuntimeError("scripted failure")
        for video in dict.fromkeys(item.passage.video for item in evidence):
            cited = tuple(item for item in evidence if item.passage.video == video)
            read = cited + self._numbered(self._passages[video.youtube_id])
            line = f"{video.title}: {count(len(read), 'passage')}"
            yield from self._step(
                video.youtube_id, "get_summary", "Opening a full summary", line, evidence=read
            )
        run_id = uuid4().hex
        usage = Usage(model_calls=9, tool_calls=7, input_tokens=41_200, output_tokens=2_100, seconds=48.4)
        if "incomplete" in words:
            message = (
                "The run ended before a brief was ready, so nothing was saved. "
                "The limit of 16 model calls was reached."
            )
            yield RunResult(
                run_id=run_id, question=question, outcome=Outcome.INCOMPLETE, message=message, usage=usage
            )
            return
        checked = f"{count(len(report.problems), 'problem')} found, 0 checks left" if failing else "Passed"
        yield from self._step("check", "check_brief", "Checking every claim against its evidence", checked)
        if failing:
            message = "Some claims did not pass the check, so nothing was saved."
            yield RunResult(
                run_id=run_id,
                question=question,
                outcome=Outcome.CHECK_FAILED,
                message=message,
                report=report,
                usage=usage,
            )
            return
        yield from self._step("save", "save_brief", "Saving the checked draft", "Draft saved")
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
        self, step_id: str, tool: str, detail: str, found: str, *, evidence: tuple[Evidence, ...] = ()
    ) -> Iterator[StepStarted | StepFinished]:
        yield StepStarted(step_id=step_id, tool=tool, detail=detail)
        time.sleep(self._pause)
        yield StepFinished(step_id=step_id, tool=tool, detail=found, evidence=evidence)

    def _found(self, hits: Hits) -> tuple[Evidence, ...]:
        """One passage of the snapshot for each second a search found."""
        passages = []
        for video, seconds in hits:
            at = {passage.start_sec: passage for passage in reversed(self._passages[video])}
            passages += [at[second] for second in seconds if second in at]
        return self._numbered(passages)

    def _numbered(self, passages: list[Passage]) -> tuple[Evidence, ...]:
        """The number of a passage is its place in the snapshot, so the same one always has the same."""
        every = [passage for video in self._passages.values() for passage in video]
        return tuple(
            Evidence(evidence_id=f"E{_FIRST_FREE_NUMBER + every.index(passage)}", passage=passage)
            for passage in passages
        )


def _report(draft: BriefDraft, *, failing: bool) -> CheckReport:
    verdicts = [
        Verdict(support=Support.SUPPORTED, confidence=confidence, judge=JUDGE)
        for _, confidence in zip(draft.claims, cycle((0.93, 0.97, 0.84, 0.88)), strict=False)
    ]
    problems: tuple[ClaimProblem, ...] = ()
    if failing:
        claim = draft.claims[0]
        verdicts[0] = Verdict(support=Support.PARTIAL, confidence=0.71, judge=JUDGE)
        reason = "Remove the part of this claim that the evidence does not state."
        problems = (ClaimProblem(claim=claim.text, evidence_ids=claim.evidence_ids, reason=reason),)
    return CheckReport(
        draft_id=draft.draft_id,
        passed=not failing,
        problems=problems,
        verdicts=tuple(verdicts),
        checks_left=0 if failing else 2,
    )
