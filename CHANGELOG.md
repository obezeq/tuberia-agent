# Changelog

This file lists the changes that people who use or work on the project will notice.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the version is below 1.0.0, a minor release can break compatibility.

## [Unreleased]

### Added

- An agent that searches a library of video summaries, writes a brief with a source for every claim, and repairs the claims that fail the check.
- A check before saving: code validates the citations, then a second model compares each claim with its evidence. A draft that does not pass is not saved.
- Briefs in the chosen language, or in the language of the question by default, for six languages. A draft that is clearly in another language is sent back.
- Review by a person. A brief stays a draft until someone approves or rejects it, and the agent has no tool to do it.
- Limits on model calls, tool calls, searches, checks and time in every run.
- A web app to ask, follow the steps, read the evidence, decide and download the brief as Markdown. It has an optional access code and a scripted replay that needs no key.
- A command line with `ask`, `review` and `rebuild`.
- A library of 12 video summaries, served inside the process through the TuberIA MCP contract, with search by meaning and by words.
- A live mode that uses the same client with a TuberIA server. Tested only against a local server.
- Optional Langfuse traces, private unless you share them. Keys are removed before a trace is sent.
- Evaluation of search, with results, and commands to evaluate the agent and the judge.
- `.env.example`, with the settings most people need.
- Continuous integration: lint, formatting, types, offline tests with coverage, a dependency audit and a check of the workflow files.
- Documentation: architecture, decision records, deployment, data, evaluation and observability, with a contributor guide, code of conduct, security policy and issue forms.
- MIT license for the code and documentation. The contents of `data/` are not covered by it.

[Unreleased]: https://github.com/obezeq/tuberia-agent/commits/main
