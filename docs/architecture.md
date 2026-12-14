# Architecture

One agent, six tools, and a boundary: the model proposes, code decides what counts, and a person approves. This page describes the code as it is. The [decision records](decisions/README.md) explain why.

## Context

```mermaid
flowchart LR
    person(["Person"]) -->|"question, decision"| app["TuberIA Research<br/>web app or command line"]
    app -->|"MCP, inside the process"| snap[("Snapshot<br/>12 summaries in data/")]
    app -.->|"MCP over HTTP, with the<br/>key of a visitor, optional"| live["TuberIA server"]
    app -->|"chat model and judge"| router["OpenRouter"]
    app -.->|"traces, optional"| langfuse["Langfuse"]
    app -->|"one JSON file per brief,<br/>never for a visitor's account"| files[("var/briefs")]
```

Dashed lines are off until their keys are set. The question, the passages the agent reads and the claims leave the machine for OpenRouter, and for Langfuse when tracing is on and the run is on the bundled summaries. The search model runs locally.

## Layers

```mermaid
flowchart TD
    entry["streamlit_app.py and cli.py"] --> boot["bootstrap.py<br/>chooses and connects the concrete classes"]
    boot --> adapters["Adapters<br/>library, judges, storage, observability, ui"]
    boot --> agent["agent<br/>tools, prompt, limits, run loop"]
    agent --> research["research<br/>ledger, search, check, saving"]
    adapters --> research
    research --> ports["ports.py<br/>protocols"]
    ports --> domain["domain<br/>evidence, briefs, checks, runs"]
```

**The dependency rule: imports point down, never up.** The domain depends only on Pydantic. `ports.py` describes what the application needs from outside: `Library`, `ClaimJudge`, `BriefStore` and `Researcher`. `bootstrap.py` is the only module of the application that picks the real ones, so a test can replace any of them with a fake. The evaluation commands sit outside these layers and connect what they need.

| Path in `src/tuberia_agent/` | Responsibility |
| --- | --- |
| `domain/` | Types with their own rules: a claim needs evidence, a brief is reviewed once |
| `research/` | The method, without any framework: number evidence, merge searches, check, save |
| `agent/` | Everything about Deep Agents: the tools the model sees, the prompt, the skill, the limits, the run loop |
| `library/` | One MCP client, and the MCP server over the snapshot |
| `judges/` | Jev through OpenRouter, and a chat model as a tested alternative that is not connected |
| `connection.py` | Opens the TuberIA account of one visitor, and forgets it. Knows nothing about MCP |
| `budget.py` | Counts the runs of a day, for each key and for the whole web app |
| `storage/` | Briefs as files, or in memory for tests |
| `observability/` | One Langfuse trace per run. Does nothing without keys |
| `ui/` | The page and the Markdown export |
| `data/`, `evals/` | Build the snapshot, and measure. Neither is part of a run, except that the server reads what `data/` built |

## Two ways into the web app

| | Demo | Connected |
| --- | --- | --- |
| Library | The 12 bundled summaries | The channels and summaries of the visitor's own TuberIA |
| What opens it | A code from the settings. Without one it is closed | A TuberIA key that the visitor pastes |
| Agent | One for all sessions | One for each connection |
| Briefs | Files in `var/briefs/` | In memory, until the visitor disconnects or reloads |
| Traces | Langfuse, if it is configured | None |

The chat model and the judge client are built once and used by every agent. They hold nothing about a visitor. Everything else of a connected account belongs to one browser session:

```mermaid
flowchart LR
    key(["Pasted key"]) --> account["Account<br/>one per browser session"]
    account --> connector["Connector<br/>one per process, holds no visitor"]
    connector --> connection["Connection<br/>MCP session, agent, briefs in memory"]
    connection --> live["TuberIA server<br/>address from the settings"]
```

- `streamlit_app.py` keeps the `Account` in a Streamlit cache with session scope. Streamlit releases it when the browser session ends, and that closes the MCP session. The cache takes no argument, so a key is never a cache key.
- The field of the key is emptied before the key is used. Every try gets a new field, because a browser keeps the text of a field that keeps its name.
- Connecting reads the channels, one page of the newest summaries and one search by meaning, and tries each of them once. So a wrong key, a missing permission, a plan without MCP access or a rate limit is explained in the form, and not in the middle of a run.
- When search by meaning does not answer, the account still opens. The agent searches by words, and each step says that a search failed.
- If the browser loses its connection for a moment, Streamlit ends what belongs to the session. The page says that the key was forgotten. A draft can still be read and downloaded, but not approved.
- A question belongs to the library it was asked in. If that account is gone, the question goes back to its field and is never run on the demo, which can be traced.
- The channel names of an account are written by strangers, so the agent receives them marked as data.

