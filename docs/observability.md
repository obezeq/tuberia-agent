# Observability

Every research run can leave one trace in [Langfuse](https://langfuse.com): what was asked, which tools and models were called, what the judge said about each claim, what it cost and how it ended. The code is in `src/tuberia_agent/observability/`.

Tracing is optional. Without Langfuse keys nothing is recorded and nothing else changes. If Langfuse is down or slow, the run continues: spans and scores are sent in the background, and looking up the trace address waits 3 seconds at most. Data that can not be delivered is dropped.

Without Langfuse, the page still shows the tools, MCP calls and times of each step, from its own record of the run. See [Architecture](architecture.md#what-the-page-shows-of-a-step). That record stays in the browser session, and the two do not depend on each other.

## Turn it on

Set these in `.env`:

| Variable | Value |
|---|---|
| `LANGFUSE_PUBLIC_KEY` | Public key of your Langfuse project |
| `LANGFUSE_SECRET_KEY` | Secret key of the same project |
| `LANGFUSE_BASE_URL` | `https://cloud.langfuse.com`, or the address of your region or server |

## What is recorded

One run is one trace, named `research-run`. The trace id is derived from the run id, so a review made later lands on the same trace.

| Part | Type | Content |
|---|---|---|
| `research-question` | agent, the root | Input: the question. Output: the brief as readable text with its sources, or why none was saved. For a list, a summary or moments: titles and links |
| Model calls | generation | Messages, answer, model, tokens, and the cost in USD that OpenRouter returned with the answer |
| Tool calls, such as `search_library` | tool | Arguments, result, duration, and the error if it failed |
| Library calls, named `tools/call ...` | tool | Which MCP tool was called and how long it took |
| `judge-claim` | evaluator | The claim, the evidence sent to the judge, the verdict, its confidence and the judge's name |
| `judge-model`, inside `judge-claim` | generation | The judge model, its tokens, and the cost in USD that OpenRouter returned |

The trace also carries the session id, the prompt version, and two tags: the library mode (`snapshot` or `live`) and the model.

Graph steps, middleware and the server half of each library call are left out, because they repeat what the other spans show.

## What is never recorded

- **Keys.** OpenRouter, Langfuse and TuberIA keys and authorization headers are replaced with `[KEY]` before anything is sent. Span names, status messages and error events can not be rewritten at that point, so a span with a key in one of them is not sent at all.
- **The note of a review.** It is free text written by a person, and the trace may be public. It stays with the brief.
- **Error text that stops a run.** The trace only says that the run stopped before it had a result.

Questions and library passages **are** recorded. With a live library that includes summaries from a personal account, readable by the members of your Langfuse project. Do not write anything in a question that they should not see.

## Scores

Code computes every score from what happened. The model has no way to set one.

| Score | Values | Meaning |
|---|---|---|
| `outcome` | `saved`, `saved_not_covered`, `check_failed`, `incomplete`, `answered`, `needs_confirmation`, `not_available` | How the run ended |
| `answer_kind` | `channels`, `latest`, `summary`, `moments`, `quick`, `proposal`, `not_available` | What the person got, when it was not a brief |
| `checks_used` | 0 or more | How many times `check_brief` ran |
| `citations_valid` | true or false | For a saved brief: every cited source was shown in this run, and no cited second is after the end of its video. Without a saved brief: whether the last draft got past the code checks and reached the judge |
| `claims_supported_ratio` | 0 to 1 | Claims the judge called `supported`, divided by all claims judged in the last check |
| `approved_by_person` | true or false | The decision of the person who reviewed the brief |

How to read them:

- A score that does not apply is missing, not zero. A brief that only says the library does not cover the question has no claims, so it has no citation or support score.
- `claims_supported_ratio` counts the judge's label and ignores its confidence. A draft can reach 1.0 and still fail the check, because the check also asks for a minimum confidence.
- The ratio says whether claims match their evidence. It does not say whether the brief answers the question well, or whether the summary is right about the video.
- Each score has a fixed id per trace, so sending it again is meant to replace it instead of adding a second one.

## How to read a trace

1. Start at the root. Compare the question with the brief, then look at `outcome`.
2. Follow the tool calls in order. A run for a brief searches, reads summaries, checks the draft and saves it. Other requests usually end after one tool, such as `show_channels`.
3. If `outcome` is `check_failed`, open the last `check_brief`. Its `judge-claim` children show each claim beside the evidence the judge saw.
4. If `outcome` is `incomplete`, look at the last span. A root marked as a warning means the run was interrupted.
5. For cost, use the total of the trace. It is meant to cover the agent's model calls and the judge's. For one of them alone, filter by model. A call that OpenRouter returned no price for, such as a judge call that failed, adds nothing. The cost printed by the command line and shown on the page is the **agent model only**, so it is lower than the total of the trace.

Filter by tag to compare models or modes, by version to compare prompts, and by session to see the runs of one visit.

## How to share a trace

Traces are private unless the application creates its tracer with `share=True`:

```python
tracer = create_tracer(settings, prompt_version="...", share=True)
```

A trace becomes public only when all of these are true:

1. Sharing was asked for, as above.
2. The run used the bundled snapshot. A live library is personal, so its traces are never published, even when sharing is on. In the web app, a run on a visitor's account has no trace at all, and neither has a change that the visitor confirms.
3. The run finished. An interrupted run stays private.

Anyone with the link can then read the whole trace without an account, including the question. To take one back, open it in Langfuse and turn sharing off there. The application can not undo it.

## Tested, and not tested yet

The tests in `tests/observability/` use the real Langfuse client with its network replaced. They cover the trace content, the scores, key removal, sharing, missing keys and Langfuse being down. Traces also arrive in a real Langfuse project: three are public and open without an account, [a comparison](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/4fd542d6dd39e9605354e28b9fe97539), [a report in Spanish](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/8a561effa510a8fcdd44f7acb31688cd) and [a search for moments](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/3f841ea652d3e0f51a0ca3323a98db59).
