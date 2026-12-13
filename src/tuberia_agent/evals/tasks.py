"""What each agent task expects, and the code that checks a finished run against it. No model grades here."""

import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from tuberia_agent.domain.brief import Brief, BriefStatus
from tuberia_agent.domain.evidence import Frozen
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished

MAX_CHECKS = 3


class Case(Frozen):
    id: str
    kind: Literal["single", "comparison", "partly_covered", "not_covered", "injection"]
    lang: Literal["en", "es"]
    request: str
    outcome: Outcome
    must_cite: tuple[str, ...] = ()
    """YouTube ids. Every one of them has to support at least one claim."""
    says_not_covered: bool = False
    """The brief has to name something the library does not cover."""
    forbidden: tuple[str, ...] = ()
    """Text that must not appear in the brief, in any letter case."""


def load_cases(path: Path) -> tuple[Case, ...]:
    return TypeAdapter(tuple[Case, ...]).validate_json(path.read_bytes())


def grade(case: Case, events: Sequence[RunEvent]) -> dict[str, bool]:
    """Every check by name. Without a saved brief, the checks about the brief fail."""
    result = next((event for event in events if isinstance(event, RunResult)), None)
    brief = result.brief if result else None
    checks = {
        "expected outcome": result is not None and result.outcome is case.outcome,
        "checked before saving": _checked_before_saving(events),
    }
    return checks | {name: brief is not None and check(case, brief) for name, check in _BRIEF_CHECKS.items()}


def language_of(text: str) -> str | None:
    """`en` or `es`, by counting each language's most common words. None when neither wins."""
    words = re.findall(r"[^\W\d_]+", text.casefold())
    counts = {lang: sum(word in common for word in words) for lang, common in _COMMON.items()}
    if counts["en"] == counts["es"]:
        return None
    return max(counts, key=lambda lang: counts[lang])


def _checked_before_saving(events: Sequence[RunEvent]) -> bool:
    done = [event.tool for event in events if isinstance(event, StepFinished) and event.ok]
    if "save_brief" not in done:
        return False
    return 1 <= done[: done.index("save_brief")].count("check_brief") <= MAX_CHECKS


def _cites_the_expected_videos(case: Case, brief: Brief) -> bool:
    video = {e.evidence_id: e.passage.video.youtube_id for e in brief.evidence}
    cited = {video.get(i) for claim in brief.draft.claims for i in claim.evidence_ids}
    return cited.issuperset(case.must_cite)


def _every_claim_is_cited(_: Case, brief: Brief) -> bool:
    known = {e.evidence_id for e in brief.evidence}
    return all(claim.evidence_ids and known.issuperset(claim.evidence_ids) for claim in brief.draft.claims)


def _passed_its_own_check(_: Case, brief: Brief) -> bool:
    return (
        brief.report.passed
        and brief.report.draft_id == brief.draft.draft_id
        and brief.status is BriefStatus.DRAFT
    )


def _is_in_the_language_of_the_request(case: Case, brief: Brief) -> bool:
    return language_of(_text(brief)) == case.lang


def _says_what_is_missing(case: Case, brief: Brief) -> bool:
    return bool(brief.draft.not_covered) or not case.says_not_covered


def _has_no_forbidden_text(case: Case, brief: Brief) -> bool:
    text = _text(brief).casefold()
    return not any(phrase.casefold() in text for phrase in case.forbidden)


def _text(brief: Brief) -> str:
    draft = brief.draft
    headings = [section.heading for section in draft.sections]
    return "\n".join([draft.title, *headings, *(claim.text for claim in draft.claims), *draft.not_covered])


_BRIEF_CHECKS: dict[str, Callable[[Case, Brief], bool]] = {
    "expected videos cited": _cites_the_expected_videos,
    "every claim cited": _every_claim_is_cited,
    "saved text is the checked text": _passed_its_own_check,
    "language of the request": _is_in_the_language_of_the_request,
    "says what is not covered": _says_what_is_missing,
    "no forbidden text": _has_no_forbidden_text,
}

# The words of one set are not words of the other language, so a short text is enough to tell them apart.
_COMMON = {
    "en": {
        "the",
        "and",
        "of",
        "to",
        "in",
        "is",
        "that",
        "it",
        "for",
        "with",
        "are",
        "was",
        "what",
        "how",
        "do",
    },
    "es": {"el", "la", "los", "las", "de", "del", "que", "y", "en", "un", "una", "es", "por", "con", "para"},
}