The page knows none of this: it receives an `App` with a door for the demo, an account and a budget. All the logic of the demo code is in `ui/demo_door.py`.

## One run

```mermaid
sequenceDiagram
    actor P as Person
    participant R as Run loop
    participant M as Agent model
    participant T as Tools
    participant L as Library (MCP)
    participant J as Judge
    P->>R: Question
    R->>L: Which channels are there?
    R->>M: Question, channels, language
    M->>T: read_file (the research-brief skill)
    loop Until it has enough, or a limit is reached
        M->>T: search_library or get_summary
        T->>L: search_moments and search_summaries, or get_summary
        L-->>T: Passages
        T-->>M: Numbered evidence: E1, E2, E3
    end
    loop 3 checks at most
        M->>T: check_brief(draft)
        T->>T: Code rules: ids, times, quotes
        T->>J: One call per claim with its evidence
        J-->>T: Label and confidence
        T-->>M: Passed, or the claims to repair
    end
    M->>T: save_brief(draft_id)
    T-->>R: The checked text is saved as a draft
    R-->>P: Outcome and brief
    P->>R: Approve or reject
```

`AgentResearcher.run` gives every run its own ledger, checker and tools, so two runs never share evidence or drafts. It yields each step as it happens and ends with exactly one `RunResult`. The model can stop early or say that it succeeded: neither matters, because the outcome comes from what the tools recorded.

| Outcome | Means |
| --- | --- |
| `saved` | A draft passed the check and waits for a person |
| `saved_not_covered` | The draft has no claims and says what the agent did not find |
| `check_failed` | The last draft did not pass. Nothing was saved, and the failed claims are shown |
| `incomplete` | The run ended before a draft was ready: a limit, an error, or the model stopped early |

### Tools

| Tool | What the model gives | What it gets |
| --- | --- | --- |
| `search_library` | A sentence, up to 3 keywords, a channel if it wants | Up to 8 videos, each with up to 5 passages |
| `get_summary` | A video id, `full` or `compact` | The summary as numbered passages |
| `list_recent` | A number of days, up to 90 | Titles only. Nothing here can be cited |
| `check_brief` | A complete draft | `passed` and a `draft_id`, or the claims to repair |
| `save_brief` | A `draft_id`. Never the text | The id of the saved draft |
| `read_file` | A path under `/skills/` | The instructions of the method. Any other path is refused |

`search_library` runs two searches, by meaning and by words, and merges the videos by position (reciprocal rank fusion, k = 60). If one search fails, the other answers and the result says so.

## The evidence ledger

`research/ledger.py` gives a number to every passage that searches and summaries show in a run: `[E12] (12:34) text`. It keeps the video, channel, second, kind, speaker and whether a quote is verified. The same passage keeps the same number.

- The model cites numbers, never links or times. Code builds the links from the ledger, so they can not be invented.
- A number that was not shown in this run does not exist. Nothing carries over from an earlier run.
- A draft has no field for free prose. Each claim has 1 to 3 pieces of evidence, and a brief has 12 claims at most.
- A saved brief keeps a copy of the evidence it cites, so it can be read on its own.

## The check

`research/checking.py` runs in two steps. The cheap one goes first.

1. **Code.** Every cited id is in the ledger. Every time is inside its video. Quotes are verified quotes. A draft without claims needs at least 2 searches behind it. Any problem returns without paying for the judge.
2. **Judge.** One call per claim, four at a time. It sees the claim and the evidence it cites, and answers `supported`, `partial` or `unsupported` with a confidence. A claim passes only with `supported` and a confidence of at least 0.8 (`JUDGE_THRESHOLD`).

The draft passes when every claim passes. Its id is a hash of its content, so changing one word makes a different draft that needs its own check. `save_brief` takes only the id and saves the text that the checker kept. The model can not change the text between the check and the save.

Before both steps, the `check_brief` tool compares the language of the draft with the language of the run. That is the one the person chose. Without a choice, it is the language of the question, or English when that is not clear. A draft in another language goes back without using a check. The language is recognised by common words, so a very short or mixed text can get through.

Clear verdicts are remembered during the run, so a repaired draft pays only for the claims that changed. The check proves that a *summary* supports a claim, not that the video does. The title, the headings and the list of what was not found are not judged.

## Limits

All in [`agent/limits.py`](../src/tuberia_agent/agent/limits.py), except the rows about one request and about the web app.

