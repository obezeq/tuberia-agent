import json
import logging
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import date
from typing import Any

import httpx
import pytest
from fastmcp import FastMCP
from pydantic import SecretStr

from tuberia_agent.config import Settings
from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.judges import JevJudge
from tuberia_agent.library.client import McpLibrary
from tuberia_agent.observability.judge import TracedJudge, report_judge_call
from tuberia_agent.observability.tracer import LangfuseTracer, NullTracer, create_tracer

from .builders import evidence, saved, verdict
from .conftest import Recorder, TracerFactory

PUBLIC = "langfuse.trace.public"
CLAIM = Claim(text="Adults need rest.", evidence_ids=("E1",))


class FakeJudge:
    name = "jev"

    def __init__(self, answer: Verdict | None = None) -> None:
        self.answer = answer or verdict()

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        return self.answer


def complete_run(tracer: LangfuseTracer, mode: str = "snapshot") -> str:
    result = saved("E1", pieces=(evidence(1),), verdicts=(verdict(),))
    with tracer.start_run("run-1", "How much sleep?", "session-1", mode) as trace:
        assert trace.trace_id is not None
        trace.finish(result)
        return trace.trace_id


def test_a_run_is_one_readable_trace(tracer: LangfuseTracer, recorder: Recorder) -> None:
    complete_run(tracer)
    (root,) = recorder.spans.values()
    attributes = dict(root.attributes or {})
    assert attributes["langfuse.trace.name"] == "research-run"
    assert attributes["session.id"] == "session-1"
    assert attributes["langfuse.trace.tags"] == ("snapshot", "test/model-1")
    assert attributes["langfuse.version"] == "prompt-7"
    assert attributes["langfuse.observation.input"] == "How much sleep?"
    assert str(attributes["langfuse.observation.output"]).startswith("# Sleep")


def test_scores_have_stable_ids_on_the_trace(tracer: LangfuseTracer, recorder: Recorder) -> None:
    trace_id = complete_run(tracer)
    sent = {score["name"]: score for score in recorder.scores}
    assert set(sent) == {"outcome", "checks_used", "citations_valid", "claims_supported_ratio"}
    assert all(score["traceId"] == trace_id for score in sent.values())
    assert sent["outcome"]["id"] == f"{trace_id}-outcome"
    assert sent["outcome"]["value"] == "saved"


def test_a_review_lands_on_the_same_trace_and_replaces_itself(
    tracer: LangfuseTracer, recorder: Recorder
) -> None:
    trace_id = complete_run(tracer)
    assert tracer.trace_id_for("run-1") == trace_id
    tracer.score_review(trace_id, approved=False, note="Call me at home")
    tracer.score_review(trace_id, approved=True, note="")
    reviews = [score for score in recorder.scores if score["name"] == "approved_by_person"]
    assert [review["value"] for review in reviews] == [0, 1]
    assert {review["id"] for review in reviews} == {f"{trace_id}-approved_by_person"}
    assert {review["traceId"] for review in reviews} == {trace_id}
    assert "Call me at home" not in recorder.everything


@pytest.mark.parametrize(
    ("share", "mode", "public"),
    [(True, "snapshot", True), (False, "snapshot", False), (True, "live", False), (True, "other", False)],
)
def test_only_a_shared_snapshot_run_is_public(
    make_tracer: TracerFactory, recorder: Recorder, share: bool, mode: str, public: bool
) -> None:
    complete_run(make_tracer(share=share), mode)
    assert (PUBLIC in recorder.everything) is public


def test_the_last_step_says_that_a_trace_is_public(make_tracer: TracerFactory, recorder: Recorder) -> None:
    """Langfuse believes the step that started last. Visitors could not read a trace that said it earlier."""
    complete_run(make_tracer(share=True))

    last = max(recorder.spans.values(), key=lambda span: span.start_time or 0)

    assert last.name == "published"
    assert (last.attributes or {})[PUBLIC] is True


def test_an_unfinished_run_stays_private_and_says_so(make_tracer: TracerFactory, recorder: Recorder) -> None:
    tracer = make_tracer(share=True)
    with pytest.raises(ValueError, match="sk-or"), tracer.start_run("r", "q", "s", "snapshot"):
        raise ValueError("bad key sk-or-v1-0123456789abcdef")
    root = recorder.spans["research-question"]
    assert (root.attributes or {})["langfuse.observation.level"] == "WARNING"
    assert PUBLIC not in recorder.everything
    assert "0123456789abcdef" not in recorder.everything


