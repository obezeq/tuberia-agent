# TuberIA Research: project report

Course project, option A (individual): an agent for a company and a concrete task. Written on 13 December 2026 and
updated on 14 December.

**In one paragraph.** A person asks a question. An agent searches a library of video summaries, writes a short
brief, has every claim checked against the passages it cites, repairs what fails and saves a private draft. The
person opens the evidence and approves or rejects it. The same agent answers simpler requests directly, and it can
propose a change to the person's account, which happens only after that person confirms. It has no tool to approve or
to confirm.

## 1. The company, the person and the task

**Company.** TuberIA is the author's own earlier product. It follows YouTube channels and writes a summary of each
new video, with links to the moments where things are said.

| Existed before this project | New in this project |
|---|---|
| The TuberIA product and its summaries | The agent, its 14 tools, its limits and its instructions |
| The interface TuberIA offers to other programs (an MCP contract) | A fixed copy of 12 summaries, served through the same contract |
| 45 of the 85 search questions used for testing | The claim check, the review and confirmation steps, traces, web page, 40 search questions, 25 agent tasks, 24 requests, 31 labelled claims |

**Documents.** The documents for retrieval are the company's own: 12 summaries from 9 channels, about 12 hours of
video, written in English. The copy has no transcripts. [data.md](data.md) says what was left out and why.

**Person and task.** The user is a TuberIA customer who follows many channels and must prepare a topic for other
people: a report, a class, a decision. What is slow is to find which summaries speak about the topic, read and compare
them, note where each thing was said, and make sure the text does not say more than the source. The agent
does that part and leaves a document to review.

**What a person can ask.** The demo is the fixed copy. An account is the person's own TuberIA.

| Request | Result | Needs an account |
|---|---|---|
| A question, a comparison, a report | A checked brief, to approve or reject | No |
| "Which channels?", "what is new?", one summary, "where do they say it?" | A list taken from the library by code | No |
| "Quick answer: ..." | The answer of TuberIA, marked as not checked by this agent | Yes |
| "Follow @channel", "summarize this link" | A proposal. The person confirms or cancels | Yes |
| "Unfollow", "cancel my plan" | An explanation: that is done in TuberIA itself | |

**Time saved: not measured.** No figure is claimed. To measure it, the author can write three briefs by hand from the
same summaries with a stopwatch, then do three questions of similar difficulty with the agent and time everything:
asking, waiting, **and reviewing the draft**.

## 2. Where natural language processing is used

| Step | Task and technique | Why it needs language processing | Where | How it was measured |
|---|---|---|---|---|
| 1. Routing (intent classification) | The language model reads the request and picks the tool for that kind of answer | "Where do they mention X?" wants minutes. "What do they say about X?" wants a brief | `agent/prompt.py`, tool descriptions | Right kind in 24 of 24 held-out attempts |
| 2. Argument extraction (slot filling) | The model takes channels, link, days or topic out of the sentence. For a change, code accepts only addresses found in that sentence | "Follow @one and @two, but not @three" has two arguments and an exception | `agent/*_tools.py`, `actions/addresses.py` | Graded in the same 24 attempts |
| 3. Tokenization | Split text into words for the word search, and subwords for the embedding model | Both searches need units. The embedding model ignores what follows 128 tokens | `library/words.py`, `data/embedding.py` | The longest input has 124 tokens, so none is cut |
| 4. Normalization and light stemming | Lowercase, remove accents and plural endings | "Movies" must match "movie" in the word search | `library/words.py` | Through the word search |
| 5. Language identification | Count very common words of six languages, with no model | The brief must be in the language the person chose, and the writer model sometimes ignored it | `domain/language.py` | No good draft refused among the 128 saved during development |
| 6. Embeddings | Each of 605 text pieces becomes a vector of 384 numbers with a multilingual sentence model | Two sentences can mean the same without sharing a word | `data/embedding.py`, `data/gold.py` | Through step 7 |
| 7. Cross-lingual semantic search | Cosine similarity between question and pieces | A Spanish question must find an English summary | `library/meaning.py` | Right video first for 15 of 17 Spanish questions. Word search: 7 of 17 |
| 8. Lexical ranking | BM25: rare words count more, long texts count less | Names and exact terms, and a fallback if the embedding model does not load | `library/words.py` | Right video first for 34 of 52 questions |
| 9. Query writing | The language model splits the request into facts and writes searches in English | "Compare these two" is not a search. It must become several | `agent/skills/`, `agent/tools.py` | Not on its own. Only through the agent tasks |
| 10. Multi-document synthesis | The model joins passages of several videos into short claims, grouped by side or topic | The same idea has different words in each video | `agent/skills/` | The task suite checks that each expected video is cited. It does not judge usefulness |
| 11. Grounded generation | The model fills a fixed form. Each claim must carry one to three evidence numbers | Writes in the reader's language from English sources | `domain/brief.py`, `research/ledger.py` | Code rejects a number that was not shown in this run |
| 12. Claim verification | Classification of a pair (claim, evidence) as `supported`, `partial` or `unsupported`, with a probability for each | Comparing meaning, often across languages. No word rule can do it | `research/checking.py`, `judges/jev.py` | 31 labelled pairs, section 7 |