| Per run | Limit |
| --- | --- |
| Model calls | 16 |
| Tool calls, all together | 24 |
| `search_library`, `get_summary`, `list_recent` | 6, 8 (5 of them `full`), 2 |
| `check_brief`, `save_brief` | 5 calls, of which 3 are real checks, and 2 |
| Time | About 240 seconds. It is read between steps, so the step in progress finishes |
| One request to the agent model | 60 seconds, and 2 retries for network or server errors |
| One request to the judge | 20 seconds, no retry |
| Runs per browser session, in the web app | 3 |
| Runs per connected key and day, in the web app | 10 (`RUNS_PER_ACCOUNT_PER_DAY`) |
| Runs of the whole web app per day | 100 (`RUNS_PER_DAY`) |

The last two are counted in memory when a run starts. The day is in UTC, and a restart starts the count again. A key is remembered by a salted hash that changes with every start, never by itself.

No limit in the code is in money. Set a credit limit on the OpenRouter key.

## When something fails

| Failure | What happens |
| --- | --- |
| The library can not be reached at the start | The run ends as `incomplete` before calling any model |
| A library call fails | Temporary errors are retried, up to 2 times. Then the model gets the error code and can try something else |
| The search model is not ready or does not load | A search waits 10 seconds at most for it, then uses words only and says so |
| The judge fails, refuses or answers badly | The claim does not pass. An error never counts as support |
| The model sends a malformed draft, or one in the wrong language | It is told what is wrong. No check is used |
| The agent model fails | The run ends with nothing new saved. Only the type of the error is logged, because its text could hold account details |
| Langfuse is down | The run continues without its trace |
| The same draft is saved twice | The same brief comes back |

If a draft was already saved when a limit or an error stops the run, the outcome is still `saved`.

## The MCP contract

The agent's code reads the library through five read tools of the TuberIA [MCP](https://modelcontextprotocol.io) contract. The model never sees them: it sees the six tools above.

| Contract tool | Used for |
| --- | --- |
| `search_moments` | Search by meaning |
| `search_summaries` | Search by words |
| `get_summary` | One summary |
| `get_latest_summaries` | `list_recent`, and the list of videos on the page |
| `list_followed_channels` | The channel names given to the model |

| | Snapshot | Live |
| --- | --- | --- |
| Server | In the same process, over `data/` | A TuberIA server, over HTTP with a key |
| Turn it on | Default | Command line: set `TUBERIA_API_KEY`. Web app: the visitor pastes a key |
| Address | None | `TUBERIA_MCP_URL`, by default `https://tuberia.app/mcp`. It must be https, except on the same machine |
| Language of the summaries | English | Not known. The agent tries the language of the question, then English |
| Date | Fixed: 24 October 2026 | Today |
| Traces | Can be made public | None in the web app. Never public on the command line |
| Tested | Yes | Only against a local HTTP server with the same contract. Never against the real service |

The same tests run against both kinds of connection. The snapshot does not have some facts, such as the date a video was published. It leaves them empty instead of inventing them. Tools of the contract that spend credits or change an account are not in the snapshot server, and the client never calls them.

## Security model

**What is not trusted:** the text of summaries, the output of both models, and the question.

| Threat | Control, in code |
| --- | --- |
| A summary contains instructions | Library text arrives in a marked block as data. Invisible characters are removed, and angle brackets are replaced so the text can not close its block |
| The model obeys them anyway | It has no shell, no web access, and no tool that sends, publishes or deletes. The worst it can save is a private draft |
| The model skips the check or changes the text | `save_brief` accepts only the id of a draft that passed |
| The model approves its own work | There is no tool for it. Only the page and the command line record a review, and only once per brief |
| A changed tool description on a live server | The model never sees the descriptions of the MCP server. Code calls a fixed list of tools |
| A key of the settings leaks | Keys come from the environment and are never put in a prompt. They are replaced with `[KEY]` before a trace is sent |
| A visitor's key leaks | It stays in the memory of one session. It is not in a cache key, an address, a log, a trace, an error or a file. Its form is checked before it is used, so text pasted by mistake is never sent |
| A visitor sends a key to another server | The address is a setting. The page has no field for it, and a redirect to another address is not followed |
| One visitor reaches the library of another | Each browser session has its own MCP session, agent and briefs. A test runs two sessions with two keys at the same time |
| A stranger uses a public app | A code for the demo, a key for an account, limits per session, per key and per day, and the credit limit of the key. See [Deployment](deployment.md) |
| A stranger guesses the code | From the third wrong code, the whole app waits before it reads another one: 1 second, then twice as long each time, up to 30 |

**What remains.** A hostile summary can still bias what the agent writes, and a false sentence in a summary counts as evidence. The codes are shared words, not user accounts, and a new browser session starts a new count of runs. Someone who keeps sending wrong codes can make the others wait to open the demo. The host of the app could read a key from its memory. [The security policy](../SECURITY.md) says how to report a way around these controls.
