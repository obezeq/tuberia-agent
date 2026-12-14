# 0002. One contract, with a snapshot server and a live server

Status: accepted, 13 December 2026

## Context

Anyone should be able to run the project without a TuberIA account, and tests and evaluations need data that does not change. The agent should also be able to work on a real account later.

## Decision

The repository includes an MCP server over a fixed copy of 12 summaries. It implements the five read tools of the TuberIA contract and runs inside the same process. One client, `McpLibrary`, talks to it or to a live server. Only `bootstrap.py` knows which one it is.

## Consequences

- The agent has no code for "demo mode". What is tested on the snapshot is the same path a live account uses.
- The same tests run against the server in the process and against a local HTTP server that asks for a key.
- There is a second implementation of the contract to maintain, and it can drift from the real one.
- **The real service has not been tried.** Until it is, live mode is a design with local tests, not a proven feature.
- Since 14 December 2026 a visitor can open this mode in the web app: see [0009](0009-a-visitors-own-account-with-a-read-only-key.md).
- The snapshot leaves unknown facts empty, such as the publish date of a video.
