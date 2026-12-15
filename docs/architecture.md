# Architecture

One agent, one skill, 14 tools, and a boundary: the model proposes, code decides what counts, and a person approves or confirms. This page describes the code as it is. The [decision records](decisions/README.md) explain why.

## Context

```mermaid
flowchart LR
    accTitle: Context of TuberIA Research
    accDescr: A person sends a request and a decision to the web app or the command line. The app reads the snapshot of 12 summaries over MCP inside the process, and, optionally, a TuberIA server over MCP and HTTP with a visitor's key. It calls OpenRouter for the chat model and the judge, sends traces to Langfuse when that is configured, and writes one JSON file per brief to var/briefs, never for a visitor's account.
    person(["Person"]) -->|"request, decision"| app["TuberIA Research<br/>web app or command line"]
    app -->|"MCP, inside the process"| snap[("Snapshot<br/>12 summaries in data/")]
    app -.->|"MCP over HTTP, with the<br/>key of a visitor, optional"| live["TuberIA server"]
    app -->|"chat model and judge"| router["OpenRouter"]
    app -.->|"traces, optional"| langfuse["Langfuse"]
    app -->|"one JSON file per brief,<br/>never for a visitor's account"| files[("var/briefs")]
```

MCP is the Model Context Protocol, the interface TuberIA offers to other programs. Dashed lines are off until their keys are set. The request, the passages the agent reads and the claims leave the machine for OpenRouter, and for Langfuse when tracing is on and the run is on the bundled summaries. On a connected account, searches, quick questions and confirmed changes go to the TuberIA server. The search model runs locally.

## Layers

```mermaid
flowchart TD
    accTitle: Layers of the code
    accDescr: streamlit_app.py and cli.py call bootstrap.py, which connects the adapters, the agent and the desk in actions/confirmations.py. The agent uses research and actions/addresses.py. The adapters use research. Research and the desk depend on ports.py, and ports.py depends on the domain. Imports point down, never up.
    entry["streamlit_app.py and cli.py"] --> boot["bootstrap.py<br/>chooses and connects the concrete classes"]
    boot --> adapters["Adapters<br/>library, judges, storage, observability, ui"]
    boot --> agent["agent<br/>tools, prompt, limits, run loop"]
    boot --> desk["actions/confirmations.py<br/>the desk that changes an account"]
    agent --> research["research<br/>ledger, search, check, saving"]
    agent --> addresses["actions/addresses.py<br/>addresses in a request"]
    adapters --> research
    research --> ports["ports.py<br/>protocols"]
    desk --> ports
    ports --> domain["domain<br/>evidence, briefs, answers, actions, runs"]
```

**The dependency rule: imports point down, never up.** The domain depends only on Pydantic. `ports.py` describes what the application needs: `Library`, `QuickAnswers`, `AccountActions`, `ActionDesk`, `ClaimJudge`, `BriefStore` and `Researcher`. The agent receives the first two. Only the desk receives `AccountActions`, so nothing inside the agent has a method that changes an account. `bootstrap.py` is the only module of the application that picks the real ones, so a test can replace any of them with a fake. The evaluation commands sit outside these layers and connect what they need.

| Path in `src/tuberia_agent/` | Responsibility |
| --- | --- |
| `domain/` | Types with their own rules: a claim needs evidence, a brief is reviewed once, a proposal has 1 video or up to 10 channels |
| `research/` | The method, without any framework: number evidence, merge searches, check, save |
| `agent/` | Everything about Deep Agents: the tools the model sees, the prompt, the skill, the limits, the run loop. `tools.py` has the tools for a brief, `answer_tools.py` those that show something, `proposal_tools.py` those that propose. `ending.py` keeps the one answer of a run |
| `actions/` | `addresses.py` finds YouTube channels and videos in text, and guesses nothing. `confirmations.py` is the desk: it sends what a person confirmed, once |
| `library/` | One MCP client, the MCP server over the snapshot, and `account.py`: quick answers and changes over the session of a connected account |
| `judges/` | Jev through OpenRouter, and a chat model as a tested alternative that is not connected |
| `connection.py` | Opens the TuberIA account of one visitor, with its agent and its desk, and forgets it. Knows nothing about MCP |
| `budget.py` | Counts the runs of a day, for each key and for the whole web app |
| `storage/` | Briefs as files, or in memory for tests |
| `observability/` | One Langfuse trace per run. Does nothing without keys |
| `ui/` | The page, one way to draw each kind of answer, the confirmation and the Markdown export |
| `data/`, `evals/` | Build the snapshot, and measure. Neither is part of a run, except that the server reads what `data/` built |

