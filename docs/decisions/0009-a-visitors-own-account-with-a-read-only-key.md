# 0009. A visitor connects their own account with a read-only key

Status: accepted, 14 December 2026

## Context

The web app only offered the 12 bundled summaries. A person who uses TuberIA wants the agent to research the channels they follow. The app is public and has no user accounts, and TuberIA does not offer OAuth yet: its MCP server accepts an API key.

Two things must not happen: a visitor reaches the account of another one, or the account of the owner is lent to everybody.

## Decision

There are two ways in.

- **Demo.** The bundled summaries, opened with a code that the owner hands out. Without a code in the settings, the demo is closed.
- **Connected.** The visitor pastes a TuberIA key with two permissions, `channels:read` and `summaries:read`. The key lives in memory, inside the connection of that browser session, and nowhere else.

The MCP address comes only from the deployment settings. Runs on a connected account are not traced and their briefs are not written to disk. The `TUBERIA_API_KEY` of the settings works only on the command line: the web app ignores it.

When TuberIA offers OAuth, it should replace the pasted key. That changes how an account is opened (`connection.py`) and the form that asks for the key (`ui/connect.py`). The agent and the library client stay the same.

## Consequences

- A visitor has to trust this app with a key. A read-only key limits the harm: it can read the library, and it can not spend credits or change the account. The app can not tell if a key has more permissions than it asked for.
- A key is a long-lived secret that a person copies by hand. OAuth would avoid that, with access that expires and that the person can withdraw from TuberIA.
- Reloading the page forgets the key. That is also what happens when the browser loses its connection for a moment, so people on a phone may have to paste it again.
- A run still spends the model credit of the owner, so there are limits per session, per key and per day.
- Only a local server with the same contract has been used to test this. The real service has not.
