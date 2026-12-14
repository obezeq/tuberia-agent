"""The commands end to end, with a fake agent and judge. Nothing here reads .env or the network."""

import hashlib
import json
from pathlib import Path

import pytest
from eval_fakes import FakeResearcher, answered, brief, run
from typer.testing import CliRunner

from tuberia_agent.domain.answer import LatestList
from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.evals import __main__ as command_line
from tuberia_agent.evals import routing
from tuberia_agent.evals.retrieval import Row, load_questions, render
from tuberia_agent.evals.runner import load_run
from tuberia_agent.evals.tasks import load_cases

ROOT = Path(__file__).parents[2]
DATA = ROOT / "data"


class YesJudge:
    name = "yes"

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        return Verdict(support=Support.SUPPORTED, confidence=0.9, judge=self.name)


@pytest.fixture
def call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.chdir(tmp_path)
    request = load_cases(DATA / "evals/tasks.json")[0].request
    latest = next(c for c in routing.load_cases(DATA / "evals/routing.json") if c.id == "new-this-week-es")
    week = LatestList(as_of="2026-12-12", days=7, channel=None, items=())
    made = {
        "agent": FakeResearcher({request: run(brief(("The person is in control.", "LCEmiRjPEtQ")))}),
        "judge": YesJudge(),
        "router": FakeResearcher({latest.request: [answered(week)]}),
    }
    monkeypatch.setattr(command_line, "build", made.__getitem__)

    def invoke(*args: str, ok: bool = True) -> str:
        result = CliRunner().invoke(command_line.app, args)
        assert (result.exit_code == 0) is ok, result.output
        return result.output

    return invoke


def test_agent_and_compare(call, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    common = ("agent", "--data-dir", str(DATA), "--researcher", "agent", "--case", "human-control")
    assert "human-control #1: ok" in call(*common, "--label", "before")
    call(*common, "--label", "after")

    saved = load_run(tmp_path / "var/evals/before.json")
    assert saved.setup["judge threshold"] == "0.8"
    assert "No case changed" in call("compare", "var/evals/before.json", "var/evals/after.json")


def test_an_unknown_case_stops_before_anything_is_paid(call) -> None:  # type: ignore[no-untyped-def]
    call(
        "agent", "--data-dir", str(DATA), "--researcher", "agent", "--label", "x", "--case", "nope", ok=False
    )


def test_routing_runs_the_cases_of_one_mode_in_their_language(call, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    common = ("routing", "--data-dir", str(DATA), "--researcher", "router", "--mode", "demo")

    shown = call(*common, "--case", "new-this-week-es", "--label", "routes")

    assert "new-this-week-es #1: ok" in shown
    assert load_run(tmp_path / "var/evals/routes.json").setup["mode"] == "demo"
    call(*common, "--case", "channels-now", "--label", "other", ok=False)


def test_connected_routing_needs_an_agent_with_a_fake_account(call) -> None:  # type: ignore[no-untyped-def]
    assert "has no account" in call("routing", "--mode", "connected", "--label", "x", ok=False)


def test_kept_verdicts_give_the_same_threshold_report(call) -> None:  # type: ignore[no-untyped-def]
    report = call("judge", "--data-dir", str(DATA), "--judge", "judge")

    assert "no threshold reaches it" in report
    assert call("threshold", "var/evals/judge.json") == report


@pytest.mark.parametrize("split", ["held_out", "tuning"])
def test_the_published_search_results_belong_to_the_committed_files(split: str) -> None:
    """When this fails, run the retrieval command again and update docs/evaluation.md."""
    results = json.loads((DATA / f"evals/results/retrieval-{split}.json").read_text())
    rows = [Row.model_validate(row) for row in results["rows"]]
    questions = [q for q in load_questions(DATA / "evals/retrieval.json") if q.split == split]
    chunks = (DATA / "gold/chunks.parquet").read_bytes()

    assert results["chunks_sha256"] == hashlib.sha256(chunks).hexdigest()
    assert rows[0].questions == len(questions)
    if split == "held_out":
        published = [row for row in rows if row.group in ("all", "en", "es")]
        assert render(published) in (ROOT / "docs/evaluation.md").read_text()
