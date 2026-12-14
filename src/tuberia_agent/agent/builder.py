"""Builds the deep agent with our tools, one readable skill folder, and nothing else."""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from deepagents import (
    FilesystemMiddleware,
    FilesystemPermission,
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    create_deep_agent,
    register_harness_profile,
)
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend
from deepagents.middleware.skills import SkillsMiddleware
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    ToolCallLimitMiddleware,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.agent.model import is_transient
from tuberia_agent.agent.prompt import SYSTEM_PROMPT
from tuberia_agent.agent.recorder import StepRecorder
from tuberia_agent.agent.reminder import FinishReminder

SKILLS_DIR = Path(__file__).parent / "skills"
SKILLS_PROMPT = """
Skills, to read with `read_file`:
{skills_list}
{skills_locations}{skills_load_warnings}"""
READ_FILE = "Read a skill file under /skills/. No other file can be read."

# The only way to remove the `task` tool: subagents would search outside the ledger and the limits.
register_harness_profile(
    "openrouter", HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False))
)


def build_agent(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    limits: AgentLimits,
    has_result: Callable[[], bool],
    recorder: StepRecorder,
) -> Any:
    backend = CompositeBackend(
        default=StateBackend(),
        routes={"/skills/": FilesystemBackend(root_dir=SKILLS_DIR, virtual_mode=True)},
    )
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        # Long summaries stay in the conversation: a file the agent may not read would hide evidence.
        FilesystemMiddleware(
            backend=backend,
            tools=["read_file"],
            custom_tool_descriptions={"read_file": READ_FILE},
            tool_token_limit_before_evict=None,
        ),
        SkillsMiddleware(backend=backend, sources=[("/skills/", "Research")], system_prompt=SKILLS_PROMPT),
        FinishReminder(has_result),
        recorder,
        ModelCallLimitMiddleware(thread_limit=limits.model_calls, exit_behavior="end"),
        ModelRetryMiddleware(max_retries=limits.model_retries, retry_on=is_transient, on_failure="error"),
        ToolCallLimitMiddleware(thread_limit=limits.tool_calls, exit_behavior="end"),
        *(
            ToolCallLimitMiddleware(tool_name=name, thread_limit=limit, exit_behavior="continue")
            for name, limit in limits.per_tool.items()
        ),
    ]
    return create_deep_agent(
        model=model,
        tools=list(tools),
        system_prompt=SYSTEM_PROMPT,
        backend=backend,
        permissions=[  # The first match wins and no match means allowed, so the last rule denies.
            FilesystemPermission(operations=["read"], paths=["/skills/**"], mode="allow"),
            FilesystemPermission(operations=["read", "write"], paths=["/**"], mode="deny"),
        ],
        middleware=middleware,
        name="tuberia-research",
    )