## Two ways into the web app

| Aspect | Demo | Connected |
| --- | --- | --- |
| Library | The 12 bundled summaries | The channels and summaries of the visitor's own TuberIA |
| What opens it | A code from the settings. Without one it is closed | A TuberIA key that the visitor pastes |
| Agent | One for all sessions | One for each connection |
| Quick answers, following channels, new summaries | No. The page says that they need an account | Quick answers, yes. The other two only with `ACCOUNT_CHANGES=true`, the permissions of the key and a Confirm |
| Briefs | Files in `var/briefs/` | In memory, until the visitor disconnects or reloads |
| Traces | Langfuse, if it is configured | None |

The chat model and the judge client are built once and used by every agent. They hold nothing about a visitor. Everything else of a connected account belongs to one browser session:

```mermaid
flowchart LR
    accTitle: What belongs to one browser session
    accDescr: A pasted key opens an Account, one per browser session. The Account uses the Connector, one per process, which holds no visitor. The Connector opens a Connection with its MCP session, agent, desk and briefs in memory. The Connection reaches the TuberIA server at the address from the settings.
    key(["Pasted key"]) --> account["Account<br/>one per browser session"]
    account --> connector["Connector<br/>one per process, holds no visitor"]
    connector --> connection["Connection<br/>MCP session, agent, desk, briefs in memory"]
    connection --> live["TuberIA server<br/>address from the settings"]
```

- `streamlit_app.py` keeps the `Account` in a Streamlit cache with session scope. Streamlit releases it when the browser session ends, and that closes the MCP session. The cache takes no argument, so a key is never a cache key.
- The field of the key is emptied before the key is used. Every try gets a new field, because a browser keeps the text of a field that keeps its name.
- Connecting reads the channels, one page of the newest summaries and one search by meaning, and tries each of them once. So a wrong key, a missing permission, a plan without MCP access or a rate limit is explained in the form, and not in the middle of a run.
- Connecting does not show whether the key can write. That is known when TuberIA refuses a change, and the page then names the missing permission.
- Disconnecting closes the desk first, so nothing more is sent to that account.
- When search by meaning does not answer, the account still opens. The agent searches by words, and each step says that a search failed.
- If the browser loses its connection for a moment, Streamlit ends what belongs to the session. The page says that the key was forgotten. A draft can still be read and downloaded, but not approved.
- A question belongs to the library it was asked in. If that account is gone, the question goes back to its field and is never run on the demo, which can be traced.
- The channel names of an account are written by strangers, so the agent receives them marked as data.

The page knows none of this: it receives an `App` with a door for the demo, an account and a budget. All the logic of the demo code is in `ui/demo_door.py`.

## How a request ends

The model reads the request and chooses a tool. The rule is in the system prompt and in the description of each tool: when to use it, and which tool is its neighbour. No separate step sorts the request, and a tool that fails lets the model try another. The evidence for this choice is in [decision 0012](decisions/0012-one-agent-and-one-skill.md).

| The request | Tool | What the person sees |
| --- | --- | --- |
| A question, a comparison, or anything unclear | The tools for a brief | A draft to approve or reject |
| Which channels, what is new, one summary, where it is said | `show_channels`, `show_latest`, `show_summary`, `show_moments` | Data from the library, drawn by code |
| Asks for a quick answer, with an account | `ask_tuberia` | TuberIA's answer, marked as not checked |
| Asks to follow channels or to summarize a link | `propose_follow`, `propose_summary` | A proposal. If the summary exists, the summary |
| Something no tool can do | `explain_limit` | A fixed text that says why |

Except for a brief, the first answer ends the run: the run loop stops before the next model call. The model gets one line, such as "Shown to the person", and the person gets the data itself. So the model can not change a list or invent a channel.

**One answer for each request.** If the request also asks for something else, the rest is kept in the person's words, shown as "Not done yet" and offered in the question box. It never runs by itself.

## A run that writes a brief

