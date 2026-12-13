# 0001. A separate repository that reaches TuberIA only over MCP

Status: accepted, 13 December 2026

## Context

TuberIA already exists and writes the summaries. The agent is new. It could live inside TuberIA and read its database, call its REST API, or use the MCP contract that TuberIA offers to other programs.

## Decision

The agent has its own repository and never changes TuberIA. It reads the library only through the read tools of the MCP contract. It does not use `ask`, the tool that answers a question in one call.

## Consequences

- What this project built is easy to see and to assess.
- The agent works with the same access as any other client, so it needs no internal permission.
- Nothing internal to TuberIA has to be published.
- The agent can only know what the contract returns. For example, word-search snippets come without a time.
- Leaving out `ask` means more steps and more model calls. In exchange, every search and every piece of evidence is visible and can be checked.
