"""The spans of a real LangChain agent loop, with a scripted model and no network."""

import json
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import ToolException, tool
from opentelemetry.trace import SpanKind, Status, StatusCode

from tuberia_agent.observability.judge import TracedJudge
from tuberia_agent.observability.tracer import LangfuseTracer

from .builders import evidence, saved
from .conftest import Recorder
from .test_tracer import CLAIM, FakeJudge

KEY = "sk-or-v1-0123456789abcdef0123456789abcdef"


class ScriptedModel(BaseChatModel):
    script: list[Any]

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **_: Any) -> Any:
        return self

    def _generate(self, messages: list[BaseMessage], *_: Any, **__: Any) -> ChatResult:
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return ChatResult(generations=[ChatGeneration(message=step)])


def calls(name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": "1"}],
        usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
        response_metadata={"cost": 0.00123, "model_name": "test/model-1"},
    )


def run_agent(tracer: LangfuseTracer, script: list[Any]) -> None:
    judge = TracedJudge(FakeJudge(), tracer)

    @tool
    def check_brief(text: str) -> str:
        """Check a draft."""
        if text == "fail":
            raise ToolException(f"refused {KEY}")
        return judge.judge(CLAIM, (evidence(1),)).support.value

    check_brief.handle_tool_error = True
    agent = create_agent(
        ScriptedModel(script=script),
        [check_brief],
        middleware=[ModelCallLimitMiddleware(run_limit=5), ToolCallLimitMiddleware(run_limit=5)],
    )
    with tracer.start_run("r", "q", "s", "snapshot") as trace:
        config = {"callbacks": list(trace.callbacks)}
        for _ in agent.stream({"messages": [("user", "Go")]}, config, stream_mode="updates"):  # type: ignore[call-overload]
            pass
        trace.finish(saved())


def test_only_model_tool_and_judge_spans_under_one_root(tracer: LangfuseTracer, recorder: Recorder) -> None:
    run_agent(tracer, [calls("check_brief", {"text": "ok"}), AIMessage("Done.")])
    recorder.flush()
    spans = recorder.exporter.get_finished_spans()
    assert sorted(span.name for span in spans) == [
        "ScriptedModel",
        "ScriptedModel",
        "check_brief",
        "judge-claim",
        "judge-model",
        "research-question",
    ]
    names = {span.context.span_id: span.name for span in spans if span.context}
    parents = {
        span.name: names[span.parent.span_id]
        for span in spans
        if span.parent and span.parent.span_id in names
    }
    assert parents == {
        "ScriptedModel": "research-question",
        "check_brief": "research-question",
        "judge-claim": "check_brief",
        "judge-model": "judge-claim",
    }
    assert all((span.attributes or {})["session.id"] == "s" for span in spans)


def test_model_calls_carry_tokens_and_the_exact_cost(tracer: LangfuseTracer, recorder: Recorder) -> None:
    run_agent(tracer, [calls("check_brief", {"text": "ok"}), AIMessage("Done.")])
    recorder.flush()
    spans = [dict(span.attributes or {}) for span in recorder.exporter.get_finished_spans()]
    (priced,) = [span for span in spans if "langfuse.observation.cost_details" in span]
    assert json.loads(str(priced["langfuse.observation.cost_details"])) == {"total": 0.00123}
    usage = json.loads(str(priced["langfuse.observation.usage_details"]))
    assert (usage["input"], usage["output"]) == (100, 20)


def test_checks_used_counts_the_tool_calls_that_ran(tracer: LangfuseTracer, recorder: Recorder) -> None:
    run_agent(
        tracer,
        [calls("check_brief", {"text": "ok"}), calls("check_brief", {"text": "ok"}), AIMessage("Done.")],
    )
    assert {score["name"]: score["value"] for score in recorder.scores}["checks_used"] == 2


def test_a_key_in_a_tool_error_is_not_sent(tracer: LangfuseTracer, recorder: Recorder) -> None:
    run_agent(tracer, [calls("check_brief", {"text": "fail"}), AIMessage("Done.")])
    assert KEY not in recorder.everything


def test_a_key_in_a_model_error_is_not_sent(tracer: LangfuseTracer, recorder: Recorder) -> None:
    with pytest.raises(RuntimeError):
        run_agent(tracer, [RuntimeError(f"401 for {KEY}")])
    assert KEY not in recorder.everything


def test_library_calls_show_once(tracer: LangfuseTracer, recorder: Recorder) -> None:
    """FastMCP describes every call twice, as client and as server, plus its own housekeeping."""
    mcp = recorder.provider.get_tracer("fastmcp")
    named = {"gen_ai.tool.name": "search_moments"}
    with tracer.start_run("r", "q", "s", "snapshot"):
        mcp.start_span("tools/call search_moments", kind=SpanKind.CLIENT, attributes=named).end()
        mcp.start_span("server side", kind=SpanKind.SERVER, attributes=named).end()
        mcp.start_span("tools/list", kind=SpanKind.CLIENT).end()
        failing = mcp.start_span("failing", kind=SpanKind.CLIENT, attributes=named)
        failing.record_exception(RuntimeError(KEY))
        failing.set_status(Status(StatusCode.ERROR, KEY))
        failing.end()
    assert set(recorder.spans) == {"tools/call search_moments", "research-question"}
    assert KEY not in recorder.everything
