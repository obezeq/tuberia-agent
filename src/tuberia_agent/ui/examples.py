"""What the page offers to ask. Together the examples show the range of what the agent can do."""

from dataclasses import dataclass

from tuberia_agent.domain.language import Language
from tuberia_agent.ui.state import Space


@dataclass(frozen=True)
class Example:
    text: str
    shows: str
    language: Language | None = None
    """None keeps the language that is chosen."""
    fills: str | None = None
    """What goes in the field when it is not the text itself: a start that the person has to finish."""


EXAMPLES = (
    Example(
        "Compare what Karpathy and Kurzgesagt say about letting AI work without supervision.",
        "Writes a brief that compares two videos",
        Language.ENGLISH,
    ),
    Example(
        "Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos.",
        "Writes a brief on one video, in Spanish",
        Language.SPANISH,
    ),
    Example("Where do the videos talk about dark energy?", "Finds the minutes and links to them"),
    Example("Which channels are in this library?", "Shows a list, without a brief"),
    Example(
        "What do the videos recommend eating to control type 2 diabetes?",
        "Shows what happens when the agent finds no answer",
        Language.ENGLISH,
    ),
)

# Fixed texts on purpose. A title from the library would reach the agent as the words of the person.
ACCOUNT_EXAMPLES = (
    Example("What is new this week?", "Lists the newest summaries"),
    Example("On what do the channels I follow disagree?", "Writes a brief that compares several channels"),
    Example("Which channels do I follow?", "Shows your list"),
)

ACTION_EXAMPLES = (
    Example("Follow a channel", "Add its @handle or link. You confirm before it happens", fills="Follow @"),
    Example(
        "Summarize a YouTube video",
        "Add its link. You see the cost and confirm first",
        fills="Summarize this video: ",
    ),
)


def examples_for(space: Space) -> tuple[Example, ...]:
    shown = ACCOUNT_EXAMPLES if space.connection else EXAMPLES
    return shown + ACTION_EXAMPLES if space.desk else shown