```mermaid
sequenceDiagram
    accTitle: A run that writes a brief
    accDescr: The person sends a question to the run loop. The run loop reads the channels from the library and gives the agent model the question, the channels and the language. The model reads the research-brief skill, then searches and reads summaries until it has enough or reaches a limit, and gets numbered evidence back. Up to 3 times, it sends a draft to check_brief. Code checks ids, times and quotes, the judge gives each claim a label and a confidence, and the model gets a pass or the claims to repair. The model saves the draft by its id, the run loop returns the outcome and the brief, and the person approves or rejects it.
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

`AgentResearcher.run` gives every run its own ledger, checker and tools, so two runs never share evidence or drafts. It yields each step as it happens and ends with exactly one `RunResult`. The model can say that it succeeded: that does not matter, because the outcome comes from what the tools recorded. If it stops with only a sentence, it is asked to finish, one time.

| Outcome | Means |
| --- | --- |
| `saved` | A draft passed the check and waits for a person |
| `saved_not_covered` | The draft has no claims and says what the agent did not find |
| `check_failed` | The last draft did not pass. Nothing was saved, and the failed claims are shown |
| `incomplete` | The run ended before a draft was ready: a limit, an error, or the model stopped early |
| `answered` | A list, a summary, moments or a quick answer was shown |
| `needs_confirmation` | There is a proposal. Nothing has changed |
| `not_available` | The request can not be served here, and the page says why |

### Tools

| Tool | What the model gives | What it gets |
| --- | --- | --- |
| `search_library` | A sentence, up to 3 keywords, a channel if it wants | Up to 8 videos, each with up to 5 passages |
| `get_summary` | A video id, `full` or `compact` | The summary as numbered passages |
| `list_recent` | A number of days, up to 90 | Titles only. Nothing here can be cited |
| `check_brief` | A complete draft | `passed` and a `draft_id`, or the claims to repair |
| `save_brief` | A `draft_id`. Never the text | The id of the saved draft |
| `read_file` | A path under `/skills/` | The instructions of the method. Any other path is refused |
| `show_channels` | Nothing | One line. The person gets the list |
| `show_latest` | A number of days, up to 90, and a channel if it wants | The same |
| `show_summary` | A video id, or the link in the request | The same |
| `show_moments` | A sentence, up to 3 keywords, a channel if it wants | The same |
| `ask_tuberia` | Nothing. Code sends the request as the person wrote it | The same. Refused without an account, after reading the library, or over 500 characters |
| `propose_follow` | The channels named in the request, and what else it asks | One line. Refused after reading the library, or if an address is not in the request |
| `propose_summary` | The link in the request, and what else it asks | The same |
| `explain_limit` | One of three reasons, and the names in the request | One line |

The model sees the same 14 tools in the demo and with an account. In the demo, `ask_tuberia` is refused and the model is told to write a brief. The two `propose_` tools end with an explanation that this needs an account, except that `propose_summary` still shows a summary that exists.

`search_library` runs two searches, by meaning and by words, and merges the videos by position (reciprocal rank fusion, k = 60). If one search fails, the other answers and the result says so.

### What the page shows of a step

Under the plain words of each step there is one technical line: the tool of the agent, the MCP tools it called and the time, such as `search_library → search_moments, search_summaries, 1.2 s`. For a check, it is the number of claims that went to the judge.

The line is a record and not a table of what usually happens. `agent/recorder.py` opens an empty record around each tool call of a run. The library client reports every request there, with retries and failures, and the judge every claim it was asked about. Both find the right record through the context of the call, so tools of one turn and runs of other visitors do not mix. A claim the checker remembered, or a draft that code refused first, never reaches the judge and is not counted. Reading the channel names happens before the first step, so it is in no line. A step that was running when the run ended says that it was stopped, and names no call, because its record never arrived.

When the run is over, each line opens to show the arguments the model sent: shortened, as data, with keys removed. The model reads none of this. `tests/agent/test_model_input.py` compares what it receives, word for word, with what it received before the line existed.

## A change to an account

The agent can only propose. The change happens later, in another object, after a person presses Confirm.

```mermaid
sequenceDiagram
    accTitle: A change to an account
    accDescr: The person asks the page to follow two channels. The agent run lists the addresses in the request, the model calls propose_follow, and code accepts only addresses from that list. The run ends with a proposal, and the page shows the addresses, the cost and what follows. On Cancel, the desk sends nothing. On Confirm, the desk sends follow_channel once for each channel, one after the other. When an answer is not clear, it reads list_followed_channels, which shows the channel or leaves the result unknown. The page then shows what happened to each channel.
    actor P as Person
    participant W as Page
    participant A as Agent run
    participant D as Desk (confirmations.py)
    participant T as TuberIA (MCP)
    P->>W: "Follow @one and @two"
    W->>A: The request
    A->>A: Code lists the addresses in the request
    A->>A: The model calls propose_follow
    A->>A: Code accepts only addresses from that list
    A-->>W: Proposal. The run ends
    W-->>P: Addresses, cost, what follows
    alt Cancel
        P->>W: Cancel
        W->>D: cancel(proposal id)
        Note over D,T: Nothing is sent
    else Confirm
        P->>W: Confirm
        W->>D: confirm(proposal)
        loop Each channel, one after the other
            D->>T: follow_channel, sent once
            alt Clear answer
                T-->>D: Followed, already followed, or refused
            else No clear answer
                D->>T: list_followed_channels
                T-->>D: It is there, or the result is unknown
            end
        end
        D-->>W: One result for each channel
        W-->>P: What happened to each one
    end
