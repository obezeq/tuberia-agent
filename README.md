<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cover-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/cover-light.svg">
  <img src="docs/assets/cover-light.svg" width="100%" alt="TuberIA Research. Ask for a brief. Get claims you can check, second by second. A question goes to three video timelines, exact seconds support each claim in a brief, and the brief waits for approval.">
</picture>

# TuberIA Research

[![CI](https://github.com/obezeq/tuberia-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/obezeq/tuberia-agent/actions/workflows/ci.yml)
[![Python 3.12 or 3.13](https://img.shields.io/badge/python-3.12%20%7C%203.13-3776AB)](pyproject.toml)
[![Code license: MIT](https://img.shields.io/badge/code%20license-MIT-555555)](LICENSE)

**TuberIA Research** is an AI agent that answers questions from a library of YouTube video summaries. It writes a short brief, checks each claim against the passages it cites, and leaves the brief for a person to approve or reject. It also looks things up, and it can propose a change to your TuberIA account, which happens only if you confirm it.

[TuberIA](#relation-to-tuberia) is the author's earlier product, which summarizes YouTube videos. This repository, `tuberia-agent`, is the agent behind the app. It is a university project.

**Try it:** [TuberIA Research, live on Streamlit](https://tuberia-research.streamlit.app). The demo opens with a code from the author. Without one, you can connect your own TuberIA.

See it work: public traces of [a comparison](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/bb14a489f5737d8e047527ca37c5ae90), [a report in Spanish](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/76d53173edfbca7e52a9904e39e2e389) and [a search for moments](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/94671851bacdb967b7e3b833843d68dd). **For the course (option A):** the [project report](docs/project-report.md) maps each requirement to a section: search in company documents (retrieval-augmented generation, RAG), [where natural language processing is used](docs/project-report.md#2-where-natural-language-processing-is-used), the autonomous action (the agent saves the checked draft), the [architecture](docs/project-report.md#5-architecture-and-technical-details) and the [results](docs/project-report.md#7-the-verification-loop-and-the-results).

![A finished brief: two video timelines with the cited moments in red, and a claim beside its evidence](docs/assets/app-brief.png)

## What you can ask

There are two libraries: the **demo**, a fixed copy of 12 summaries, and **your own TuberIA**, connected with a key.

| You write | What you get | Demo | Your TuberIA |
| --- | --- | --- | --- |
| "Compare what Karpathy and Kurzgesagt say about..." | A checked brief to approve or reject | Yes | Yes |
| "Which channels do I follow?" | The list | Yes, those of the demo | Yes |
| "What is new this week?" | The newest summaries | Yes, up to the date of the copy | Yes |
| "Show me the summary of this video" | The summary | Yes | Yes |
| "Where do they talk about dark energy?" | Videos and minutes | Yes | Yes |
| "Quick answer: ..." | TuberIA's own answer, marked as not checked by this agent. It uses one of your questions of the day | A brief instead | Yes |
| "Follow @channel" | A proposal. **Nothing changes until you confirm it** | No, it says why | Yes |
| "Summarize this video: link" | The summary if it exists. If not, a proposal with its cost | Only if it exists | Yes |
| "Unfollow this", "cancel my plan" | An explanation: do it in TuberIA itself | No | No |

When it is not clear what you want, the agent writes a brief.

### Why you confirm

A new summary spends credits, following a channel starts a summary for each of its new videos, and neither can be undone from here. A model can misread a request, so it only proposes. The page shows the exact addresses, the cost and what will follow. You press **Confirm** or **Cancel**, and code outside the agent sends that change once. Code also takes every address from your own message, so a sentence inside a video can not choose one.

![A scripted replay of a proposal to follow 2 invented channels: the request, both channel addresses in full, what happens if you confirm, including that each summary uses credits and that it can not be undone here, and the Confirm and Cancel buttons](docs/assets/app-confirm.png)

## A brief

The agent searches the library, reads the summaries it needs and writes a short brief. Each claim links to the moments of the videos behind it, or to the whole video when it rests on the overview. A claim that its evidence does not support goes back to the agent, and a draft that never passes is not saved.

This is part of a brief from a real run on 13 December 2026, with the first complete version of the agent. That run has no public trace. The [traced run](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/76d53173edfbca7e52a9904e39e2e389) of the same request is from 14 December, with the final version, and all 8 of its claims passed the first check. The request was *"Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos"* (a report in Spanish on Jev, an AI model that makes decisions: price, strengths and failures). It shows 3 of its 9 claims, translated here from Spanish.

> **Jev: price, strengths and limitations**<br>
> Draft, not reviewed
>
> **Price**
> - TypeSafe says that Jev can be up to 440 times cheaper than frontier models for simple decision-making tasks. [Patrick Boyle, 27:42](https://www.youtube.com/watch?v=T-oXyXwD6sE&t=1662s)
> - According to the video, Jev charges for input tokens and not for output tokens. [Dot CSV Lab, 7:06](https://www.youtube.com/watch?v=AwYYpXfFM9k&t=426s)
>
> **Failures and limits**
> - The author warns that Jev's flexibility does not guarantee that it is the best in every field: specialized classifiers can do better at the tasks they were trained for. [Dot CSV Lab, 20:52](https://www.youtube.com/watch?v=AwYYpXfFM9k&t=1252s)
>
> **What the agent did not find**
> - The current commercial rate in a standard unit, such as the cost per million tokens.

In that run two claims failed the first check. The agent repaired them and the second draft passed. It took 8 model calls and 27 seconds, and the agent model cost $0.0022. The calls that checked the claims are not in that price.

## How it works

```mermaid
flowchart LR
    accTitle: Who decides what in a run
    accDescr: A request goes to the model, which decides what kind of answer it needs, what to search and read, what to claim and how to repair a claim. The model and code pass drafts, proposals and what to repair back and forth. Code decides what can be cited, whether each claim passed, what is saved, which addresses are yours and how a run ended. Code gives a person a checked draft or an exact proposal, and the person approves or rejects a brief, or confirms or cancels a change.
    ask(["Request"]) --> model
    model["<b>The model decides</b><br/><br/>what kind of answer it needs<br/>what to search and read<br/>what to claim, citing what<br/>how to repair a claim"]
    code["<b>Code decides</b><br/><br/>what can be cited<br/>whether each claim passed<br/>what is saved<br/>which addresses are yours<br/>how a run ended"]
    person["<b>A person decides</b><br/><br/>approve or reject a brief<br/>confirm or cancel a change"]
    model <-- "draft or proposal,<br/>what to repair" --> code
    code -- "checked draft,<br/>exact proposal" --> person
    classDef model fill:#fde9c8,stroke:#8a5a00,color:#1f1f1f
    classDef code fill:#e3ecf7,stroke:#2f5d8c,color:#1f1f1f
    classDef person fill:#dff0e0,stroke:#2e6b34,color:#1f1f1f
    class model model
    class code code
    class ask,person person
```

- **One agent, one skill.** The model chooses the kind of answer by choosing a tool, from what each tool description says. There is no separate step that sorts requests. The only skill is the method for a brief, and the model reads it when it writes one.
- **The model** chooses the searches, the videos and the words of a brief. It never writes a link or a time: it cites a passage by its number, and code builds the link. Lists, summaries and moments are shown as the library gives them, so the model can not change them.
- **Code** keeps the list of passages, runs the check, limits the run and decides how it ended. The judge is a second model, [Jev](https://openrouter.ai/typesafe/jev-1.14), which only labels a claim as supported, partly supported or unsupported. If it fails or does not answer, the claim does not pass.
- **A person** makes the final decision. The agent has no tool that approves a brief, and none that changes an account.

| Part | Choice |
| --- | --- |
| Agent | `openai/gpt-6-luna` through OpenRouter, on [Deep Agents](https://github.com/langchain-ai/deepagents) and LangGraph |
| Judge | [`typesafe/jev-1.14`](https://openrouter.ai/typesafe/jev-1.14), a decision model. A claim passes with `supported` and confidence of at least 0.80 |
| Search | BM25 by words and `paraphrase-multilingual-MiniLM-L12-v2` by meaning, on the local processor, merged by reciprocal rank fusion |
| Library | The TuberIA [Model Context Protocol (MCP)](https://modelcontextprotocol.io) contract: a fixed copy of 12 summaries served in the same process, or a person's own account |
| Traces | Langfuse |
| Interface | Streamlit |

[Architecture](docs/architecture.md) explains each part, the [project report](docs/project-report.md#5-architecture-and-technical-details) why these models, and the [decision records](docs/decisions/README.md) why it is built this way.

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Git and an [OpenRouter API key](https://openrouter.ai/settings/keys). uv installs the right Python version.

```bash
git clone https://github.com/obezeq/tuberia-agent.git
cd tuberia-agent
uv sync --locked
cp .env.example .env
```

Put your key in `.env` as `OPENROUTER_API_KEY`, then ask:

```bash
uv run tuberia-agent ask "Compare what Karpathy and Kurzgesagt say about letting AI work without supervision"
```

A run calls paid models, so set a credit limit on the key. The first run also downloads a model for search by meaning (about 220 MB). Until it is ready, search uses words only.

No key? Look at a scripted replay in the web app. It calls no model, and it can show a brief, a list and a confirmation:

```bash
TUBERIA_UI_SCRIPTED=1 uv run streamlit run streamlit_app.py
```

To run the offline tests, lint and type checks as CI does: `make setup`, then `make check`. They need no key and no network. [Contributing](CONTRIBUTING.md) has the rest.

### Command line

| Command | What it does |
| --- | --- |
| `uv run tuberia-agent ask "request"` | Shows each step and prints the brief as Markdown, or the list, summary or moments. `--language es` chooses the language, `--share` gives the trace a public link |
| `uv run tuberia-agent review BRIEF_ID --approve --note "why"` | Records your decision. Use `--reject` to turn it down. It can not be changed later |
| `uv run tuberia-agent library --search "words"` | Shows which library is in use and tries a search. Calls no paid model. The first time, the search model (about 220 MB) is still downloading, so run it again after a minute |
| `uv run tuberia-agent rebuild` | Rebuilds the search data in `data/` from the source files. Needs no key |

`ask` prints the brief on standard output and everything else on standard error, so `ask "question" > brief.md` keeps only the brief. Saved briefs are in `var/briefs/`. The command line can not follow channels, ask for new summaries or get quick answers, even with a live account: those need the web app.

### Web app

```bash
DEMO_WITHOUT_CODE=true uv run streamlit run streamlit_app.py
```

While the agent works, each step says in plain words what it does, and under it which tool it used, which MCP (Model Context Protocol) tools that tool really called, and how long it took. When it ends, each of those lines opens to show what the model sent.

There are two ways in: the **demo**, which opens with a code (`DEMO_WITHOUT_CODE` skips it on your machine), or **your own TuberIA**, with a key that you paste and that a reload forgets.

| Permission of the key | Its name in TuberIA | Needed to |
| --- | --- | --- |
| `channels:read` and `summaries:read` | Read followed channels, Read summaries and ask about them | Connect, look things up, get briefs and quick answers. Nothing in the account can be changed with them |
| `channels:write` | Follow and unfollow channels | Follow channels |
| `summaries:create` | Summarize videos (uses allowance) | Summarize new videos |

Give the key only what you will use. The last two matter only where the app has changes turned on. Without one of them, research still works, and the page names the missing permission when you confirm.

Ask, watch the steps, open each claim beside its evidence, then approve or reject the draft and download it as Markdown. [Deployment](docs/deployment.md) explains how to publish it, hand out codes and close the demo.

### Optional settings

[`.env.example`](.env.example) lists the settings most people need. With [Langfuse](https://langfuse.com) keys, each run leaves a trace of its searches, model calls and verdicts: see [Observability](docs/observability.md).

## Evaluation

Search was measured on 52 held-out questions over the 12 videos of the library. 33 more were used only for tuning. Each question has a known video and a known moment.

| Search | Right video first | Right video in the first 5 | Right moment in the first 5 passages |
| --- | --- | --- | --- |
| By words | 34 of 52 | 40 of 52 | 12 of 52 |
| By meaning | 47 of 52 | 51 of 52 | 37 of 52 |
| Both merged, as the agent does | 46 of 52 | 51 of 52 | 34 of 52 |

Finding the video works. Finding the exact moment is weaker, and for 9 of the 52 questions no passage starts within 60 seconds of the marked moment. Merging the two searches did not beat search by meaning here. It is kept because the agent still gets results when search by meaning is not available. With only 12 videos, finding the right one is easy, so these numbers say nothing about a large library.

[Evaluation](docs/evaluation.md) has the method, the intervals and the limits. The numbers are in [`data/evals/results/`](data/evals/results).

### Agent tasks

Each task ran twice with a real model, and code graded the result: how the run ended, which videos the brief cites, its
language, and whether it admits what it did not find.

| Attempts that pass every check | 15 tasks | 10 tasks held out |
| --- | --- | --- |
| First version, before any fix | 26 of 30 | Not run |
| First complete version, 13 December 2026 | 30 of 30 | 19 of 20 |
| Final version, with lists, proposals and two fixes, 14 December 2026 | 30 of 30 | 20 of 20 |

The fixes came from failures on the 15 tasks, so the held-out column is the fairer one. Two of its tasks were read later to
understand a defect, so they are not fully unseen any more.

### Kind of answer

24 requests, twice each, half of them held out. The agent chose the right kind of answer with the right arguments in 48 of
48 attempts, and it never proposed a change that nobody asked for. The account in this test is invented.

The checks do not say whether a brief is useful: a person has to read it. The judge accepted no wrong claim in 31 labelled
pairs, which the project wrote and labelled itself. Small sets like these show that known defects are gone, not how often
the agent is right. Method, intermediate versions and limits are in [Evaluation](docs/evaluation.md).

## What it never does

- Approve a brief, or change an account by itself.
- Follow or summarize something you did not write in your request, or propose it after reading text of the library.
- Send a change twice. If no clear answer comes back, it reads the account, and says so when the result is not known.
- Unfollow, mute, delete, pay, or change the settings of your TuberIA.
- Use a quick answer as evidence for a brief.
- Record or store the runs of a connected account, or write its key anywhere.

## Limits

- **Connected accounts have been tested only against a local server** with the same contract and invented accounts. That includes following, summarizing and quick answers. Nobody has tried them with the real service yet. Following and summarizing are **off by default**, and `ACCOUNT_CHANGES=true` turns them on, as the live app does. Read each proposal before you confirm it.
- **Each request starts from zero.** The agent does not remember the one before, and it does not chat.
- **A proposal takes 10 channels or 1 video**, by @handle, link or channel id. A name is not enough, because two channels can share it.
- **"Do not follow @this" depends on the model and on you.** The address is in your message, so code accepts it. Read the addresses before you confirm.
- **One kind of answer per request.** If you ask for two things, the page names what was left and puts it in the box for you to send.
- **A summary is not the video.** The check compares a claim with summaries written by AI. It does not open the video, so it can not catch a mistake in the summary. Open the linked moment before you rely on a claim.
- **The judge can be wrong.** It is a model, and its confidence is not the chance that it is right.
- **Only claims are judged.** The title, the headings and the list of what was not found are not. "Did not find" is about the agent, not a fact about the library.
- **The library is small and fixed:** 12 videos from 9 channels, dated 24 October 2026. It is small enough to fit in one prompt of many current models, so it does not prove that an agent is needed at this size.
- **Results vary.** The same question can give a different brief.
- **Briefs are files on one machine.** There are no user accounts and no shared history.

## Relation to TuberIA

TuberIA writes summaries of YouTube videos. This project is separate from it and contains none of its code. It reaches the library only through the TuberIA [MCP](https://modelcontextprotocol.io) contract:

- **Snapshot**, the default: a fixed copy of 12 summaries in [`data/`](data), served by an MCP server inside the same process. It needs no account.
- **Live:** the same client reads a real account, with the key that a visitor pastes in the web app or with `TUBERIA_API_KEY` on the command line. Only the web app can also change it, after a person confirms. Tested only against a local server.

## Project layout

```text
src/tuberia_agent/
  domain/          evidence, briefs, checks and runs: no input or output
  ports.py         what the application needs from outside
  research/        evidence ledger, merged search, check, saving
  agent/           the agent: tools, prompt, skill, limits, run loop
  actions/         addresses in a request, and confirmed changes
  library/         MCP client, a visitor's account, and the MCP server over the snapshot
  judges/          models that compare a claim with its evidence
  storage/         saved briefs
  connection.py    the account of one visitor
  budget.py        runs allowed in a day
  observability/   Langfuse traces and scores
  ui/              web interface
  data/            builds the snapshot
  evals/           search, judge, agent and routing evaluation
  bootstrap.py     connects everything
  cli.py           command line
streamlit_app.py   web app entry point
data/              the snapshot and the evaluation sets
docs/              documentation
tests/             offline tests: no network, no keys
```

## Documentation

- [Architecture](docs/architecture.md), [decisions](docs/decisions/README.md) and [deployment](docs/deployment.md)
- [Data](docs/data.md), [evaluation](docs/evaluation.md) and [observability](docs/observability.md)
- [Responsible use](docs/responsible-ai.md) and the [project report](docs/project-report.md). Every page is listed in the [documentation index](docs/README.md)
- [Contributing](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md), [security policy](SECURITY.md), [support](SUPPORT.md) and [changelog](CHANGELOG.md)

## License and data

The code and documentation are under the [MIT License](LICENSE). The contents of `data/` are **not**: the summaries belong to TuberIA, and the videos and the words quoted from them belong to their creators. They are included so that the project can be run and evaluated. There are no transcripts in this repository. [NOTICE](NOTICE.md) says what the license does not cover, and [Data](docs/data.md) what was left out and how to ask for a removal.
