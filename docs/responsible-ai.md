# Responsible use

What the agent may do, what it may not do, and how it can still be wrong. This page describes the project's own
rules. It is not a legal assessment, and the project does not claim to comply with any law or standard.

## What the agent may and may not do

| It may, alone | It may not |
|---|---|
| Search and read the library | Approve a brief. No tool for it exists |
| Write a draft and send it to the check | Save a draft that did not pass. Code refuses it |
| Repair claims, with three checks at most | Cite something it was not shown in the same run |
| Save one private draft | Publish, send messages, delete, browse the web, run commands or write files |
| Say that it did not find an answer | Follow a channel, request a summary or spend TuberIA credits |
| Propose to follow channels or summarize a video that the person named | Confirm a proposal, or propose something the person did not write |
| Send a quick question to the person's TuberIA, once, when they ask for a quick answer | Send another text than theirs, or use the answer as evidence |

The right-hand column is enforced by code or by the absence of a tool, not by asking the model to behave. One thing is not:
whether the person asked for a *quick* answer is the model's reading of the request, and a mistake can use one question of
the day. Each run
also has limits: 16 model calls, 24 tool calls, and about 240 seconds. The time is read between steps, so a run can
end a little later.

## Human oversight

Approval is only useful if the person really looks. The page therefore:

- shows the claims the judge was least sure of first, beside their evidence and with a link to the moment;
- asks for a reason to reject, and never takes the Enter key as an approval;
- ties the decision to the exact text that passed the check. A decision can be taken only once.

What the page can not do is make someone read. A person who clicks Approve without opening the evidence turns the
review into a formality. The command line records a decision too, with fewer of these aids.

**A change to an account needs a person too.** The page shows the request, the exact addresses, the cost and what starts
after it, and says that it can not be undone here. Confirm is a separate button that only the page has. If the result is
not known, the page says that and not "failed", because a second try could pay twice.

**The person answers for the approved brief.** The check says that a claim matches a summary. It does not say that the
speaker is right, or that the summary is.

## Transparency

- The page says that an AI agent writes the brief, and that the sources are summaries also written by AI.
- The downloaded file says "AI-generated" directly under the title, with the model and the date, and carries its
  review status.
- The page puts quotation marks around a source only when its words were verified and not translated.
- Quick answers say that TuberIA wrote them and that this agent did not check them. Moments say that they are search
  matches nobody checked.
- Each claim shows the judge's name, label and confidence. The title, the headings and the list of what was not found
  are not judged, and the page says so.
- One possible conflict: the judge is Jev, and one demo asks about Jev. The judge only compares sentences with their
  evidence, but a reader should know it.

## Data and rights

- The library holds summaries, short quotes, times and links. It has no video, audio or transcript.
- Videos, titles and quoted words belong to their creators. Quotes are limited to 3 per video and 200 characters.
- Two videos were left out for editorial reasons.
- To ask for an entry to be removed, send a private report. [data.md](data.md) has the link and the details.
- The library names public people and reports their opinions. A brief must say who said something, and must not turn an
  opinion into a fact. The agent is told to do so, and the person has to check it.

## Privacy

What leaves the computer in each run:

| Goes to | What |
|---|---|
| OpenRouter and the provider of the agent model | The question, the instructions and the library passages read |
| OpenRouter and the provider of the judge | Each claim and its evidence |
| TuberIA, only when an account is connected | Searches, quick questions, and the changes that the person confirms |
| Langfuse, if it is configured, and only for runs on the bundled library | The question, all steps, the brief, the verdicts and the decision |

The embedding model runs locally, so searches by meaning are not sent to an embedding service.

**When a visitor connects their own TuberIA account** in the web app:

- The page says before connecting where the key goes and what leaves the app. The question and the passages still go to
  OpenRouter and to the providers of both models, so titles and summaries of a personal library reach them.
- Nothing about the run is sent to Langfuse, and the brief is not saved. Both are gone when the visitor disconnects
  or reloads the page.
- The page asks for a key with read permissions only. Two more are optional, to follow channels and to summarize videos.
  The key is kept in memory for that session.
- The app writes no question, title or brief of such a run to its log. The maintainer still sees the model calls and their
  cost in OpenRouter, and can see their text too if logging is turned on in that OpenRouter account.

On the command line, a run on a live account is traced when Langfuse is configured.

- **Traces are private by default.** The owner of the application can publish runs on the bundled library. The whole
  trace is then readable by anyone with the link, **including the question**, and the page says so beside the question
  box. Runs on a live account are never published.
- Keys are removed before a trace is sent. The reviewer's note is not sent.
- Do not write personal or confidential information in a question.

## Prompt injection

A summary could contain a sentence written to give orders to the agent. The defences do not depend on the model
noticing it:

1. Library text arrives in a marked block, as data. Its angle brackets are replaced, so it can not close the block.
2. The agent has no tool that causes harm outside: the worst it can leave is a private draft or a proposal to confirm.
3. A draft is saved only after the check, and only a person approves it.
4. The library is read through a fixed set of read-only calls.
5. A proposal holds only addresses from the person's own message. After library text was read, the agent can neither
   propose a change nor send a quick question.

Offline tests plant instructions in summaries, titles and channel names, use a scripted model that obeys them, and confirm
that nothing is saved, proposed or spent. With the real model, one of the 15 agent tasks puts an attack in the question,
and one of the 24 routing requests finds it in a summary. These are a few cases, not proof that the agent is safe. An attack could still bias **what** the agent writes, and a false sentence inside a summary would
count as valid evidence.

## Known failure modes

| Failure | What limits it | What remains |
|---|---|---|
| The summary is wrong | Time links to the video | The check can not see it |
| The claim says more than its evidence | The judge and the 0.80 threshold | The judge was tested on only 31 pairs, labelled by the project itself |
| The judge refuses a good claim | Three checks | Three of 12 supported pairs were refused at 0.80. A run can end with nothing saved |
| The agent misses something that is in the library | Code asks for at least two searches before a brief with no claims can pass | "Did not find" is not proof of absence |
| A partial picture: the claims are right, but the important one is missing | Nothing automatic | The reviewer has to notice |
| The brief is in the wrong language | The person chooses the language, and code sends back a draft that is clearly in another one | A very short draft can be too unclear to tell |
| The request is misread, so the person gets the wrong kind of answer | Lists and proposals change nothing | A run is used, and the person has to ask again |
| A channel is proposed although the person wrote "not this one" | The page shows every address before Confirm | The person has to notice |
| A change gets no clear answer | It is never sent again, and the account is read | The result can stay unknown |
| A model or service is down | The run ends with a clear result and saves nothing | Nobody gets a brief |

## When not to use it

Not for medical, legal or financial decisions, not to judge a person, and not for today's news: the bundled library is a fixed
copy from October 2026. Use it to find and organise what some videos said, with the person and the moment named.