```

- **Where the targets come from.** `addresses.py` reads the person's message before the run. It accepts an @handle, a channel id and the usual YouTube links, only as whole words and only from a fixed list of hosts. Look-alike letters, other hosts and cut addresses are refused, and no link is opened. If the model gives an address that the person did not write, the whole proposal is refused.
- **What a person sees.** The request as they wrote it, each address in full, the cost, what starts after it, and that it can not be undone here. What could not be included is named.
- **Once.** The id of a proposal is a hash of its content and its run. The desk sends it at most once, so a double click or a page that is drawn again gets the same results and sends nothing new. Reloading the browser starts a new session, and the proposal is gone.
- **No retry.** Reads are tried again when the network fails. Changes and quick answers are not: they are sent once, and the desk reads the account when the answer is not clear. From the moment a change is sent until its answer, the page counts it as unknown and never as "nothing changed".
- **A limit stops the rest.** After an error that the next channel would also meet, such as a plan limit, the others are marked as not tried.
- **New summaries.** TuberIA may hold the answer up to 25 seconds. If the summary is not ready, the page looks again by itself for about 4 minutes, and later the person asks with "Check again". The video is never sent a second time. Before a proposal, `propose_summary` looks for an existing summary and shows that one instead, at no cost.

Why it works this way: [decision 0010](decisions/0010-proposals-confirmed-outside-the-agent.md) and [decision 0011](decisions/0011-a-change-is-sent-once-and-read-back.md).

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

Clear verdicts are remembered during the run, so a repaired draft pays only for the claims that changed. Before the last check, the agent is told to delete the claims that still fail, so that one stubborn sentence does not cost the whole brief. The check proves that a *summary* supports a claim, not that the video does. The title, the headings and the list of what was not found are not judged.

## Limits

All in [`agent/limits.py`](../src/tuberia_agent/agent/limits.py), except the rows about one request and about the web app.

| Per run | Limit |
| --- | --- |
| Model calls | 16 |
| Tool calls, all together | 24 |
| `search_library`, `get_summary`, `list_recent` | 6, 8 (5 of them `full`), 2 |
| `check_brief`, `save_brief` | 5 calls, of which 3 are real checks, and 2 |
| Each `show_` tool, each `propose_` tool | 2. The second is to correct a wrong channel or video |
| `ask_tuberia`, `explain_limit` | 1 and 1 |
| One proposal | 10 channels, or 1 video |
| Time | About 240 seconds. It is read between steps, so the step in progress finishes |
| One request to the agent model | 60 seconds, and 2 retries for network or server errors |
| One request to the judge | 20 seconds, no retry |
| One change or quick answer sent to TuberIA | 20 seconds to follow, 40 to summarize, 45 for a quick answer. No retry |
| Runs per browser session, in the web app | 6 |
| Runs per connected key and day, in the web app | 10 (`RUNS_PER_ACCOUNT_PER_DAY`) |
| Runs of the whole web app per day | 100 (`RUNS_PER_DAY`) |

Confirming a change does not use a run. The last two are counted in memory when a run starts. The day is in UTC, and a restart starts the count again. A key is remembered by a salted hash that changes with every start, never by itself.

No limit in the code is in money. Set a credit limit on the OpenRouter key.

## When something fails

| Failure | What happens |
| --- | --- |
| The library can not be reached at the start | The run ends as `incomplete` before calling any model |
| A library call fails | Temporary errors are retried, up to 2 times. Then the model gets the error code and can try something else |
| The search model is not ready or does not load | A search waits 10 seconds at most for it, then uses words only and says so |
| The judge fails, refuses or answers badly | The claim does not pass. An error never counts as support |
| The model sends a malformed draft, or one in the wrong language | It is told what is wrong. No check is used |
| A quick answer fails | It is not asked again, because that could use a second question of the day. The agent is told to write a brief |
| A change gets no clear answer | The account is read once. If that does not settle it, the page says that it may have worked and to look in TuberIA |
| The account is disconnected during a change | What was not sent is never sent. What was sent counts as unknown |
| The agent model fails | The run ends with nothing new saved. Only the type of the error is logged, because its text could hold account details |
| Langfuse is down | The run continues without its trace |
| The same draft is saved twice | The same brief comes back |

If a draft was already saved when a limit or an error stops the run, the outcome is still `saved`.

## The MCP contract

The code uses eight tools of the TuberIA [MCP](https://modelcontextprotocol.io) contract. The model never sees them: it sees the tools above.

| Contract tool | Used for | Permission of the key |
| --- | --- | --- |
| `search_moments` | Search by meaning | `summaries:read` |
| `search_summaries` | Search by words | `summaries:read` |
| `get_summary` | One summary, and whether a new one is ready | `summaries:read` |
| `get_latest_summaries` | `list_recent`, `show_latest`, and the list of videos on the page | `summaries:read` |
| `list_followed_channels` | The channel names, and whether a channel is followed | `channels:read` |
| `ask` | Quick answers. Only with an account | `summaries:read` |
| `follow_channel` | Only the desk, after Confirm | `channels:write` |
| `summarize_video` | Only the desk, after Confirm | `summaries:create` |

| Aspect | Snapshot | Live |
| --- | --- | --- |
| Server | In the same process, over `data/` | A TuberIA server, over HTTP with a key |
| Turn it on | Default | Command line: set `TUBERIA_API_KEY`. Web app: the visitor pastes a key |
| Address | None | `TUBERIA_MCP_URL`, by default `https://tuberia.app/mcp`. It must be https, except on the same machine |
| Language of the summaries | English | Not known. The agent tries the language of the question, then English |
| Date | Fixed: 24 October 2026 | Today |
| Traces | Can be made public | None in the web app. Never public on the command line |
| Tested | Yes | Only against a local HTTP server with the same contract. Never against the real service |