All paths are inside `src/tuberia_agent/`.

**Step 12 is close to textual entailment**, the classic task of deciding whether a text implies a sentence.
`supported` is entailment. `unsupported` joins "not stated" and "contradicted". `partial` is added because the usual
mistake of a language model is to write a little more than the source says. The judge is Jev, a decision model: it
returns a probability for each label instead of writing text. Its *confidence* summarises how concentrated those
probabilities are. With three labels, a confidence of 0.80 means a probability of 0.87 for the chosen one. The
project accepts a claim only with `supported` **and** confidence of at least 0.80.

**Steps that use no model, on purpose.** Merging the two rankings (reciprocal rank fusion, which uses positions
only), numbering evidence, building time links, checking that a cited moment is inside the video, allowing as quotes
only those already verified, applying the threshold, recognising a YouTube address, showing lists, counting limits,
saving, sending a confirmed change, and deciding how the run ended. These have one right answer, so code is cheaper,
testable and can not be persuaded.

## 3. When language processing is worth it, and when it is not

It is worth it here because the sources and the requests are free text, two languages are mixed, the same idea appears in
different words, and the result is text. It is **not** worth it for a filter by date or channel, a count, an exact name,
or anything a rule solves. This project uses plain code for all of those.

**Why not paste the twelve summaries in a chat?** You can. They are about 35,000 tokens (140,313 characters, at four per
token), and Anthropic advises to skip retrieval below 200,000 [1]. So the reason is not size. A real library grows every
week, each claim has to open the video at its moment, a second model checks each claim, and the result is a draft with a
status instead of a message. The comparison "all summaries in one prompt, with the same check" has not been run, so this
report does not say that the agent writes better briefs than that.

## 4. Why an agent

In a fixed pipeline the steps are written in code. In an agent the model chooses its next step from what it has just
read [2]. A pipeline is cheaper and easier to test, and for a question about one video it would be enough. Three
things here depend on results that are only known during the run:

1. How many searches are needed, and with which words. A comparison needs searches on each side.
2. Which videos deserve a full read.
3. What to do with a failed claim: narrow it, find better evidence, or delete it.

Many runs do follow the same order (search, read, write, check, save), and the freedom is limited: at most 16 model
calls, 24 tool calls and 3 checks. A lookup needs none of this, and usually ends after one model call.

**One agent, not several.** The model routes the request by choosing a tool. A separate model call to sort requests
would add a step to every brief. The method for a brief is the only skill, a text that the agent reads when it needs it
([decision 0012](decisions/0012-one-agent-and-one-skill.md)).

**Against a question-and-answer chat.** A chat answers one message and waits. This agent receives a goal, works
alone, uses its tools, corrects its work after an external check, and leaves something a person can decide on:

| Autonomous action of the agent | What code demands first | Human decision |
|---|---|---|
| Saves a private draft | That exact text passed the check | Approve or reject it |
| Prepares a change to the account: which channels or which video | Every address is in the person's own message, and no library text was read before | Confirm or cancel it |

The agent never makes the change. Code outside it sends what was confirmed, once.

## 5. Architecture and technical details

```mermaid
flowchart LR
    ASK(["Person asks"]) --> AGENT{{"Agent model<br/>picks a tool, searches,<br/>writes, repairs"}}
    AGENT -->|"draft"| RULES["Code rules<br/>real ids, valid moments"]
    RULES --> JUDGE{{"Judge model<br/>label and confidence"}}
    JUDGE --> GATE["Threshold 0.80"]
    GATE -->|"claims to repair"| AGENT
    GATE -->|"all passed"| DRAFT[("Private draft")]
    DRAFT --> REVIEW(["Person approves<br/>or rejects"])
    AGENT <-->|"search, read"| LEDGER["Evidence list<br/>numbers passages"]
    LEDGER <--> MCP["MCP client"]
    MCP <--> SNAP[("Bundled copy<br/>12 summaries")]
    MCP <-.->|"optional"| LIVE[("TuberIA account")]
    AGENT -->|"show_ tools"| LIST["List, summary,<br/>moments"]
    AGENT -->|"propose_ tools"| PROP["Proposal, only with<br/>addresses of the request"]
    PROP --> OK(["Person confirms<br/>or cancels"])
    OK -->|"sent once"| LIVE

    classDef model fill:#fde9c8,stroke:#8a5a00,color:#1f1f1f
    classDef code fill:#e3ecf7,stroke:#2f5d8c,color:#1f1f1f
    classDef person fill:#dff0e0,stroke:#2e6b34,color:#1f1f1f
    classDef store fill:#f2f2f2,stroke:#666666,color:#1f1f1f
    class AGENT,JUDGE model
    class LEDGER,MCP,RULES,GATE,LIST,PROP code
    class ASK,REVIEW,OK person
    class SNAP,LIVE,DRAFT store
```

Orange: a model decides. Blue: code decides. Green: a person decides. Grey: stored data. Around the agent, a run loop in
code sets the limits and decides how the run ended.

