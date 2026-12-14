"""The command line: ask the agent, review a brief, rebuild the snapshot."""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from tuberia_agent.config import Settings
from tuberia_agent.domain.action import Proposal
from tuberia_agent.domain.answer import Answer, AnswerPart, MomentList, QuickAnswer, SummaryView
from tuberia_agent.domain.evidence import Passage, SearchHit
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import RunResult, StepFinished, StepStarted
from tuberia_agent.observability.run_report import one_line, readable_output
from tuberia_agent.ports import LibraryError, Researcher
from tuberia_agent.ui.export import to_markdown
from tuberia_agent.ui.labels import passage_text

app = typer.Typer(no_args_is_help=True, add_completion=False, help="TuberIA Research on the command line.")


@app.command()
def ask(
    question: str,
    language: Annotated[
        Language | None, typer.Option(help="Write the brief in this language. Default: the question's.")
    ] = None,
    share: Annotated[bool, typer.Option(help="Give the trace a public link. Snapshot only.")] = False,
) -> None:
    """Ask the agent and print the brief, list or summary it gives. Calls paid models, changes no account."""
    settings = Settings().model_copy(update={"share_traces": share})
    for event in _researcher(settings).run(question, session_id="cli", language=language):
        match event:
            case StepStarted():
                typer.echo(f"  {event.tool}: {event.detail}", err=True)
            case StepFinished():
                typer.echo(f"    {'ok' if event.ok else 'failed'}: {event.detail}", err=True)
            case RunResult():
                _print_result(event, settings.agent_model)
                if event.brief is None and event.answer is None:
                    raise typer.Exit(1)


@app.command()
def review(
    brief_id: str,
    approve: Annotated[bool, typer.Option("--approve/--reject", help="Your decision. It is final.")],
    note: str = "",
) -> None:
    """Record your decision on a saved brief. A rejection needs a reason in --note."""
    if not approve and not note.strip():
        typer.echo("Say why you reject it, with --note.", err=True)
        raise typer.Exit(2)
    researcher = _researcher(Settings())
    try:
        brief = researcher.review(brief_id, approved=approve, note=note)
    except (LookupError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    typer.echo(f"{brief.brief_id}: {brief.status.value}")


@app.command()
def library(
    search: Annotated[str, typer.Option(help="Also search for this, by meaning and by words.")] = "",
) -> None:
    """Show which library the agent reads, and test the connection. Calls no model."""
    from tuberia_agent.bootstrap import build_library

    try:
        with build_library(Settings()) as source:
            info = source.info()
            typer.echo(f"{info.mode} library, as of {info.as_of}: {len(info.channels)} channels")
            for channel in info.channels:
                typer.echo(f"- {channel.title}")
            for name, find in (("meaning", source.search_moments), ("words", source.search_summaries)):
                if search:
                    typer.echo(f"By {name}: " + _found(find, search))
    except LibraryError as error:
        typer.echo(f"The library did not answer. {error}", err=True)
        raise typer.Exit(1) from None


def _found(find: Callable[[str], list[SearchHit]], query: str) -> str:
    try:
        return "; ".join(hit.video.title for hit in find(query)) or "nothing"
    except LibraryError as error:
        return str(error)


@app.command()
def rebuild(data_dir: Path = Path("data")) -> None:
    """Rebuild silver, gold and the manifest from the bronze files. Needs no key."""
    from tuberia_agent.data.embedding import FastEmbedEmbedder
    from tuberia_agent.data.pipeline import build_library

    manifest = build_library(data_dir, FastEmbedEmbedder())
    typer.echo(", ".join(f"{count} {name}" for name, count in manifest.counts.items()))


def _researcher(settings: Settings) -> Researcher:
    from tuberia_agent.bootstrap import MissingKey, build_researcher  # loads the agent, so only when asked

    try:
        return build_researcher(settings)
    except MissingKey as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from None


def _print_result(result: RunResult, model: str) -> None:
    if result.brief:
        typer.echo(to_markdown(result.brief, trace_url=result.trace_url, model=model))
    elif result.answer:
        typer.echo("\n".join([readable_output(result), *_texts(result.answer)]))
    elif result.report:
        for problem in result.report.problems:
            typer.echo(f"- {problem.claim}\n  {problem.reason.replace('\n', '\n  ')}")
    usage = result.usage
    cost = "unknown" if usage.cost_usd is None else f"${usage.cost_usd:.4f}"
    typer.echo(
        f"\n{result.outcome.value}: {result.message}\n"
        f"{usage.model_calls} model calls, {usage.tool_calls} tool calls, {usage.seconds:.0f} s, "
        f"agent model cost {cost}",
        err=True,
    )
    if isinstance(result.answer, Proposal):
        typer.echo("The command line can not confirm a change. Nothing was changed.", err=True)
    if result.brief:
        typer.echo(f"Brief id: {result.brief.brief_id}", err=True)
    if result.trace_url:
        typer.echo(f"Trace: {result.trace_url}", err=True)


def _texts(answer: Answer) -> list[str]:
    """What there is to read in an answer, one line for each piece."""
    match answer:
        case SummaryView():
            return [_passage(one) for one in answer.summary.passages]
        case MomentList():
            return [_passage(one) for hit in answer.hits for one in hit.passages]
        case QuickAnswer():
            return [_sentence(part) for part in answer.parts]
    return []


def _passage(passage: Passage) -> str:
    return one_line(f"- {passage_text(passage)} ({passage.link})")


def _sentence(part: AnswerPart) -> str:
    cites = "".join(f" [{number}]" for number in part.cites)
    return one_line(f"{'- ' if part.bullet else ''}{part.text}{cites}")
