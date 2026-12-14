"""How a run ends without a brief: one answer, given once."""

from threading import Lock

from langchain_core.tools import ToolException

from tuberia_agent.domain.answer import Answer


class Ending:
    """One per run. The tools of one turn run in parallel, so the first answer wins under a lock."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._answer: Answer | None = None
        self._left_over = ""
        self.library_was_read = False
        """Set once the model has seen text from the library. After that, nothing is proposed or spent."""
        self.another_was_refused = False
        """The model gave a second, different answer, so the first one does not cover the whole request."""

    @property
    def answer(self) -> Answer | None:
        return self._answer

    @property
    def left_over(self) -> str:
        """The part of the request that the answer does not cover, in the person's words."""
        return self._left_over

    def give(self, answer: Answer, left_over: str = "") -> None:
        with self._lock:
            if self._answer is not None:
                self.another_was_refused |= answer != self._answer
                raise ToolException("One answer per request. Ask for the other separately.")
            self._answer, self._left_over = answer, left_over
