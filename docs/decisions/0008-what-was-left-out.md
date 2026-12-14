# 0008. What was left out of the first version

Status: accepted, 13 December 2026. The first row changed on 14 December: see [0010](0010-proposals-confirmed-outside-the-agent.md).

## Context

There were a few days to build the project. Each addition needs tests, an explanation and a place in the limits. The question for each one was what it would improve for twelve videos and one user.

## Decision

| Left out | Why |
| --- | --- |
| Asking TuberIA for new summaries, or following channels. **Added one day later** for a connected account | It spends credits and changes an account. The brief lists what the agent did not find, and the person can add a video |
| Subagents, memory between runs, a todo list | More steps and cost, with no clear gain for one question at a time |
| A reranker, generated context for each chunk, a vector database | The library is too small to show a benefit |
| Web search | Evidence has to come from the library, or its link to a moment is lost |
| User accounts and a shared history | The access code is enough for a demonstration |
| Paid evaluations in continuous integration | Workflows hold no keys. Evaluations are run by hand and their setup is recorded |

## Consequences

These describe the first version.

- The agent has six tools, and each one can be explained and tested.
- It can not fill a gap in the library. It can only say that it found nothing.
- The first candidate to add is a request for a missing video. It needs a person's permission and a key that can spend, so it needs its own decision record.

## What changed

On 14 December 2026 a person can follow channels and ask for a summary, with their own account. The agent proposes and the person confirms after the run, not during it ([0010](0010-proposals-confirmed-outside-the-agent.md)), and each change is sent once ([0011](0011-a-change-is-sent-once-and-read-back.md)). The agent has 14 tools and still one skill ([0012](0012-one-agent-and-one-skill.md)).

The agent still does not suggest a missing video by itself: the person has to bring the link. The other rows are still left out.
