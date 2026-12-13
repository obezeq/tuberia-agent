"""The check every draft must pass before it can be saved: first code, then a judge."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from tuberia_agent.domain.brief import BriefDraft, CheckReport, Claim, ClaimProblem, Support, Verdict
from tuberia_agent.domain.evidence import Evidence, PassageKind
from tuberia_agent.ports import ClaimJudge
from tuberia_agent.research.ledger import visible

MIN_SEARCHES = 2
MAX_PARALLEL = 4
MAX_QUOTED_CHARS = 300
WHOLE_BRIEF = "The whole brief"

_ADVICE = {
    Support.PARTIAL: "Remove the part of this claim that the evidence does not state",
    Support.UNSUPPORTED: "Remove this claim or cite evidence that states it",
    Support.SUPPORTED: "Rewrite this claim closer to the words of the evidence",
    Support.UNANSWERED: "Check the same draft again, because the judge gave no clear answer",
}


class CitedEvidence(Protocol):
    """What the agent was shown during this run."""

    def get(self, evidence_id: str) -> Evidence | None: ...


@dataclass(frozen=True)
class CheckedDraft:
    """A draft that passed, with the evidence it was checked against."""

    draft: BriefDraft
    evidence: tuple[Evidence, ...]
    report: CheckReport


class BriefChecker:
    """Holds the state of one run: make a new one for each."""

    def __init__(self, judge: ClaimJudge, threshold: float, max_checks: int = 3) -> None:
        self._judge = judge
        self._threshold = threshold
        self._checks_left = max_checks
        self._passed: dict[str, CheckedDraft] = {}
        self._verdicts: dict[tuple[Claim, tuple[Evidence, ...]], Verdict] = {}
        self._lock = Lock()

    def check(self, draft: BriefDraft, ledger: CitedEvidence, *, searches_made: int = 0) -> CheckReport:
        """Check a draft. Each call uses one check, except for a draft that already passed."""
        with self._lock:
            if known := self._passed.get(draft.draft_id):
                return known.report.model_copy(update={"checks_left": self._checks_left})
            if self._checks_left == 0:
                reason = "No checks are left in this run, so stop and say that this brief was not saved."
                return self._report(draft, (_problem(WHOLE_BRIEF, (), reason),))
            self._checks_left -= 1

            cited = {i: item for i in _cited_ids(draft) if (item := ledger.get(i)) is not None}
            if problems := tuple(_code_problems(draft, cited, searches_made)):
                return self._report(draft, problems)

            asked = [(claim, tuple(cited[i] for i in claim.evidence_ids)) for claim in draft.claims]
            verdicts = self._judge_all(asked)
            problems = tuple(
                _problem(claim.text, claim.evidence_ids, _reason(self._advice(verdict), evidence))
                for (claim, evidence), verdict in zip(asked, verdicts, strict=True)
                if not self._accepts(verdict)
            )
            report = self._report(draft, problems, verdicts)
            if report.passed:
                self._passed[draft.draft_id] = CheckedDraft(draft, tuple(cited.values()), report)
            return report

    def passed(self, draft_id: str) -> BriefDraft | None:
        checked = self._passed.get(draft_id)
        return checked.draft if checked else None

    def checked(self, draft_id: str) -> CheckedDraft | None:
        """The same draft with its evidence and report, for saving."""
        return self._passed.get(draft_id)

    def _judge_all(self, asked: list[tuple[Claim, tuple[Evidence, ...]]]) -> tuple[Verdict, ...]:
        new = [key for key in dict.fromkeys(asked) if key not in self._verdicts]
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
            # Each call runs in a copy of this context, so its trace span keeps the right parent.
            calls = {
                (claim, evidence): pool.submit(copy_context().run, self._judge.judge, claim, evidence)
                for claim, evidence in new
            }
        fresh = {key: call.result() for key, call in calls.items()}
        self._verdicts.update({key: verdict for key, verdict in fresh.items() if _is_clear(verdict)})
        return tuple(fresh.get(key) or self._verdicts[key] for key in asked)

    def _accepts(self, verdict: Verdict) -> bool:
        return (
            verdict.support is Support.SUPPORTED
            and verdict.confidence is not None
            and verdict.confidence >= self._threshold
        )

    @staticmethod
    def _advice(verdict: Verdict) -> str:
        unclear = verdict.support is Support.SUPPORTED and verdict.confidence is None
        return _ADVICE[Support.UNANSWERED if unclear else verdict.support]

    def _report(
        self, draft: BriefDraft, problems: tuple[ClaimProblem, ...], verdicts: tuple[Verdict, ...] = ()
    ) -> CheckReport:
        return CheckReport(
            draft_id=draft.draft_id,
            passed=not problems,
            problems=problems,
            verdicts=verdicts,
            checks_left=self._checks_left,
        )


def _is_clear(verdict: Verdict) -> bool:
    """Unclear answers are not cached, so checking again can get a better one."""
    return verdict.support is not Support.UNANSWERED and verdict.confidence is not None


def _cited_ids(draft: BriefDraft) -> dict[str, None]:
    """Every cited id once, in the order of the brief."""
    return dict.fromkeys([i for claim in draft.claims for i in claim.evidence_ids] + list(draft.quotes))


def _code_problems(
    draft: BriefDraft, cited: dict[str, Evidence], searches_made: int
) -> Iterator[ClaimProblem]:
    if not draft.claims and searches_made < MIN_SEARCHES:
        reason = f"Search the library at least {MIN_SEARCHES} times before saying that it has no answer."
        yield _problem(WHOLE_BRIEF, (), reason)
    citations = [(claim.text, i) for claim in draft.claims for i in claim.evidence_ids]
    for text, i in citations + [(f"Quote {i}", i) for i in draft.quotes]:
        if i not in cited:
            reason = f"{i} was never shown to you in this run, so cite an id that was or remove it."
            yield _problem(text, (i,), reason)
        elif not _inside_video(cited[i]):
            advice = f"Cite other evidence, because the time of {i} is outside the video"
            yield _problem(text, (i,), _reason(advice, (cited[i],)))
    for i in draft.quotes:
        if i in cited and not _is_verified_quote(cited[i]):
            advice = f"Take {i} out of the quotes, because it is not a verified quote"
            yield _problem(f"Quote {i}", (i,), _reason(advice, (cited[i],)))


def _inside_video(item: Evidence) -> bool:
    second, duration = item.passage.start_sec, item.passage.video.duration_sec
    return second is None or (second >= 0 and (duration is None or second <= duration))


def _is_verified_quote(item: Evidence) -> bool:
    return item.passage.kind is PassageKind.QUOTE and item.passage.verified


def _problem(claim: str, evidence_ids: tuple[str, ...], reason: str) -> ClaimProblem:
    return ClaimProblem(claim=claim, evidence_ids=evidence_ids, reason=reason)


def advice_only(reason: str) -> str:
    """The first line of a reason: what to do, in our words. What follows quotes the library, for a person."""
    return reason.partition("\n")[0]


def _reason(advice: str, evidence: tuple[Evidence, ...]) -> str:
    return f"{advice}.\n{_quoted(evidence)}"


def _quoted(evidence: tuple[Evidence, ...]) -> str:
    """Evidence is untrusted text: one line, shortened, and unable to close its quotation marks."""
    return ", ".join(f'{item.evidence_id} says "{_one_line(item.passage.text)}"' for item in evidence)


def _one_line(text: str) -> str:
    line = visible(text).replace('"', "'")
    return line if len(line) <= MAX_QUOTED_CHARS else f"{line[:MAX_QUOTED_CHARS].rstrip()}..."
