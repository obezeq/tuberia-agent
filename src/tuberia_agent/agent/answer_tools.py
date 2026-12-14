"""Tools that answer a request directly. The person sees library data, never text from the model."""

from typing import Annotated, Literal

from langchain_core.tools import BaseTool, ToolException
from pydantic import Field

from tuberia_agent.agent.ending import Ending
from tuberia_agent.agent.proposal_tools import why_no_changes
from tuberia_agent.agent.steps import StepNote
from tuberia_agent.agent.toolkit import (
    ChannelTitle,
    ToolResult,
    as_tools,
    count,
    in_their_words,
    library_errors,
)
from tuberia_agent.domain.answer import (
    ChannelList,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    SummaryView,
)
from tuberia_agent.domain.evidence import LibraryInfo
from tuberia_agent.domain.language import Language
from tuberia_agent.ports import Library, LibraryError, QuickAnswers
from tuberia_agent.research.ledger import flatten
from tuberia_agent.research.retrieval import search_library

SHOWN = "Shown to the person. The request is finished."
LONGEST_QUICK_QUESTION = 500


class AnswerTools:
    """The answers of one run. Each tool gives its answer to the `Ending` and tells the model one line."""

    def __init__(
        self,
        library: Library,
        info: LibraryInfo,
        request: str,
        language: Language,
        ending: Ending,
        *,
        quick: QuickAnswers | None,
        has_account: bool,
    ) -> None:
        self._library = library
        self._info = info
        self._request = request
        self._language = language
        self._ending = ending
        self._quick = quick
        self._has_account = has_account

    def as_list(self) -> list[BaseTool]:
        return as_tools(
            [
                self.show_channels,
                self.show_latest,
                self.show_summary,
                self.show_moments,
                self.ask_tuberia,
                self.explain_limit,
            ]
        )

    def show_channels(self) -> ToolResult:
        """Show the person the channels of the library, which are the ones they follow. Ends the run."""
        channels = self._info.channels
        self._ending.give(ChannelList(as_of=self._info.as_of, channels=channels))
        return SHOWN, StepNote(line=count(len(channels), "channel"))

    def show_latest(
        self,
        days: Annotated[int, Field(ge=1, le=90, description="How many days to look back. A week is 7.")],
        channel: ChannelTitle = None,
    ) -> ToolResult:
        """Show the person the newest summaries. For "what is new". Ends the run.

        To look at new videos yourself while you research a brief, use list_recent."""
        with library_errors(self._info):
            items = self._library.latest_summaries(days=days, channel=channel)
        self._ending.give(
            LatestList(
                as_of=self._info.as_of, days=days, channel=self._listed_title(channel), items=tuple(items)
            )
        )
        return SHOWN, StepNote(line=count(len(items), "video"))

    def show_summary(
        self,
        video: Annotated[
            str,
            Field(description="An id from search_library or list_recent, or the link in the request."),
        ],
    ) -> ToolResult:
        """Show the person the summary of one video that is already in the library. Ends the run.

        When the request names a video without a link, find its id with search_library first.
        To read a summary yourself, use get_summary. To summarize a new link, use propose_summary."""
        with library_errors(self._info):
            summary = self._library.get_summary(video)
        self._ending.give(SummaryView(summary=summary))
        return SHOWN, StepNote(line=flatten(summary.video.title))

    def show_moments(
        self,
        query: Annotated[
            str,
            Field(
                min_length=2,
                max_length=200,
                description="What is talked about, as a sentence, in the language of the summaries.",
            ),
        ],
        keywords: Annotated[
            list[Annotated[str, Field(max_length=60)]],
            Field(max_length=3, description="Names, numbers or exact terms. Any of them may match."),
        ] = [],  # noqa: B006 - never changed, and the model sees a plain empty list as the default
        channel: ChannelTitle = None,
    ) -> ToolResult:
        """Show the person where something is said: videos and minutes, without an explanation. Ends the run.

        Only when the request asks for the place. A question about what is said gets a brief."""
        with library_errors(self._info):
            result = search_library(self._library, query, keywords, channel)
        self._ending.give(MomentList(query=query, hits=result.hits, warning=result.warning))
        return SHOWN, StepNote(line=count(len(result.hits), "video"))

    def ask_tuberia(self) -> ToolResult:
        """Send the request to TuberIA's own quick answers and show the result. Ends the run.

        Only when the request asks for a quick, short or one-line answer. The answer is not checked and
        uses the person's daily allowance. Every other question gets a brief."""
        if self._quick is None:
            raise ToolException("Quick answers need a connected account. Write a brief instead.")
        if self._ending.library_was_read:
            # A sentence planted in a summary must not spend a question of the person.
            raise ToolException("Too late: library text was already read. Write a brief instead.")
        if len(self._request) > LONGEST_QUICK_QUESTION:
            raise ToolException("The request is too long for a quick answer. Write a brief instead.")
        try:
            answer = self._quick.ask(self._request, language=self._language)
        except LibraryError as error:
            # Asking again could use a second question of the day.
            raise ToolException(f"{error.code}: no quick answer. Write a brief instead.") from error
        self._ending.give(answer)
        return SHOWN, StepNote(line="Answered by TuberIA")

    def explain_limit(
        self,
        topic: Annotated[
            Literal["change_in_tuberia", "needs_channel_address", "needs_video_link"],
            Field(
                description="change_in_tuberia: unfollow, mute, delete, settings, plan or payment. "
                "needs_channel_address: asks to follow a channel without its @handle or link. "
                "needs_video_link: asks to summarize a new video without its link."
            ),
        ],
        names: Annotated[
            list[str],
            Field(max_length=10, description="What the request names, copied word for word."),
        ] = [],  # noqa: B006 - never changed
    ) -> ToolResult:
        """Tell the person that no tool here can do what they ask, and why. Ends the run.

        Not for a question the library may not answer: that gets a brief that says so."""
        reason = LimitTopic(topic)
        if reason is not LimitTopic.CHANGE_IN_TUBERIA and not self._has_account:
            reason = why_no_changes(self._info)  # an address alone would not help them here
        said = [found for name in names if (found := in_their_words(name, self._request))]
        self._ending.give(NotAvailable(topic=reason, names=tuple(dict.fromkeys(said))))
        return SHOWN, StepNote(line="Not possible here")

    def _listed_title(self, channel: str | None) -> str | None:
        """The title as the library writes it."""
        if channel is None:
            return None
        titles = (listed.title for listed in self._info.channels)
        return next((title for title in titles if title.casefold() == channel.casefold()), channel)
