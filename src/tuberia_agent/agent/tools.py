"""The tools the model sees. Each returns text for the model and a note for the person watching."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from inspect import getdoc
from threading import Lock
from typing import Annotated, Literal

from langchain_core.tools import BaseTool, StructuredTool, ToolException
from pydantic import Field, ValidationError

from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.agent.steps import StepNote
from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport
from tuberia_agent.domain.evidence import Evidence, LibraryInfo, Video
from tuberia_agent.domain.language import Language
from tuberia_agent.ports import Library, LibraryError
from tuberia_agent.research.checking import BriefChecker, advice_only
from tuberia_agent.research.ledger import EvidenceLedger, clock, flatten, render_evidence, render_untrusted
from tuberia_agent.research.retrieval import search_library
from tuberia_agent.research.saving import DraftNotPassed

SaveDraft = Callable[[str], Brief]
"""Saves the checked draft with this id, or raises DraftNotPassed. The runner binds the run to it."""

ToolResult = tuple[str, StepNote]
ChannelTitle = Annotated[
    str | None, Field(description="Only this channel. Its exact title, as listed before the question.")
]


class ResearchTools:
    """The tools of one run and everything they remember. Never shared between runs."""

    def __init__(
        self,
        library: Library,
        info: LibraryInfo,
        checker: BriefChecker,
        save: SaveDraft,
        limits: AgentLimits,
        language: Language,
    ) -> None:
        self._library = library
        self._info = info
        self._checker = checker
        self._save = save
        self._limits = limits
        self._language = language
        self._ledger = EvidenceLedger()
        self._lock = Lock()  # The model may call several tools in one turn, and they run in parallel.
        self._searches = 0
        self._full_summaries = 0
        self.report: CheckReport | None = None
        self.brief: Brief | None = None

    def as_list(self) -> list[BaseTool]:
        functions: list[Callable[..., ToolResult]] = [
            self.search_library,
            self.get_summary,
            self.list_recent,
            self.check_brief,
            self.save_brief,
        ]
        return [
            StructuredTool.from_function(
                function,
                description=getdoc(function),
                response_format="content_and_artifact",
                handle_tool_error=True,
                handle_validation_error=_explain,
            )
            for function in functions
        ]

    def search_library(
        self,
        query: Annotated[
            str, Field(min_length=2, max_length=200, description="What you want to know, as a sentence.")
        ],
        keywords: Annotated[
            list[Annotated[str, Field(max_length=60)]],
            Field(max_length=3, description="Names, numbers or exact terms. Any of them may match."),
        ] = [],  # noqa: B006 - never changed, and the model sees a plain empty list as the default
        channel: ChannelTitle = None,
    ) -> ToolResult:
        """Find videos by meaning and by exact words. Returns up to 8 videos with numbered evidence.

        These are the closest matches, not proof that the library covers the topic."""
        with self._library_errors():
            result = search_library(self._library, query, keywords, channel)
        with self._lock:
            self._searches += 1
        if not result.hits:
            return _with_warning(result.warning, "No matches. Try other words."), StepNote(line="No matches")
        lines: list[str] = []
        found: list[Evidence] = []
        for hit in result.hits:
            shown = self._ledger.add(hit.passages)
            found += shown
            lines += [_video_line(hit.video), *map(render_evidence, shown)]
        line = f"{_count(len(result.hits), 'video')}, {_count(len(found), 'passage')}"
        if result.warning:
            line += " (one of the two searches failed)"
        return _with_warning(result.warning, render_untrusted(lines)), StepNote(
            line=line, evidence=tuple(found)
        )

    def get_summary(
        self,
        video: Annotated[str, Field(description="The video id from a search result or from list_recent.")],
        detail: Annotated[
            Literal["full", "compact"],
            Field(description="full before citing in depth, compact to decide if it is worth opening."),
        ] = "full",
    ) -> ToolResult:
        """Open the summary of one video: numbered evidence, quotes, disagreements and open questions."""
        with self._lock:
            if detail == "full" and self._full_summaries >= self._limits.full_summaries:
                raise ToolException("No full summaries left in this run. Use detail=compact.")
            self._full_summaries += detail == "full"
        with self._library_errors():
            summary = self._library.get_summary(video, detail=detail)
        lines = [_video_line(summary.video)]
        if summary.headline:
            lines.append(f"Headline: {flatten(summary.headline)}")
        shown = self._ledger.add(summary.passages)
        heading = None
        for evidence in shown:
            if evidence.passage.heading and evidence.passage.heading != heading:
                heading = evidence.passage.heading
                lines.append(f"# {flatten(heading)}")
            lines.append(render_evidence(evidence))
        line = f"{flatten(summary.video.title)}: {_count(len(shown), 'passage')}"
        return render_untrusted(lines), StepNote(line=line, evidence=tuple(shown))

    def list_recent(
        self,
        days: Annotated[int, Field(ge=1, le=90, description="How many days to look back.")],
        channel: ChannelTitle = None,
    ) -> ToolResult:
        """List newly added videos, newest first. Only titles: nothing here can be cited."""
        with self._library_errors():
            videos = self._library.latest(days=days, channel=channel)
        if not videos:
            return f"No videos were added in the last {days} days.", StepNote(line="No videos")
        return render_untrusted(map(_video_line, videos)), StepNote(line=_count(len(videos), "video"))

    def check_brief(self, draft: BriefDraft) -> ToolResult:
        """Check a draft: every claim against the evidence it cites. Returns a draft_id, or what to repair.

        Required before saving. Checks are few, so send a complete draft. Evidence ids look like "E12"."""
        written = self._language.is_contradicted_by(draft.prose)
        if written is not None:
            wanted = self._language.english_name
            raise ToolException(
                f"The draft is in {written.english_name}. Write it again in {wanted}: "
                "title, headings, claims and gaps. This did not use a check."
            )
        with self._lock:
            if self._no_checks_left() and self._checker.passed(draft.draft_id) is None:
                raise ToolException("No checks are left in this run. Stop without saving.")
            self.report = report = self._checker.check(draft, self._ledger, searches_made=self._searches)
        head = f"draft_id: {report.draft_id}\npassed: {str(report.passed).lower()}"
        if report.passed:
            return f"{head}\nCall save_brief with this draft_id.", StepNote(line="Passed")
        left = _count(report.checks_left, "check")
        problems = "\n".join(
            f"- {flatten(problem.claim)} [{', '.join(problem.evidence_ids)}]: {advice_only(problem.reason)}"
            for problem in report.problems
        )
        cited = dict.fromkeys(i for problem in report.problems for i in problem.evidence_ids)
        if evidence := [item for i in cited if (item := self._ledger.get(i)) is not None]:
            problems += f"\nWhat they cite. {render_untrusted(map(render_evidence, evidence))}"
        advice = (
            "Repair only these and check again."
            if report.checks_left
            else "No checks left. Stop without saving."
        )
        head += f"\nchecks_left: {report.checks_left}\nProblems:"
        return (
            f"{head}\n{problems}\n{advice}",
            StepNote(line=f"{_count(len(report.problems), 'problem')} found, {left} left"),
        )

    def save_brief(
        self, draft_id: Annotated[str, Field(description="The draft_id of the check that passed.")]
    ) -> ToolResult:
        """Save the checked draft privately, for a person to review. This is the last step of a run."""
        with self._lock:
            if self.brief is not None and self.brief.draft.draft_id != draft_id:
                raise ToolException("This run already saved a brief. Stop here.")
            try:
                self.brief = self._save(draft_id)
            except DraftNotPassed as error:
                raise ToolException(str(error)) from error
        return f"brief_id: {self.brief.brief_id}\nstatus: {self.brief.status}", StepNote(line="Draft saved")

    def _no_checks_left(self) -> bool:
        """Asked here, so the last report keeps the claims that failed, for the person to read."""
        return self.report is not None and not self.report.passed and self.report.checks_left == 0

    @contextmanager
    def _library_errors(self) -> Iterator[None]:
        """Tell the model what went wrong, so it can try something else."""
        try:
            yield
        except LibraryError as error:
            hint = ""
            if error.code == "CHANNEL_NOT_FOUND":
                hint = " Channels: " + "; ".join(flatten(channel.title) for channel in self._info.channels)
            raise ToolException(f"{error.code}: {flatten(error.detail)}{hint}") from error


def _video_line(video: Video) -> str:
    facts = [f"Video: {flatten(video.title)}", f"channel: {flatten(video.channel)}", f"id: {video.video_id}"]
    if video.duration_sec is not None:
        facts.append(f"length: {clock(video.duration_sec)}")
    if video.added_on is not None:
        facts.append(f"added: {video.added_on}")
    return " | ".join(facts)


def _explain(error: object) -> str:
    """Name the field and the problem. The default message would repeat the whole draft."""
    if not isinstance(error, ValidationError):
        return "The arguments are not valid."
    problems = [
        f"{'.'.join(map(str, one['loc'])) or 'draft'}: {one['msg']}"
        for one in error.errors(include_input=False, include_url=False)
    ]
    return "The arguments are not valid. " + " | ".join(problems)


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _with_warning(warning: str | None, text: str) -> str:
    return f"{warning}\n{text}" if warning else text
