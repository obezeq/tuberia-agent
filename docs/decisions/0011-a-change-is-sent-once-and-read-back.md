# 0011. A change is sent once and read back

Status: accepted, 14 December 2026

## Context

The library client repeats a read when the network fails, up to 2 times. With a change that is wrong: the answer can get lost after TuberIA did the work. In a trial before the build, one lost answer made the retry logic for reads send the same change 3 times.

A browser adds more ways to repeat something: a double click, a reload, a second tab, a connection that comes back.

## Decision

Changes and quick answers have their own path in the client, `call_once`, which never retries. The desk keeps what it knows about each proposal:

- The id of a proposal is a hash of its content and of its run. It is sent at most once. A second click gets the results of the first.
- A target counts as **unknown** from the moment it is sent until there is a clear answer.
- An error that proves nothing changed, such as a missing permission or a plan limit, is shown as a refusal. If the next channel would meet the same error, it is not sent.
- After any other error the account is **read**, once, to see whether the change is there. If that does not settle it, the result stays unknown and the page says to look in TuberIA. It is never called a failure.
- A summary that takes long is read again after 15, 30, 60 and then 120 seconds, and is never requested again.

## Consequences

- A network problem can leave a change undone, and the person has to ask again. That is better than paying twice.
- Every channel has its own result, so "1 of 3 followed" is a normal ending.
- Old `/c/` and `/user/` links can not be looked up in the list of followed channels. If their answer is lost, the result is unknown.
- The state is in memory. If the connection ends while a summary is being made, the page can not check later.
- All of this was tested against a local server that loses answers on purpose. The real service may fail in ways that the tests do not have.