def test_a_run_abandoned_by_its_reader_is_still_sent(tracer: LangfuseTracer, recorder: Recorder) -> None:
    def steps() -> Iterator[int]:
        with tracer.start_run("r", "q", "s", "snapshot"):
            yield 1
            yield 2

    reader = steps()
    with ThreadPoolExecutor(1) as first, ThreadPoolExecutor(1) as second:
        first.submit(next, reader).result()
        second.submit(reader.close).result()
        assert "research-question" in recorder.spans
        recorder.exporter.clear()
        first.submit(complete_run, tracer, "live").result()
    assert (recorder.spans["research-question"].attributes or {})["langfuse.trace.tags"] == (
        "live",
        "test/model-1",
    )


def test_the_url_points_to_the_trace(tracer: LangfuseTracer) -> None:
    with tracer.start_run("run-1", "q", "s", "snapshot") as trace:
        assert trace.url() == f"https://langfuse.test/project/project-1/traces/{trace.trace_id}"


def test_keys_never_leave_in_questions_or_scores(tracer: LangfuseTracer, recorder: Recorder) -> None:
    keys = [
        "sk-or-v1-0123456789abcdef",
        "pk-lf-0123-4567-89ab",
        "sk-lf-0123-4567-89ab",
        "tbr_live_0123456789abcdef",
    ]
    with tracer.start_run("r", "\n".join(keys), "s", "snapshot") as trace:
        trace.finish(saved("E1").model_copy(update={"message": " ".join(keys)}))
    assert not [key for key in keys if key in recorder.everything]
    assert "[KEY]" in recorder.everything


def test_judge_calls_are_evaluators_inside_the_run(tracer: LangfuseTracer, recorder: Recorder) -> None:
    judge = TracedJudge(FakeJudge(), tracer)
    with tracer.start_run("r", "q", "s", "snapshot") as trace, ThreadPoolExecutor(1) as pool:
        answer = pool.submit(copy_context().run, judge.judge, CLAIM, (evidence(1),)).result()
        trace.finish(saved())
    assert answer == verdict()
    assert judge.name == "jev"
    call, root = recorder.spans["judge-claim"], recorder.spans["research-question"]
    attributes = dict(call.attributes or {})
    assert attributes["langfuse.observation.type"] == "evaluator"
    assert json.loads(str(attributes["langfuse.observation.output"])) == {
        "support": "supported",
        "confidence": 0.9,
    }
    assert "https://www.youtube.com/watch?v=abc&t=60s" in str(attributes["langfuse.observation.input"])
    assert call.parent is not None
    assert root.context is not None
    assert call.parent.span_id == root.context.span_id


def test_each_judge_call_carries_its_own_price(tracer: LangfuseTracer, recorder: Recorder) -> None:
    def price_by_claim(request: httpx.Request) -> httpx.Response:
        tokens = len(json.loads(request.content)["state"]["claim"])
        usage = {"input_tokens": tokens, "output_tokens": 3, "cost": tokens / 1000}
        return httpx.Response(
            200,
            json={
                "answers": {"support": {"type": "choice", "choice": "supported", "confidence": 1}},
                "usage": usage,
            },
        )

    jev = JevJudge(SecretStr("k"), transport=httpx.MockTransport(price_by_claim), observer=report_judge_call)
    judge = TracedJudge(jev, tracer)
    claims = [Claim(text="x" * length, evidence_ids=("E1",)) for length in (5, 7, 11)]
    with tracer.start_run("r", "q", "s", "snapshot"), ThreadPoolExecutor(3) as pool:
        calls = [pool.submit(copy_context().run, judge.judge, one, (evidence(1),)) for one in claims]
        assert all(call.result().support is Support.SUPPORTED for call in calls)

    recorder.flush()
    spans = recorder.exporter.get_finished_spans()
    claim_of = {
        span.context.span_id: json.loads(str((span.attributes or {})["langfuse.observation.input"]))["claim"]
        for span in spans
        if span.name == "judge-claim" and span.context
    }
    priced = {}
    for span in spans:
        if span.name == "judge-model" and span.parent:
            attributes = dict(span.attributes or {})
            assert attributes["langfuse.observation.type"] == "generation"
            assert attributes["langfuse.observation.model.name"] == "typesafe/jev-1.14"
            usage = json.loads(str(attributes["langfuse.observation.usage_details"]))
            cost = json.loads(str(attributes["langfuse.observation.cost_details"]))
            priced[claim_of[span.parent.span_id]] = (usage, cost)
    assert priced == {
        one.text: ({"input": len(one.text), "output": 3}, {"total": len(one.text) / 1000}) for one in claims
    }


