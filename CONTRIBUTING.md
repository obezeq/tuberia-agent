# Contributing

Thank you for helping. Small, focused changes are the easiest to review. For anything larger than a fix, [open an issue](https://github.com/obezeq/tuberia-agent/issues/new/choose) first, so nobody writes code that will not be merged.

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities as the [security policy](SECURITY.md) explains, never in a public issue.

## Set up

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Git and Make. uv installs the right Python version for you.

```bash
git clone https://github.com/obezeq/tuberia-agent.git
cd tuberia-agent
make setup
```

`make setup` installs the locked dependencies and the git hooks. The first commit takes longer than the rest, because the hooks install their own tools.

Lint, types and tests need no API keys. To run the agent itself, copy `.env.example` to `.env` and fill it in. Git ignores `.env`; keep keys out of every other file.

## Everyday commands

| Command | What it does |
| --- | --- |
| `make format` | Formats the code and applies safe lint fixes |
| `make check` | Runs lint, types and offline tests, as CI does |
| `make test` | Runs only the offline tests, with coverage |
| `make hooks` | Runs every git hook on every file |
| `make audit` | Looks up known vulnerabilities in the locked dependencies |

To run one test: `uv run pytest tests/path/to/test_file.py -k name`.

To add a dependency, use `uv add package` (or `uv add --dev package`) and commit `pyproject.toml` together with `uv.lock`. Explain in the pull request why the project needs it.

## Code

- Python 3.12 with full type hints. mypy runs in strict mode, and ruff settles style.
- One module, one reason to change. The domain imports no framework and no network client.
- Depend on a `Protocol`, and connect the real implementation in the composition root, the one place where objects are built.
- Add an abstraction when a second use exists, not before.
- Write code, comments, commits and documentation in plain English.

## Tests

- Every fix comes with a test that fails without it, and every feature with tests of what it must do and must refuse.
- Tests run without network access or keys. Use a fake model and the bundled snapshot.
- Mark a test that needs the network or a key with `@pytest.mark.network`. CI never runs those. Run them yourself with `uv run pytest -m network`.

CI reports coverage but sets no minimum. Use it to find code nobody tested, not as a target.

## Adding a tool

A tool is something the model can decide to call, so each one adds risk and makes the model's choice harder. There are 14 already. First check that no existing tool can do the job.

| Kind | It may | Where | Example |
| --- | --- | --- | --- |
| **Research** | Read the library, and check and save the agent's own draft | `agent/tools.py` | `search_library` |
| **Lookup** | Show library data to the person and end the run | `agent/answer_tools.py` | `show_channels` |
| **Proposal** | Describe a change and end the run. Never make it | `agent/proposal_tools.py` | `propose_follow` |

For every kind:

1. **Open an issue.** Give the question the agent cannot answer today and the tool that would fix it.
2. **Decide where it belongs.** The agent reads the library only through the TuberIA MCP contract. A tool that reads the library extends that contract and must behave the same with the bundled snapshot and with the live server. A tool that works on the agent's own draft stays in this package.
3. **Define typed input and output.** Validate on entry, limit the size of results, and return errors that tell the model what to do next.
4. **Put the logic in plain Python.** The tool itself is a thin wrapper that the composition root connects.
5. **Write the description for the model.** Say what the tool returns, when to use it and which tool is its neighbour. There is no other routing, so a vague description sends requests to the wrong tool.
6. **Test it.** Cover a normal call, a refused input, an empty result, and library text that contains instructions. The agent must treat that text as data.
7. **Give it a limit** in `agent/limits.py`.
8. **Run the evals** before and after, and put both results in the pull request. Add requests for the new tool to `data/evals/routing.json` and `routing-held_out.json` before the first run.

**A lookup** gives its answer to `Ending` and returns one line to the model. Put the data in a type of `domain/answer.py` and draw it in `ui/answers.py`. The model never writes it again.

**A proposal** also needs all of this:

- Its targets come from `actions/addresses.py`, from the person's own message. A target that is not there refuses the whole proposal.
- It is refused after library text was read.
- The change itself is a method of `AccountActions`, called only by `actions/confirmations.py`. It uses `call_once`, never the read path that retries, and it has a way to read back what happened.
- The page says what will happen, what it costs and whether it can be undone.
- Tests with `FakeTuberia` (`tests/library/account_fakes.py`): a lost answer, a missing permission, a limit in the middle, a double click and a disconnected account.

Do not add a skill for a tool. A skill holds a method of several steps: see [decision 0012](docs/decisions/0012-one-agent-and-one-skill.md). No tool may approve a brief or make a change: only a person does that.

## Evals

Tests check the code. Evals check the agent and its parts. There are four, and [Evaluation](docs/evaluation.md) explains their data, checks and limits.

| Command | What it measures | Cost |
| --- | --- | --- |
| `uv run python -m tuberia_agent.evals retrieval --split tuning` | Whether search finds the right video and moment | Free, no key |
| `uv run python -m tuberia_agent.evals agent --label my-change` | Whether the agent does what 15 tasks ask | Calls paid models |
| `uv run python -m tuberia_agent.evals routing --mode demo --label my-routing` | Whether each request gets the right kind of answer | Calls paid models |
| `uv run python -m tuberia_agent.evals judge` | Whether the judge agrees with 31 labelled claims | Calls a paid model |

The paid ones need `OPENROUTER_API_KEY`, and their results vary between runs. They never run in CI. Results go to `var/evals/`, which Git ignores, and an existing file is never replaced.

Run the one that fits your change: `retrieval` for search or data, `agent` and `routing` for the prompt, the skill, a tool or the model, and `judge` for the judge or its question. [Evaluation](docs/evaluation.md) has the command for routing with an invented account. When you edit the prompt, the skill or a tool description, also change `PROMPT_VERSION` in `src/tuberia_agent/agent/prompt.py`. Use `--repeat 3` before you trust a difference, and compare two runs with:

```bash
uv run python -m tuberia_agent.evals compare var/evals/before.json var/evals/after.json
```

In the pull request, report:

- the commit, the model, the prompt version and the number of attempts;
- the results before and after, including what got worse;
- a trace of one failure, without keys or personal data.

Make choices on the `tuning` questions, and use the held-out ones only to report. Do not publish a number you did not measure. If you could not run the evals, say so in the pull request.

## Data

`data/` holds summaries written by TuberIA, with short attributed quotes, timestamps and links. The [license](LICENSE) does not cover it ([NOTICE](NOTICE.md)). Do not add transcripts, personal data or content you have no right to share.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `type(scope): message`, in the imperative. The scope is optional.

| Type | For |
| --- | --- |
| `feat` | Something a user can newly do |
| `fix` | A bug fix |
| `docs` | Documentation only |
| `test` | Tests only |
| `refactor` | Same behavior, better structure |
| `perf` | Same behavior, faster |
| `build` | Packaging and dependencies |
| `ci` | Workflows |
| `chore` | Anything else that does not touch the package |

Example: `fix(citations): reject a timestamp past the end of the video`

One commit, one change. Mark a breaking change with `!` after the type and explain it in the body.

## Pull requests

Create a branch from `main`, push it and open the pull request. The template asks for what changed, why, and how you checked it. Before you ask for a review:

- [ ] `make check` passes.
- [ ] New behavior has offline tests.
- [ ] The documentation and the `Unreleased` section of the [changelog](CHANGELOG.md) are up to date, if users will notice the change.
- [ ] The diff contains no keys, personal data or transcripts.
- [ ] You have read your own diff from start to end.

You may use AI tools. You are responsible for every line you submit: understand it, test it, and be ready to explain it in review.

Your contribution is published under the project's [MIT license](LICENSE).
