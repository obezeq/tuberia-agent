# 0006. Deep Agents, with most of it switched off

Status: accepted, 13 December 2026

## Context

The loop of model and tools can be written by hand, built with plain LangChain, or built with [Deep Agents](https://docs.langchain.com/oss/python/deepagents/overview). Deep Agents adds skills, files, subagents and a todo list.

## Decision

Use Deep Agents for the loop, the skill, the permissions on files and the limits. The helper agent and writing files are switched off. The only file the model can read is the skill with the research method.

## Consequences

- Limits, retries and event streams are tested library code, not ours.
- The research method is a Markdown file that a person can read and change.
- Subagents would search outside the ledger and the limits, so switching them off protects the evidence rules.
- It is heavier than this agent needs. Plain LangChain would be enough for six tools.
- The framework is contained in `agent/`. The ledger, the check and the saving do not import it, so it can be replaced.
- It changes fast, so the version is limited to 0.7 and locked.
