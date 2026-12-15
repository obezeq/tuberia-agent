# Changelog

This file lists the changes that people who use or work on the project will notice.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the version is below 1.0.0, a minor release can break compatibility.

## [Unreleased]

### Changed

- Documentation: the README opens with what the project is and where each course requirement is; every diagram has a text alternative; abbreviations are spelled out; tables have headers; links name their target; and the cover plays twice, then stops on the finished picture.

## [0.1.0] - 2026-12-15

### Added

- Under each step, the page shows the tool of the agent, the MCP tools it really called (also when a call failed or was repeated), the claims that went to the judge, and the time. After the run, each line opens to show what the model sent.
- Requests that need no brief get a direct answer: the channels, the newest summaries, one summary, or the moments where something is said. The data comes from the library, not from the model.
- With a connected account, a person can ask for a quick answer from TuberIA. It is marked as not checked, and a brief can not cite it.
- With a connected account, a person can follow up to 10 channels or ask for the summary of a video. The agent only proposes it, and nothing changes until the person confirms. Each change is sent once, and the result is read back when the answer is not clear. Tested only against a local server, so it is off until `ACCOUNT_CHANGES=true`.
- A request that nothing here can do, such as unfollowing a channel, gets an explanation.
- A test with the command line: `tuberia-agent library` shows which library is in use and tries a search.
- Evaluation of the kind of answer, on 24 requests.
- In the web app, a visitor can connect their own TuberIA account with a read-only key. Their runs are not traced and their briefs stay in memory. Tested only against a local server.
- Limits on the runs of a day, for each connected key and for the whole web app.
- `APP_ACCESS_CODE` accepts several codes separated by commas, and wrong codes slow down further attempts.
- An agent that searches a library of video summaries, writes a brief with a source for every claim, and repairs the claims that fail the check.
- A check before saving: code validates the citations, then a second model compares each claim with its evidence. A draft that does not pass is not saved.
- Briefs in the chosen language, or in the language of the question by default, for six languages. A draft that is clearly in another language is sent back.
- Review by a person. A brief stays a draft until someone approves or rejects it, and the agent has no tool to do it.
- Limits on model calls, tool calls, searches, checks and time in every run.
- A web app to ask, follow the steps, read the evidence, decide and download the brief as Markdown. It has a scripted replay that needs no key.
- A command line with `ask`, `review` and `rebuild`.
- A library of 12 video summaries, served inside the process through the TuberIA MCP contract, with search by meaning and by words.
- A live mode that uses the same client with a TuberIA server. Tested only against a local server.
- Optional Langfuse traces, private unless you share them. Keys are removed before a trace is sent.
- Evaluation of search, with results, and commands to evaluate the agent and the judge.
- `.env.example`, with the settings most people need.
- Continuous integration: lint, formatting, types, offline tests with coverage, a dependency audit and a check of the workflow files.
- Documentation: architecture, decision records, deployment, data, evaluation and observability, with a contributor guide, code of conduct, security policy and issue forms.
- MIT license for the code and documentation. The contents of `data/` are not covered by it.

### Changed

- While an account is connected, the top bar says so on every page, with Disconnect beside it. Before, Disconnect was only on the page that asks. After it, the page says that the key is forgotten here and how to delete it in TuberIA.
- The logo goes back to the start page, without losing the code, the connection or the runs.
- The steps to connect an account name the permissions as the settings page of TuberIA shows them.
- A browser session allows 6 requests instead of 3, and the page says how to continue when they are used.
- When no summary names a topic, the page says so and shows at most two near videos.
- A model key that is refused or has no credit is told apart from a passing error.
- The bundled summaries are now the demo of the web app. **Without `APP_ACCESS_CODE` the demo is closed**: before, it was open to everyone. For local work, set `DEMO_WITHOUT_CODE=true`.
- `TUBERIA_MCP_URL` is `https://tuberia.app/mcp` by default and must be https, except on the same machine. `TUBERIA_API_KEY` alone makes the command line read a live account, and the web app ignores it.
- `TUBERIA_UI_DEMO` is now `TUBERIA_UI_SCRIPTED`.
- The agent is told which language the summaries are in.
- The system prompt chooses the kind of answer first. The prompt version is `2026-12-14.2`.
- A model that stops without a result is asked once to finish.
- Before the last check, the agent is told to delete the claims that still fail, instead of losing the whole brief.
- If a page breaks, the log has the type of the error and the place, without its text.

### Fixed

- On Streamlit Community Cloud, a link to a claim or to the decision moved the whole page to a new address and lost the session, so a connected key had to be pasted again. These links now move within the page and leave the address as it is.
- The icons of the host bar are visible again.
- A public trace now shows what is inside each step to visitors without an account. Before, they only saw the steps.

[Unreleased]: https://github.com/obezeq/tuberia-agent/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/obezeq/tuberia-agent/releases/tag/v0.1.0
