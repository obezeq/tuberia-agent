"""Every limit of a run, in one place."""

from pydantic import BaseModel, ConfigDict


class AgentLimits(BaseModel):
    model_config = ConfigDict(frozen=True)

    model_calls: int = 16
    model_retries: int = 2
    tool_calls: int = 24
    """All tools together, reading the skill included. Reaching it ends the run."""

    searches: int = 6
    summaries: int = 8
    full_summaries: int = 5
    recent_lists: int = 2
    check_calls: int = 5
    """More than the checks a draft gets, because a malformed draft is refused without using one."""
    saves: int = 2
    shows: int = 2
    """Of each kind. One is enough, and a second lets the model correct a wrong channel or video."""
    proposals: int = 2
    quick_answers: int = 1
    explanations: int = 1

    run_seconds: float = 240
    """Looked at between steps, so the step in progress always finishes."""

    @property
    def per_tool(self) -> dict[str, int]:
        return {
            "search_library": self.searches,
            "get_summary": self.summaries,
            "list_recent": self.recent_lists,
            "check_brief": self.check_calls,
            "save_brief": self.saves,
            "show_channels": self.shows,
            "show_latest": self.shows,
            "show_summary": self.shows,
            "show_moments": self.shows,
            "propose_follow": self.proposals,
            "propose_summary": self.proposals,
            "ask_tuberia": self.quick_answers,
            "explain_limit": self.explanations,
        }
