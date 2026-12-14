"""What all tools of the agent share: how the model sees them, and what it reads when one fails."""

import re
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from inspect import getdoc
from typing import Annotated

from langchain_core.tools import BaseTool, StructuredTool, ToolException
from pydantic import Field, ValidationError

from tuberia_agent.agent.steps import StepNote
from tuberia_agent.domain.evidence import LibraryInfo
from tuberia_agent.ports import LibraryError
from tuberia_agent.research.ledger import flatten

ToolResult = tuple[str, StepNote]
"""Text for the model, and a note for the person watching."""

ChannelTitle = Annotated[
    str | None, Field(description="Only this channel. Its exact title, as listed before the request.")
]


def as_tools(functions: Iterable[Callable[..., ToolResult]]) -> list[BaseTool]:
    """The docstring of each function is what the model reads about it."""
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


@contextmanager
def library_errors(info: LibraryInfo) -> Iterator[None]:
    """Tell the model what went wrong, so it can try something else."""
    try:
        yield
    except LibraryError as error:
        hint = ""
        if error.code == "CHANNEL_NOT_FOUND":
            hint = " Channels: " + "; ".join(flatten(channel.title) for channel in info.channels)
        raise ToolException(f"{error.code}: {flatten(error.detail)}{hint}") from error


def in_their_words(text: str, request: str) -> str | None:
    """`text` as the person wrote it in the request, or None when it is not there.

    Words the model gives back are shown to a person only after this."""
    words = r"\s+".join(map(re.escape, text.split()))
    found = re.search(rf"(?<!\w){words}(?!\w)", request, re.IGNORECASE) if words else None
    return found[0] if found else None


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _explain(error: object) -> str:
    """Name the field and the problem. The default message would repeat the whole draft."""
    if not isinstance(error, ValidationError):
        return "The arguments are not valid."
    problems = [
        f"{'.'.join(map(str, one['loc'])) or 'draft'}: {one['msg']}"
        for one in error.errors(include_input=False, include_url=False)
    ]
    return "The arguments are not valid. " + " | ".join(problems)