def test_a_price_reported_outside_a_run_goes_nowhere(tracer: LangfuseTracer, recorder: Recorder) -> None:
    refuse = httpx.MockTransport(lambda request: httpx.Response(500))
    jev = JevJudge(SecretStr("k"), transport=refuse, observer=report_judge_call)
    assert TracedJudge(jev, tracer).judge(CLAIM, (evidence(1),)).support is Support.UNANSWERED
    with tracer.start_run("r", "q", "s", "snapshot"):
        TracedJudge(jev, tracer).judge(CLAIM, (evidence(1),))
    assert "langfuse.observation.cost_details" not in (recorder.spans["judge-model"].attributes or {})


def test_an_unanswered_judge_call_stands_out(tracer: LangfuseTracer, recorder: Recorder) -> None:
    judge = TracedJudge(FakeJudge(Verdict(support=Support.UNANSWERED, judge="jev")), tracer)
    with tracer.start_run("r", "q", "s", "snapshot"):
        judge.judge(CLAIM, (evidence(1),))
    assert (recorder.spans["judge-claim"].attributes or {})["langfuse.observation.level"] == "WARNING"


def test_a_judge_outside_a_run_leaves_no_stray_trace(tracer: LangfuseTracer, recorder: Recorder) -> None:
    assert TracedJudge(FakeJudge(), tracer).judge(CLAIM, (evidence(1),)) == verdict()
    assert not recorder.spans


def test_without_keys_nothing_happens(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    tracer = create_tracer(Settings(_env_file=None), prompt_version="p")
    assert isinstance(tracer, NullTracer)
    with tracer.start_run("r", "q", "s", "snapshot") as trace:
        assert (list(trace.callbacks), trace.trace_id, trace.url()) == ([], None, None)
        trace.finish(saved())
    tracer.score_review(tracer.trace_id_for("r"), approved=True, note="")
    tracer.close()
    assert TracedJudge(FakeJudge(), tracer).judge(CLAIM, ()) == verdict()
    assert not caplog.records


def test_langfuse_being_down_does_not_reach_the_run(tracer: LangfuseTracer, recorder: Recorder) -> None:
    recorder.down = True
    started = time.monotonic()
    with tracer.start_run("run-1", "q", "s", "snapshot") as trace:
        assert trace.url() is None
        trace.finish(saved("E1"))
    tracer.score_review(trace.trace_id, approved=True, note="")
    assert time.monotonic() - started < 5


def test_a_broken_sdk_does_not_reach_the_run(tracer: LangfuseTracer, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any, **__: Any) -> Any:
        raise RuntimeError("SDK bug")

    for method in ("start_as_current_observation", "start_observation", "create_score", "create_trace_id"):
        monkeypatch.setattr(tracer.client, method, broken)
    with tracer.start_run("r", "q", "s", "snapshot") as trace:
        assert TracedJudge(FakeJudge(), tracer).judge(CLAIM, ()) == verdict()
        trace.finish(saved())
    tracer.score_review("0" * 32, approved=True, note="")
    assert tracer.trace_id_for("r") is None


@pytest.mark.parametrize("private", [False, True])
def test_only_the_library_calls_of_a_traced_run_are_recorded(
    private: bool, tracer: LangfuseTracer, recorder: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FastMCP reports to the tracer of the process, which Langfuse sets, whoever made the call."""
    monkeypatch.setattr("fastmcp.telemetry.otel_get_tracer", recorder.provider.get_tracer)
    server = FastMCP("library")

    @server.tool
    def search_summaries(query: str, limit: int) -> dict[str, Any]:
        return {"items": []}

    with McpLibrary(server, mode="live", as_of=date(2026, 12, 14), private=private) as library:
        library.search_summaries("outside a run")
        assert recorder.spans == {}
        with tracer.start_run("r", "q", "s", "snapshot"):
            library.search_summaries("inside a run")
    calls = set() if private else {"tools/call search_summaries"}
    assert set(recorder.spans) == {"research-question"} | calls
