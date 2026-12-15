# 0010. The agent proposes a change, and a person confirms it outside the agent

Status: accepted, 14 December 2026. It follows the rule of [0005](0005-approval-outside-the-agent.md) and adds what [0008](0008-what-was-left-out.md) had left out.

## Context

People who connect their TuberIA want to follow a channel or ask for a new summary from the same box where they ask questions. Both spend credits or start something that does, and neither can be undone from here. The agent reads text written by strangers, and it can misread a request.

One option is a tool that makes the change after the agent pauses for permission. Another is that the agent can only describe the change, and something else makes it.

## Decision

The agent has two tools that **propose**: `propose_follow` and `propose_summary`. A proposal ends the run. Nothing in the agent holds an object that can change an account.

- **Code chooses the targets.** It reads the addresses in the person's own message before the run. A proposal can hold only those, and one address that is not there refuses the whole proposal.
- **No proposal after reading.** Once the model has seen text from the library, both tools refuse.
- **The person sees what will happen:** the request, each address in full, the cost, what follows from it, and that it can not be undone here.
- **Confirm goes to `actions/confirmations.py`**, not to the model. The desk belongs to one connection, and disconnecting closes it.
- The demo has no desk. There, and on the command line, the request gets an explanation.

## Consequences

- A sentence in a video, a title or a channel name can not choose what to follow or summarize. After the model has read a summary, it can not even ask the person to confirm something.
- No paused run has to be stored, and confirming uses no model.
- A channel needs its @handle, link or id. "Follow Veritasium" gets a request for the address. This is slower than guessing, and it never follows the wrong channel with the same name.
- "Do not follow @this" is not covered by code, because the address is in the message. The evaluation has one such case. Beyond that, the person has to read the card.
- A message that a person pastes from somewhere else counts as theirs.
- Asking for two things takes two requests. The page keeps the rest and puts it in the box.
- A person can still press Confirm without reading.
- Changes are off by default (`ACCOUNT_CHANGES`), and the app then only reads accounts. The live app turned them on before a test with the real service. Each change still waits for a person's Confirm.