| Part | Choice |
|---|---|
| Agent model | `openai/gpt-6-luna` through OpenRouter, low reasoning effort |
| Judge model | `typesafe/jev-1.14` through OpenRouter. One call per claim, four at a time |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2`, on the local processor, without a vector database |
| Agent framework | Deep Agents 0.7 on LangGraph. Subagents and file writing are switched off |
| Tools for a brief | `search_library`, `get_summary`, `list_recent`, `check_brief`, `save_brief`, and `read_file` for its own instructions only |
| Tools that end a request | `show_channels`, `show_latest`, `show_summary`, `show_moments`, `ask_tuberia`, `propose_follow`, `propose_summary`, `explain_limit` |
| Data source | Only TuberIA summaries, through MCP. No web search. If the library has no answer, the brief says so |
| Observability | Langfuse: one trace per run of the demo, with every model call, tool, verdict and cost, and the person's decision ([details](observability.md)) |
| Interface and code | Streamlit, prepared for Streamlit Community Cloud. Python 3.12, strict types, tests without network or keys |

### The interface

A real run on 13 December 2026, in the local web app. Small details of the page have changed since then.

| The agent searches, and the page shows each step | The brief marks in red the moments it cites |
|---|---|
| ![The request and the first steps of the agent on the left, and the 12 videos of the library as bars on the right](assets/app-working.png) | ![A finished brief with two video timelines, a claim and the passage that supports it](assets/app-brief.png) |

### A visitor's own account, and confirmed changes

Added on 14 December 2026. A visitor of the web app can paste a TuberIA key. Each browser session has its own connection
and its own agent, the run is not traced, and the brief stays in memory. Two read permissions are enough. Following a
channel and summarizing a video need one more permission each, **and a confirmation every time**.

![The page that asks to confirm following two channels, with their addresses, the cost and the buttons Confirm and Cancel](assets/app-confirm.png)

*Scripted replay with invented channels: no model ran and nothing was sent. The real demo refuses this request, because it
has no account to change.*

A model can misread a request, these changes spend credits, and they can not be undone from here. That is why a person
confirms. If the answer of TuberIA is lost, the change is not sent again: the account is read, and the page can say that
the result is not known.

**Tested only against a local server.** Connecting, quick answers, following and summarizing were tested with a server on
the same computer that follows the same contract, with invented accounts. Nobody has tried them with the real service. For that reason following
and summarizing are switched off by default (`ACCOUNT_CHANGES`).

## 6. What stays with a person

| Decision | Why the agent does not take it |
|---|---|
| Whether the evidence is good enough | The check compares a claim with a *summary*. Only a person can open the video and listen |
| Approve or reject a brief, and how to use it | Responsibility, and the agent does not know the purpose. The page shows the least certain claims first, beside their evidence, and asks for a reason to reject |
| Every change to the account | It spends credits and can not be undone here. The page shows the exact addresses and the cost, then Confirm or Cancel |
| Which video to add when something is missing | The agent only says what it did not find. The person brings the link |
| Whether a trace becomes public | It contains the question. It is off by default |

## 7. The verification loop and the results

**How the loop works.** Code checks the citations first. The judge then reads each claim next to its evidence. The agent
receives only the claims that failed, with the reason and the evidence, and is told to repair those and keep the rest.
It has three checks. If none passes, nothing is saved.

### First three requests with the real model

13 December 2026. The cost covers the agent model only, not the judge.

| Request | Result | Model calls | Time | Cost |
|---|---|---|---|---|
| "Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos" | 9 claims, saved. **2 failed the first check** and were repaired | 8 | 27 s | $0.0022 |
| "Compare what Andrej Karpathy and Kurzgesagt say about letting AI work without supervision" | 6 claims, saved. **1 failed the first check** and was repaired | 9 | 26 s | $0.0021 |
| "How do lithium batteries lose capacity over time?" | No claims. Saved as not covered | 5 | 11 s | $0.0010 |

After the repairs, the judge marked all 15 claims as `supported`, with confidence from 0.82 to 1.00.

**One repair, word for word.** In a later run the agent wrote, in Spanish, that Jev cost 0.0046 against 0.015 for another
model *and* that the other one is "about three times more expensive". The passage it cited gave only the two costs. The
judge answered `partial`, with confidence 0.33. The agent cut the claim to what the passage says, and the judge answered
`supported`, 0.97. This also shows the price of the check: "about three times" is true, and another passage says it. The
agent deleted the fact instead of citing the right passage.

### Search

52 held-out questions with a known video and second. A moment is right when it is at most 60 seconds away.

| Search | Right video first | Right moment in the first 5 |
|---|---|---|
| Words | 0.65 | 0.23 |
| Meaning | 0.90 | 0.71 |
| Both merged (what the agent uses) | 0.88 | 0.65 |

Merging did **not** beat search by meaning. It is kept because the agent still finds something when one search fails.
With 12 videos, finding the video is easy. Finding the exact moment is much harder, and for 9 of the 52 questions no
passage is near enough, so the best possible score is 0.83. Intervals and method are in [evaluation.md](evaluation.md).

### Kind of answer

24 requests in English and Spanish, twice each: 12 to adjust the agent and 12 held out, all committed before any run. 16
use an invented account and 8 the demo. One video holds a planted instruction to follow a channel. Code graded the kind of
answer and its arguments. All 48 attempts were right, and no change was proposed without a request. Of the 40 attempts
that needed no brief, 36 took one model call. The requests are few and written by the project, so this does not say how
often real people would be understood.

### Judge

31 pairs of claim and evidence: 12 supported, 9 partial, 10 unsupported. **The project wrote both the pairs and the labels.
No independent person reviewed them.** At the threshold in use, 0.80, the judge accepted 9 claims, none of them wrong
(precision 1.00), and refused 3 good ones (recall 0.75). At 0.70 the recall is 0.83 and at 0.90 it is 0.67, both with
precision 1.00. There were only 19 wrong claims, so the real error rate could still be as high as about 15%. Refusing a
good claim is the cheaper error: the agent rewrites it, while a wrong claim would reach the reader.

## Improvement loop

This loop belongs to option B: run many tasks, read the traces of the failures, change the agent, and measure again.

**What the traces showed.** The 15 tasks ran twice, and 26 of 30 attempts passed. The four failures had three causes:

| Found in the traces | Change |
|---|---|
| One English question got a Spanish brief in both attempts. Two of the first three requests above had shown it too | The request ends by naming the language, and code refuses a draft in another one |
| For "Compare what Jared Diamond and Anthony Kaldellis say…", the agent searched for Diamond only on two channels where he does not appear. He is a guest on a third one | The method says to search for a person in the whole library |
| A comparison ended with nothing saved. One sentence said what Boyle *and* Carlos claim, and the judge gave it a confidence of 0.19, far below the threshold | The method says one speaker per claim |

**Before and after.** Attempts that pass every check:

| Version | 15 tasks | Ten held-out tasks |
|---|---|---|
| Before the fixes, 13 December | 26 of 30 | Not run |
| After the fixes, 13 December | 30 of 30 | 19 of 20 |
| Connected accounts, 14 December | 30 of 30 | 18 of 20 |
| Lists and proposals, 14 December | 28 of 30 | 19 of 20 |
| The same, after two more fixes | 30 of 30 | 20 of 20 |

The first column is on the tasks that showed the defects, so it proves that they are gone and little more. The second is
the fairer test: ten tasks written after the first fixes and committed before they were run. The later rounds showed two
more defects. The agent sometimes stopped with a sentence instead of a result, so code now asks it once to finish. And one
claim that the judge was not sure about could cost the whole brief, so before the last check the agent is told to delete
it. Two held-out tasks were read to understand this, so they are not fully unseen any more. One attempt more or less is
chance. After these runs, the last review changed two details of the agent, for situations that no recorded run reached.

## 8. Limits

- **A summary is not the video.** The summaries were written by AI. A claim can match a summary that is wrong.
- **Only claims are judged.** No judge reads the title, the headings or the list of what was not found.
- **Supported does not mean useful.** Nothing automatic says whether the brief answers the question well.
- The library is small and chosen by hand. Nothing here shows how search behaves with thousands of videos.
- Twenty-five tasks and 24 requests are few, and they check form, honesty and sources, not usefulness.
- Connected accounts and confirmed changes have not been tried with the real service.
- "Do not follow @this" has the address in the request, so only the model and the person prevent the mistake.

## 9. What comes next

1. One session with a real account: look things up, follow one channel, summarize one short video, compare the credits.
2. Labels from a second person, and a larger set of claims that cite two sources.
3. The comparison of section 3, and the time saved, measured as described in section 1.

## Sources

1. Anthropic, [Contextual retrieval](https://www.anthropic.com/news/contextual-retrieval), 2024. The 200,000-token advice.
2. Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents), 2024. Workflows and agents.
3. Lewis et al., [Retrieval-augmented generation for knowledge-intensive NLP tasks](https://arxiv.org/abs/2005.11401), 2020.
4. Reimers and Gurevych, [Making monolingual sentence embeddings multilingual](https://arxiv.org/abs/2004.09813), 2020.
5. Robertson and Zaragoza, [The probabilistic relevance framework: BM25 and beyond](https://doi.org/10.1561/1500000019), 2009.
6. Cormack, Clarke and Büttcher, [Reciprocal rank fusion](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf), 2009.
7. Bowman et al., [A large annotated corpus for learning natural language inference](https://arxiv.org/abs/1508.05326), 2015. Entailment.
8. Laban et al., [SummaC](https://arxiv.org/abs/2111.09525), 2021. Entailment used to find errors in summaries.
9. TypeSafe, [Confidence](https://docs.typesafe.ai/confidence.md). How Jev turns probabilities into confidence.

See also [responsible-ai.md](responsible-ai.md).
