from collections import Counter
from pathlib import Path

import polars as pl
import pytest
from eval_fakes import brief

from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.evals.judging import JudgedPair, ask_judge, choose, load_pairs, render_judging, sweep
from tuberia_agent.research.checking import BriefChecker

DATA = Path(__file__).parents[2] / "data"


def judged(label: str, support: str, confidence: float | None) -> JudgedPair:
    verdict = Verdict(support=Support(support), confidence=confidence, judge="fake")
    return JudgedPair(id="c", label=Support(label), verdict=verdict)


SAMPLE = [
    judged("supported", "supported", 0.95),
    judged("supported", "supported", 0.75),
    judged("supported", "partial", 0.9),
    judged("partial", "supported", 0.7),
    judged("unsupported", "unsupported", 0.99),
]


def test_precision_and_recall_at_each_threshold() -> None:
    low, high = sweep(SAMPLE, thresholds=(0.5, 0.75))

    assert (low.accepted, low.wrongly_accepted, low.precision, low.recall) == (3, 1, 2 / 3, 2 / 3)
    assert (high.accepted, high.wrongly_accepted, high.precision, high.recall) == (2, 0, 1.0, 2 / 3)


def test_the_choice_has_the_best_recall_at_the_target_and_prefers_the_stricter_on_a_tie() -> None:
    chosen = choose(sweep(SAMPLE, thresholds=(0.5, 0.71, 0.75, 0.9)))

    assert chosen is not None
    assert chosen.threshold == 0.75


def test_no_threshold_is_invented_for_a_judge_that_never_reaches_the_target() -> None:
    bad = [judged("unsupported", "supported", 1.0), judged("supported", "unsupported", 1.0)]

    assert choose(sweep(bad)) is None
    assert "no threshold reaches it" in render_judging(bad)


@pytest.mark.parametrize("verdict", [("unanswered", None), ("supported", None)])
def test_an_unclear_verdict_is_never_accepted(verdict: tuple[str, float | None]) -> None:
    point = sweep([judged("supported", *verdict)], thresholds=(0.5,))[0]

    assert (point.accepted, point.precision, point.recall) == (0, None, 0.0)


@pytest.mark.parametrize("threshold", [0.5, 0.75, 0.95])
@pytest.mark.parametrize("pair", SAMPLE)
def test_a_claim_is_accepted_exactly_when_the_real_check_passes_it(
    pair: JudgedPair, threshold: float
) -> None:
    draft = brief(("A claim.", "a")).draft
    evidence = brief(("A claim.", "a")).evidence[0]

    class Judge:
        name = "fake"

        def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
            return pair.verdict

    report = BriefChecker(Judge(), threshold).check(draft, {"E1": evidence})
    supported = pair.model_copy(update={"label": Support.SUPPORTED})

    assert sweep([supported], thresholds=(threshold,))[0].accepted == int(report.passed)


def test_the_judge_gets_the_claim_with_all_its_evidence() -> None:
    pairs = [pair for pair in load_pairs(DATA / "evals/claims.json") if len(pair.evidence) == 2]
    seen: list[tuple[Claim, tuple[Evidence, ...]]] = []

    class Recorder:
        name = "fake"

        def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
            seen.append((claim, evidence))
            return Verdict(support=Support.SUPPORTED, confidence=1, judge=self.name)

    ask_judge(Recorder(), pairs)

    claim, evidence = seen[0]
    assert claim.evidence_ids == ("E1", "E2") == tuple(e.evidence_id for e in evidence)
    assert [e.passage.text for e in evidence] == [e.text for e in pairs[0].evidence]


def test_the_committed_pairs_are_balanced_and_quote_the_library() -> None:
    pairs = load_pairs(DATA / "evals/claims.json")
    library = {(c["video_id"], c["text"]) for c in pl.read_parquet(DATA / "gold/chunks.parquet").to_dicts()}

    assert len({pair.id for pair in pairs}) == len(pairs) >= 30
    assert min(Counter(pair.label for pair in pairs).values()) >= 9
    assert {(e.youtube_id, e.text) for pair in pairs for e in pair.evidence} <= library
