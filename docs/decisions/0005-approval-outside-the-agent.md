# 0005. Approval is code outside the agent

Status: accepted, 13 December 2026

## Context

The agent should do something useful alone, and a person should stay responsible for the result. One option is a tool that pauses the agent and asks for permission. Another is to keep the decision out of the agent completely.

## Decision

The agent may save a private draft without asking, because that changes nothing for anyone else. Approving is a function that only the web page and the command line call. No tool of the agent leads to it. A review belongs to the exact text of a draft and can be made once.

## Consequences

- No prompt, summary or model mistake can approve a brief.
- A run never waits for a person, so there is no paused state to store.
- The person decides with the evidence beside the claims, not in the middle of a run.
- A wrong click can not be undone. The question has to be asked again.
- Code can not make someone read. A person can still approve without opening the evidence.
- A later tool that spends credits or changes an account would need permission too. [0010](0010-proposals-confirmed-outside-the-agent.md) solves that in the same way: the agent proposes, and a person confirms after the run.
