"""What the runner needs from tracing. None of these may raise: a broken trace must not break a run."""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from typing import Protocol

from langchain_core.callbacks import BaseCallbackHandler

from tuberia_agent.domain.run import RunResult


class RunTrace(Protocol):
    @property
    def callbacks(self) -> Sequence[BaseCallbackHandler]: ...

    @property
    def trace_id(self) -> str | None:
        """None when tracing is off."""
        ...

    def finish(self, result: RunResult) -> None:
        """Called once, before the context closes."""
        ...

    def url(self) -> str | None: ...


class Tracer(Protocol):
    def start_run(
        self, run_id: str, question: str, session_id: str, mode: str
    ) -> AbstractContextManager[RunTrace]: ...

    def trace_id_for(self, run_id: str) -> str | None:
        """Finds the trace of an earlier run, also after a restart."""
        ...

    def score_review(self, trace_id: str | None, approved: bool, note: str) -> None: ...
