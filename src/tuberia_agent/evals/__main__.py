"""`python -m tuberia_agent.evals`: one command each. Only `agent`, `routing` and `judge` cost money."""

import json
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
from pydantic import TypeAdapter

from tuberia_agent.evals import comparison, judging, retrieval, routing, runner, searches, tasks

app = typer.Typer(no_args_is_help=True, pretty_exceptions_show_locals=False, help=__doc__)

DataDir = Annotated[Path, typer.Option(help="The folder of the bundled library.")]
Factory = Annotated[str, typer.Option(help="`module:function` that builds it without arguments.")]
OUTPUT = Path("var/evals")
BUNDLED = "tuberia_agent.bootstrap:build_researcher"


@app.command("retrieval")
def run_retrieval(
    split: Annotated[Literal["held_out", "tuning"], typer.Option()] = "held_out",
    tolerance: Annotated[int, typer.Option(min=0, help="Seconds.")] = retrieval.TOLERANCE_SEC,
    data_dir: DataDir = Path("data"),
    out: Annotated[Path | None, typer.Option(help="Also write the numbers as JSON.")] = None,
) -> None:
    """Score search by words, by meaning and merged. Needs no key."""
    from tuberia_agent.data.manifest import load_manifest
    from tuberia_agent.library.client import McpLibrary
    from tuberia_agent.library.meaning import LocalQueryEmbedder
    from tuberia_agent.library.server import build_snapshot_server

    questions = retrieval.load_questions(data_dir / "evals/retrieval.json")
    questions = tuple(q for q in questions if q.split == split)
    server = build_snapshot_server(data_dir, LocalQueryEmbedder())
    manifest = load_manifest(data_dir)
    with McpLibrary(server, mode="snapshot", as_of=manifest.snapshot_date) as library:
        rows = retrieval.evaluate(questions, searches.searches(library), tolerance)
        reachable = searches.reachable(library, questions, tolerance)
    typer.echo(retrieval.render(rows))
    typer.echo(f"\n{reachable} of {len(questions)} questions have a passage within {tolerance} seconds.")
    if out:
        content = {
            "split": split,
            "tolerance_sec": tolerance,
            "reachable": reachable,
            "chunks_sha256": manifest.files["gold/chunks.parquet"],
            "rows": [row.model_dump() for row in rows],
        }
        out.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")


@app.command("agent")
def run_agent(
    label: Annotated[str, typer.Option(help="Names the run and its file, such as `baseline`.")],
    repeat: Annotated[int, typer.Option(min=1, help="Attempts per case.")] = 1,
    case: Annotated[list[str] | None, typer.Option(help="Only this case. Can be given again.")] = None,
    data_dir: DataDir = Path("data"),
    held_out: Annotated[
        bool, typer.Option("--held-out", help="The tasks that were never used to improve the agent.")
    ] = False,
    researcher: Factory = BUNDLED,
) -> None:
    """Run the agent on the task suite and grade it with code. Calls paid models."""
    cases = tasks.load_cases(data_dir / "evals" / ("tasks-held_out.json" if held_out else "tasks.json"))
    out = OUTPUT / f"{label}.json"
    done = runner.run_suite(
        build(researcher),
        _chosen(cases, case),
        out,
        grade=tasks.grade,
        label=label,
        repeat=repeat,
        setup=_setup(),
        on_attempt=_show,
    )
    typer.echo(f"\n{comparison.summarise(done)}\n\nWritten to {out}")


@app.command("routing")
def run_routing(
    mode: Annotated[
        Literal["demo", "connected"], typer.Option(help="With or without an account behind the agent.")
    ],
    label: Annotated[str, typer.Option(help="Names the run and its file.")],
    repeat: Annotated[int, typer.Option(min=1, help="Attempts per case.")] = 1,
    case: Annotated[list[str] | None, typer.Option(help="Only this case. Can be given again.")] = None,
    data_dir: DataDir = Path("data"),
    held_out: Annotated[
        bool, typer.Option("--held-out", help="The cases that were never used to improve the agent.")
    ] = False,
    researcher: Factory = BUNDLED,
) -> None:
    """Grade whether each request gets the right kind of answer. Calls paid models, changes no account."""
    if mode == "connected" and researcher == BUNDLED:
        raise typer.BadParameter("The bundled agent has no account. Give a --researcher that has a fake one.")
    file = "routing-held_out.json" if held_out else "routing.json"
    cases = tuple(c for c in routing.load_cases(data_dir / "evals" / file) if c.mode == mode)
    out = OUTPUT / f"{label}.json"
    done = runner.run_suite(
        build(researcher),
        _chosen(cases, case),
        out,
        grade=routing.grade,
        language=lambda one: one.lang,  # the page always sends one
        label=label,
        repeat=repeat,
        setup=_setup() | {"mode": mode},
        on_attempt=_show,
    )
    typer.echo(f"\n{comparison.summarise(done)}\n\nWritten to {out}")


@app.command("compare")
def compare_runs(before: Path, after: Path) -> None:
    """Compare two result files of `agent`."""
    typer.echo(comparison.compare(runner.load_run(before), runner.load_run(after)))


@app.command("judge")
def run_judge(
    out: Annotated[Path, typer.Option(help="Where the verdicts are kept.")] = OUTPUT / "judge.json",
    data_dir: DataDir = Path("data"),
    judge: Factory = "tuberia_agent.bootstrap:build_judge",
) -> None:
    """Ask the judge about every labelled pair, keep the verdicts and choose a threshold. Paid."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.touch(exist_ok=False)
    judged = judging.ask_judge(build(judge), judging.load_pairs(data_dir / "evals/claims.json"))
    out.write_bytes(_JUDGED.dump_json(judged, indent=2) + b"\n")
    typer.echo(judging.render_judging(judged))


@app.command("threshold")
def show_threshold(
    verdicts: Path, target: Annotated[float, typer.Option(min=0, max=1)] = judging.TARGET_PRECISION
) -> None:
    """Choose the threshold again from kept verdicts. Costs nothing."""
    typer.echo(judging.render_judging(_JUDGED.validate_json(verdicts.read_bytes()), target))


def build(factory: str) -> Any:
    """Call `module:function`. It keeps this package free of concrete agents and judges."""
    module, _, name = factory.partition(":")
    make: Callable[[], Any] = getattr(import_module(module), name)
    return make()


def _chosen[C: runner.Case](cases: tuple[C, ...], ids: list[str] | None) -> tuple[C, ...]:
    if unknown := set(ids or ()) - {c.id for c in cases}:
        raise typer.BadParameter(f"No such case: {', '.join(sorted(unknown))}")
    return tuple(c for c in cases if c.id in ids) if ids else cases


def _setup() -> dict[str, str]:
    """What is being measured, kept with the results."""
    from tuberia_agent.agent.prompt import PROMPT_VERSION
    from tuberia_agent.config import Settings

    settings = Settings()
    return {
        "agent model": settings.agent_model,
        "agent effort": settings.agent_effort,
        "judge model": settings.judge_model,
        "judge threshold": str(settings.judge_threshold),
        "prompt version": PROMPT_VERSION,
    }


def _show(attempt: runner.Attempt) -> None:
    failed = [name for name, ok in attempt.checks.items() if not ok]
    if attempt.error:
        failed.append("broke")
    typer.echo(f"{attempt.case_id} #{attempt.number}: {'failed ' + ', '.join(failed) if failed else 'ok'}")


_JUDGED = TypeAdapter(list[judging.JudgedPair])

if __name__ == "__main__":
    app()
