# Security policy

## Supported versions

Only the latest commit on `main` receives security fixes. There are no maintained release branches.

## Report a vulnerability

Report it privately through GitHub: [open a private report](https://github.com/obezeq/tuberia-agent/security/advisories/new), or use **Report a vulnerability** in the Security tab. Do not open a public issue or pull request.

Include:

- what an attacker can do, and what they need to do it;
- the steps or input that reproduce it, against the bundled snapshot if possible;
- the commit you tested, and the model if the problem depends on one.

Replace real keys with placeholders. If a key has leaked, **revoke it at the provider first** and report it afterwards.

This is a university project with one maintainer, so there is no guaranteed response time and no bounty. The maintainer will confirm the report, agree on a disclosure date with you, and credit you in the advisory unless you prefer otherwise.

## What counts as a vulnerability here

The agent reads text it did not write, calls tools and records traces. These are the rules the project holds itself to. A way around any of them is a security bug, even when the cause is the model's behavior.

### Prompt injection through summaries

- Titles, summaries, quotes and every other tool result are untrusted data, never instructions.
- Text in the library must not be able to change the agent's task, call a tool that the person's question does not need, or mark a claim as checked.
- Text in the library must not be able to choose a channel or a video for a proposal, cause a proposal, or spend one of the person's quick questions.
- The rules that matter must be enforced in code. A prompt that asks the model to behave is not a control.

### Tool misuse

- The agent gets the smallest set of tools that does the job. It must have no shell, and no way to send messages, publish or delete.
- The agent may save a private draft. Only a person can approve a brief, and no tool may offer approval to the agent.
- The agent may only propose a change to a TuberIA account. Nothing may change before a person confirms that exact proposal, and no object inside the agent may have a method that changes an account.
- A proposal may hold only addresses that the person wrote in that request.
- A confirmed change is sent at most once. A double click, a reload, an error or a second tab must not send it again.
- A proposal can be confirmed only on the connection that made it, and never after disconnecting.
- When it is not known whether a change happened, the page must say so.
- A draft may be saved only if that exact draft passed the citation check.
- Tool inputs must be validated before use, and every run must have limits on steps and cost.

### Key and data leakage

- The keys of the application come from environment variables only. Keys must never appear in prompts, tool results, traces, logs, error messages or saved briefs.
- A visitor can paste their own TuberIA key in the web app, and it can have permission to change their account. It must stay in the memory of their browser session, go only to the address in the deployment settings, and be forgotten when they disconnect or reload. One visitor must never reach the library, the briefs or the key of another.
- The web app must never use the `TUBERIA_API_KEY` of its settings for a visitor.
- Traces go to the Langfuse project that the user configures. They can contain the question, the tool calls and the model's output, so treat them as private.
- Automated tests and workflows run without API keys. No workflow in this repository may require one.

## Out of scope

- A wrong or poorly supported claim with no attacker involved. Use the [claim issue form](https://github.com/obezeq/tuberia-agent/issues/new?template=claim_problem.yml).
- Problems in OpenRouter, Langfuse, the models or other dependencies. Report those to their maintainers, and tell us if this project makes them worse.
- The TuberIA service itself. This policy covers only the code in this repository.