The same tests run against both kinds of connection. The snapshot does not have some facts, such as the date a video was published. It leaves them empty instead of inventing them. The last three tools of the table are not in the snapshot server, so nothing in the demo can pretend to do what they do.

When a channel is followed, the app sends only its address. It never sends a notification setting, because for a channel already followed that would change what the person chose.

## Security model

**What is not trusted:** the text of summaries, the names of channels, the output of both models, and the request.

| Threat | Control, in code |
| --- | --- |
| A summary contains instructions | Library text arrives in a marked block as data. Invisible characters are removed, and angle brackets are replaced so the text can not close its block |
| The model obeys them anyway | It has no shell, no web access, and no tool that sends, publishes, deletes or changes an account. The worst it can leave is a private draft or a proposal that nobody has confirmed |
| A video tries to get a channel followed | A proposal can hold only addresses from the person's own message, and none can be made after library text was read |
| A video tries to spend a question of the day | `ask_tuberia` is refused after library text was read. It sends only the person's own request |
| The model proposes something else than what was asked | The page shows the request above the exact addresses, and nothing happens without Confirm |
| A link looks like YouTube and is not | The host has to be one of a fixed list, with no user name and no port. No link is opened |
| A change is sent twice | One proposal, one change. Never retried, also after a double click, a reload or an error |
| Someone confirms for another account | A proposal belongs to the connection that made it. Disconnecting closes its desk |
| The model skips the check or changes the text | `save_brief` accepts only the id of a draft that passed |
| The model approves its own work | There is no tool for it. Only the page and the command line record a review, and only once per brief |
| A changed tool description on a live server | The model never sees the descriptions of the MCP server. Code calls a fixed list of tools |
| A key of the settings leaks | Keys come from the environment and are never put in a prompt. They are replaced with `[KEY]` before a trace is sent |
| A visitor's key leaks | It stays in the memory of one session. It is not in a cache key, an address, a log, a trace, an error or a file. Its form is checked before it is used, so text pasted by mistake is never sent |
| A visitor sends a key to another server | The address is a setting. The page has no field for it, and a redirect to another address is not followed |
| One visitor reaches the library of another | Each browser session has its own MCP session, agent and briefs. A test runs two sessions with two keys at the same time |
| A stranger uses a public app | A code for the demo, a key for an account, limits per session, per key and per day, and the credit limit of the key. See [Deployment](deployment.md) |
| A stranger guesses the code | From the third wrong code, the whole app waits before it reads another one: 1 second, then twice as long each time, up to 30 |

**What remains.** A hostile summary can still bias what the agent writes, and a false sentence in a summary counts as evidence. "Do not follow @this" has the address in the message, so only the model and the person reading the card prevent a mistake. Text that a person pastes counts as theirs. The codes are shared words, not user accounts, and a new browser session starts a new count of runs. Someone who keeps sending wrong codes can make the others wait to open the demo. The host of the app could read a key from its memory. [The security policy](../SECURITY.md) says how to report a way around these controls.
