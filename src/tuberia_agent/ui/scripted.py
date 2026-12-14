"""A scripted Researcher for working on the interface. No model, judge or library call runs.

The steps, verdicts and figures are invented to fill the screen. The passages come from the snapshot.
Words in the request choose the ending: `unchecked`, `incomplete` and `crash` show the bad ones, `channels`
gives a list, and `follow` something to confirm.
"""

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import cycle
from pathlib import Path
from typing import Any
from uuid import uuid4

from tuberia_agent.domain.action import MAX_TARGETS, ActionKind, ActionResult, ActionStatus, Proposal
from tuberia_agent.domain.answer import Answer, ChannelList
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
from tuberia_agent.domain.run import (
    JudgedClaims,
    Outcome,
    RunEvent,
    RunResult,
    ServerCall,
    StepFinished,
    StepStarted,
    Usage,
)
from tuberia_agent.ui.labels import count
from tuberia_agent.ui.scripted_texts import DIABETES, JEV, OVERSIGHT, Hits
from tuberia_agent.ui.snapshot import passages_of, snapshot_overview

JUDGE = "no judge (scripted)"
_SEARCHES = ("search_moments", "search_summaries")
_FIRST_FREE_NUMBER = 100
"""Passages that no script cites are numbered from here, so they never share a number with one that is."""


class ScriptedResearcher:
    """Implements ports.Researcher with scripted events."""

    def __init__(self, data_dir: Path, *, pause: float = 0.7) -> None:
        self._pause = pause
        self._briefs: dict[str, Brief] = {}
        self._library = snapshot_overview(data_dir)
        self._passages = passages_of(data_dir, self._library)

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        """The scripts have one fixed text each, so `language` changes nothing. The page says so."""
        words = question.lower()
        if "follow" in words:
            yield from self._answer(question, "propose_follow", _proposal(words), Outcome.NEEDS_CONFIRMATION)
            return
        if "channels" in words:
            info = self._library.info
            listed = ChannelList(as_of=info.as_of, channels=info.channels)
            yield from self._answer(question, "show_channels", listed, Outcome.ANSWERED)
            return
        script = DIABETES if "diabet" in words else JEV if "jev" in words else OVERSIGHT
        draft, evidence = script.draft, script.evidence
        failing = "unchecked" in words
        report = _report(draft, failing=failing)
        method = {"file_path": "/skills/research-brief/SKILL.md"}
        yield from self._step("1", "read_file", "Reading the research method", "Done", method, seconds=0.02)
        for number, (asked, hits) in enumerate(script.searches, 1):
            found = self._found(hits)
            line = f"{count(len(hits), 'video')}, {count(len(found), 'passage')}"
            query, _, words_too = asked.partition(" | words: ")
            sent = {"query": query} | ({"keywords": words_too.split(", ")} if words_too else {})
            yield from self._step(
                f"search-{number}", "search_library", asked, line, sent, _SEARCHES, 1.2, evidence=found
            )
        if "crash" in words:
            raise RuntimeError("scripted failure")
        for video in dict.fromkeys(item.passage.video for item in evidence):
            cited = tuple(item for item in evidence if item.passage.video == video)
            read = cited + self._numbered(self._passages[video.youtube_id])
            line = f"{video.title}: {count(len(read), 'passage')}"
            yield from self._step(
                video.youtube_id,
                "get_summary",
                "Opening a full summary",
                line,
                {"video": video.youtube_id},
                ("get_summary",),
                0.4,
                evidence=read,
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
        judged = JudgedClaims(judge="a scripted judge", claims=len(draft.claims)) if draft.claims else None
        yield from self._step(
            "check",
            "check_brief",
            "Checking every claim against its evidence",
            checked,
            {"draft": draft.model_dump(mode="json")},
            seconds=1.9 if judged else 0.02,
            judged=judged,
        )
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
        checked_id = {"draft_id": draft.draft_id}
        yield from self._step(
            "save", "save_brief", "Saving the checked draft", "Draft saved", checked_id, seconds=0.02
        )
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

    def _answer(self, question: str, tool: str, answer: Answer, outcome: Outcome) -> Iterator[RunEvent]:
        sent = {"channels": list(answer.targets)} if isinstance(answer, Proposal) else {}
        yield from self._step("1", tool, "", "Done", sent, seconds=0.02)
        usage = Usage(model_calls=1, tool_calls=1, input_tokens=3_100, output_tokens=40, seconds=2.1)
        yield RunResult(run_id=uuid4().hex, question=question, outcome=outcome, answer=answer, usage=usage)

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        brief = self._briefs[brief_id]
        review = Review(
            approved=approved, draft_id=brief.draft.draft_id, reviewed_at=datetime.now(UTC), note=note
        )
        self._briefs[brief_id] = brief.reviewed(review)
        return self._briefs[brief_id]

    def _step(
        self,
        step_id: str,
        tool: str,
        detail: str,
        found: str,
        arguments: dict[str, Any],
        calls: tuple[str, ...] = (),
        seconds: float = 0,
        *,
        judged: JudgedClaims | None = None,
        evidence: tuple[Evidence, ...] = (),
    ) -> Iterator[StepStarted | StepFinished]:
        """`calls`, `judged` and `seconds` are as invented as the rest: what such a step usually does."""
        yield StepStarted(step_id=step_id, tool=tool, detail=detail, arguments=arguments)
        time.sleep(self._pause)
        yield StepFinished(
            step_id=step_id,
            tool=tool,
            detail=found,
            evidence=evidence,
            calls=tuple(ServerCall(tool=name) for name in calls),
            judged=judged,
            seconds=seconds,
        )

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


def _proposal(words: str) -> Proposal:
    """The handles in the request, or two when it has none."""
    named = [word.rstrip(".,") for word in words.split() if word.startswith("@") and len(word) > 1]
    targets = tuple(dict.fromkeys(named))[:MAX_TARGETS] or ("@ycombinator", "@kurzgesagt")
    return Proposal(run_id=uuid4().hex, action=ActionKind.FOLLOW, targets=targets)


class ScriptedDesk:
    """Implements ports.ActionDesk. Nothing is sent anywhere: the first channel is new, the rest are not."""

    def __init__(self, *, pause: float = 1.4) -> None:
        self._pause = pause

    def confirm(self, proposal: Proposal) -> tuple[ActionResult, ...]:
        time.sleep(self._pause)
        return tuple(
            ActionResult(
                target=target, status=ActionStatus.ALREADY_FOLLOWED if place else ActionStatus.FOLLOWED
            )
            for place, target in enumerate(proposal.targets)
        )

    def refresh(self, proposal_id: str) -> tuple[ActionResult, ...]:
        return ()

    def cancel(self, proposal_id: str) -> None:
        pass

    def close(self) -> None:
        pass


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
