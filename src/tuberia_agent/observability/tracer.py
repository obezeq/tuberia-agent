"""One Langfuse trace per research run. Nothing in here may raise into a run or hold it up for long."""

import logging
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from threading import Thread
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langfuse import Langfuse, propagate_attributes
from opentelemetry import context

from tuberia_agent.config import Settings
from tuberia_agent.domain.run import RunResult
from tuberia_agent.keys import redact
from tuberia_agent.observability.callback import RunCallback
from tuberia_agent.observability.redaction import mask_spans, should_export
from tuberia_agent.observability.run_report import Score, readable_output, run_scores

log = logging.getLogger(__name__)

PUBLIC_MODE = "snapshot"
"""The only library that may be published. A live one is somebody's personal account."""
URL_WAIT_SECONDS = 3.0


@contextmanager
def never_raise(action: str) -> Iterator[None]:
    """Tracing problems are logged by type only, because their text could hold a key."""
    try:
        yield
    except Exception as error:
        log.warning("Tracing: could not %s (%s).", action, type(error).__name__)


class NullTrace:
    callbacks: Sequence[BaseCallbackHandler] = ()
    trace_id: str | None = None

    def finish(self, result: RunResult) -> None:
        pass

    def url(self) -> str | None:
        return None


class NullTracer:
    """Used when there are no Langfuse keys."""

    client: Langfuse | None = None

    @contextmanager
    def start_run(
        self, run_id: str, question: str, session_id: str, mode: str
    ) -> Iterator["LangfuseTrace | NullTrace"]:
        yield NullTrace()

    def score_review(self, trace_id: str | None, approved: bool, note: str) -> None:
        pass

    def trace_id_for(self, run_id: str) -> str | None:
        return None

    def close(self) -> None:
        pass


class LangfuseTrace:
    def __init__(
        self, client: Langfuse, root: Any, trace_id: str, callback: RunCallback, public: bool
    ) -> None:
        self._client = client
        self._root = root
        self._callback = callback
        self._public = public
        self._finished = False
        self._url: str | None = None
        self.trace_id: str | None = trace_id
        self.callbacks: Sequence[BaseCallbackHandler] = (callback,)
        # The address needs the project id, one request the first time. Asked early so nobody waits for it.
        self._lookup = Thread(target=self._find_url, daemon=True)
        self._lookup.start()

    def finish(self, result: RunResult) -> None:
        with never_raise("finish the trace"):
            self._finished = True
            self._root.update(output=readable_output(result))
            for score in run_scores(result, self._callback.tool_calls["check_brief"]):
                send_score(self._client, self.trace_id, score)
            if self._public:
                self._publish()

    def _publish(self) -> None:
        """Say it in a last step of its own, not only on the root.

        Every step repeats the name and tags of the trace, and Langfuse keeps the version of the step that
        started last. Said on the root alone, visitors see the steps but not what is in them.
        """
        with self._client.start_as_current_observation(name="published", as_type="span") as last:
            last.set_trace_as_public()
        self._root.set_trace_as_public()

    def url(self) -> str | None:
        self._lookup.join(URL_WAIT_SECONDS)
        return self._url

    def stopped(self) -> None:
        """The run ended without a result: an error, or the person left."""
        if not self._finished:
            self._root.update(level="WARNING", status_message="The run stopped before it had a result.")

    def _find_url(self) -> None:
        with never_raise("get the trace address"):
            self._url = self._client.get_trace_url(trace_id=self.trace_id)


class LangfuseTracer:
    def __init__(
        self, client: Langfuse, *, public_key: str, model: str, prompt_version: str, share: bool
    ) -> None:
        self.client: Langfuse | None = client
        self._client = client
        self._public_key = public_key
        self._model = model
        self._prompt_version = prompt_version
        self._share = share

    @contextmanager
    def start_run(
        self, run_id: str, question: str, session_id: str, mode: str
    ) -> Iterator["LangfuseTrace | NullTrace"]:
        scope = ExitStack()
        trace: LangfuseTrace | None = None
        with never_raise("start the trace"):
            trace = self._open(scope, run_id, question, session_id, mode)
        try:
            yield trace or NullTrace()
        finally:
            # Closing without the exception keeps its text, which masking can not reach, out of the span.
            with never_raise("close the trace"):
                if trace:
                    trace.stopped()
            with never_raise("close the trace"):
                scope.close()

    def _open(
        self, scope: ExitStack, run_id: str, question: str, session_id: str, mode: str
    ) -> LangfuseTrace:
        trace_id = self._client.create_trace_id(seed=run_id)
        # Start clean: a run abandoned earlier in this thread may have left its tags and session behind.
        scope.callback(context.detach, context.attach(context.Context()))
        scope.enter_context(
            propagate_attributes(
                trace_name="research-run",
                session_id=session_id,
                tags=[mode, self._model],
                version=self._prompt_version,
            )
        )
        root = scope.enter_context(
            self._client.start_as_current_observation(
                trace_context={"trace_id": trace_id},
                name="research-question",
                as_type="agent",
                input=question,
                metadata={"run_id": run_id, "mode": mode, "model": self._model},
            )
        )
        callback = RunCallback(public_key=self._public_key)
        public = self._share and mode == PUBLIC_MODE
        return LangfuseTrace(self._client, root, trace_id, callback, public)

    def score_review(self, trace_id: str | None, approved: bool, note: str) -> None:
        """Record the decision. The note stays in the brief: it is personal, and the trace may be public."""
        with never_raise("record the review"):
            if trace_id:
                send_score(self._client, trace_id, Score("approved_by_person", int(approved), "BOOLEAN"))

    def trace_id_for(self, run_id: str) -> str | None:
        """Always the same for the same run, so a later review finds its trace."""
        with never_raise("derive the trace id"):
            return self._client.create_trace_id(seed=run_id)
        return None

    def close(self) -> None:
        """Send what is left. For programs that end, such as the command line."""
        with never_raise("send the last spans"):
            self._client.shutdown()


def send_score(client: Langfuse, trace_id: str | None, score: Score) -> None:
    """The id is stable, so sending a score again replaces it. Scores skip the span masking."""
    client.create_score(
        trace_id=trace_id,
        score_id=f"{trace_id}-{score.name}",
        name=score.name,
        value=score.value,  # type: ignore[arg-type]
        data_type=score.data_type,  # type: ignore[arg-type]
        comment=redact(score.comment) if score.comment else None,
    )


def create_tracer(
    settings: Settings,
    *,
    prompt_version: str,
    share: bool = False,
    environment: str | None = None,
    **sdk: Any,
) -> LangfuseTracer | NullTracer:
    """`share` asks for public traces and only works on the snapshot. `sdk` goes to Langfuse as it is."""
    public, secret = settings.langfuse_public_key, settings.langfuse_secret_key
    if public is None or secret is None:
        return NullTracer()
    with never_raise("connect to Langfuse"):
        client = Langfuse(
            public_key=public.get_secret_value(),
            secret_key=secret.get_secret_value(),
            base_url=settings.langfuse_base_url,
            environment=environment,
            mask_otel_spans=mask_spans,
            should_export_span=should_export,
            **sdk,
        )
        return LangfuseTracer(
            client,
            public_key=public.get_secret_value(),
            model=settings.agent_model,
            prompt_version=prompt_version,
            share=share,
        )
    return NullTracer()
