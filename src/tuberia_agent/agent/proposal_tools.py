"""Tools that propose a change to the person's account. They change nothing: a person confirms first.

The model names the targets, and code proves that the person wrote them. A proposal only ever holds an
address found in the request, so no text from a video, a title or the model can choose one.
"""

from typing import Annotated

from langchain_core.tools import BaseTool, ToolException
from pydantic import Field

from tuberia_agent.actions import addresses
from tuberia_agent.agent.ending import Ending
from tuberia_agent.agent.steps import StepNote
from tuberia_agent.agent.toolkit import ToolResult, as_tools, count, in_their_words, library_errors
from tuberia_agent.domain.action import MAX_TARGETS, ActionKind, Proposal
from tuberia_agent.domain.answer import LimitTopic, NotAvailable, SummaryView
from tuberia_agent.domain.evidence import LibraryInfo, VideoSummary
from tuberia_agent.ports import Library, LibraryError
from tuberia_agent.research.ledger import flatten

SHOWN = "It already exists and was shown to the person. The request is finished."
PROPOSED = "A person decides now. Nothing has changed. The request is finished."
EXPLAINED = "The person was told why this is not possible. The request is finished."
_NO_SUMMARY_YET = ("VIDEO_NOT_FOUND", "SUMMARY_NOT_READY")

LeftOver = Annotated[
    str,
    Field(description="Anything else the request asks for, word for word. Empty when nothing is left."),
]


def why_no_changes(info: LibraryInfo) -> LimitTopic:
    """The demo has no account. A connected one can be read only, when the app keeps changes off."""
    return LimitTopic.NEEDS_ACCOUNT if info.mode == "snapshot" else LimitTopic.CHANGES_OFF


class ProposalTools:
    """The proposals of one run. Nothing in here can reach a tool that changes an account."""

    def __init__(
        self,
        library: Library,
        info: LibraryInfo,
        request: str,
        run_id: str,
        ending: Ending,
        *,
        can_propose: bool,
    ) -> None:
        self._library = library
        self._info = info
        self._request = request
        self._run_id = run_id
        self._ending = ending
        self._can_propose = can_propose
        named = addresses.find(request)
        self._channels = {one.canonical for one in named if one.kind == "channel"}
        self._videos = {one.canonical for one in named if one.kind == "video"}

    def as_list(self) -> list[BaseTool]:
        return as_tools([self.propose_follow, self.propose_summary])

    def propose_follow(
        self,
        channels: Annotated[
            list[str],
            Field(
                min_length=1, max_length=50, description="Every channel to follow, as written in the request."
            ),
        ],
        left_over: LeftOver = "",
    ) -> ToolResult:
        """Propose to follow or monitor the channels the request names. A person confirms it. Ends the run.

        Only when the request itself asks for it, and before any search. If the request also asks for
        something else, propose this first and put the rest in left_over."""
        self._refuse_after_reading()
        if not self._can_propose:
            return self._not_available(why_no_changes(self._info))
        targets, without_address = self._sort_channels(channels)
        if not targets:
            return self._not_available(LimitTopic.NEEDS_CHANNEL_ADDRESS, without_address)
        proposal = Proposal(
            run_id=self._run_id,
            action=ActionKind.FOLLOW,
            targets=targets[:MAX_TARGETS],
            left_out=(*without_address, *targets[MAX_TARGETS:]),
        )
        self._ending.give(proposal, self._rest(left_over))
        return PROPOSED, StepNote(line=f"{count(len(proposal.targets), 'channel')} to confirm")

    def propose_summary(
        self,
        video: Annotated[str, Field(description="The video link, copied from the request.")],
        left_over: LeftOver = "",
    ) -> ToolResult:
        """Propose a new summary of the video link in the request. A person confirms it. Ends the run.

        Only when the request itself asks for it, and before any search. If the summary already exists, it
        is shown. If the request also asks for something else, put that in left_over."""
        self._refuse_after_reading()
        address = addresses.parse(video)
        if address is None and not self._videos:
            return self._not_available(
                LimitTopic.NEEDS_VIDEO_LINK if self._can_propose else why_no_changes(self._info)
            )
        if address is None or address.canonical not in self._videos:
            raise ToolException("Only a video link that the person wrote in the request. Copy it exactly.")
        if existing := self._existing_summary(address.canonical):
            self._ending.give(SummaryView(summary=existing), self._rest(left_over))
            return SHOWN, StepNote(line=flatten(existing.video.title))
        if not self._can_propose:
            return self._not_available(why_no_changes(self._info))
        proposal = Proposal(run_id=self._run_id, action=ActionKind.SUMMARIZE, targets=(address.canonical,))
        self._ending.give(proposal, self._rest(left_over))
        return PROPOSED, StepNote(line="1 video to confirm")

    def _refuse_after_reading(self) -> None:
        """A sentence planted in a summary must not even cause a question to the person."""
        if self._ending.library_was_read:
            raise ToolException("Too late: library text was already read. Continue without a change.")

    def _sort_channels(self, channels: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Addresses the person wrote, and what they named without one."""
        targets: dict[str, None] = {}
        without_address: dict[str, None] = {}
        for channel in channels:
            address = addresses.parse(channel)
            if address and address.canonical in self._channels:
                targets[address.canonical] = None
            elif address and address.canonical not in self._videos:
                raise ToolException("Only channels that the person wrote in the request. Copy them exactly.")
            elif said := in_their_words(channel, self._request):
                without_address[said] = None
        return tuple(targets), tuple(without_address)

    def _existing_summary(self, link: str) -> VideoSummary | None:
        with library_errors(self._info):
            try:
                return self._library.get_summary(link)
            except LibraryError as error:
                if error.code in _NO_SUMMARY_YET:
                    return None
                raise

    def _rest(self, left_over: str) -> str:
        """In the person's words. When the model used its own, the whole request."""
        if not left_over.strip():
            return ""
        return in_their_words(left_over, self._request) or self._request

    def _not_available(self, topic: LimitTopic, names: tuple[str, ...] = ()) -> ToolResult:
        self._ending.give(NotAvailable(topic=topic, names=names))
        return EXPLAINED, StepNote(line="Not possible here")
