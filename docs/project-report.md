# TuberIA Research: project report

Course project, option A (individual): an agent for a company and a concrete task. Written on 13 December 2026 and
updated on 15 December.

**In one paragraph.** Someone who follows many YouTube channels has to prepare a topic for other people. They ask this
agent. It searches the company's library of video summaries, reads the ones it needs and writes a short brief in which
every claim cites the moment of a video. A second model checks each claim against its evidence, and the agent repairs what
fails. **Without being asked at each step, it then saves the checked draft as a file. That is its autonomous action.** A
person opens the evidence and approves or rejects the draft. The agent has no tool to approve it.

**Links:** [the app](https://tuberia-research.streamlit.app) (the demo opens with the access code given in the hand-in), [repository](https://github.com/obezeq/tuberia-agent), and public traces of
[a comparison](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/bb14a489f5737d8e047527ca37c5ae90), [a report in Spanish](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/76d53173edfbca7e52a9904e39e2e389) and [a search for moments](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/94671851bacdb967b7e3b833843d68dd).

| The assignment asks for | Where it is |
|---|---|
| A company and a task that saves time | Section 1 |
| Search in company documents (retrieval-augmented generation, RAG [3]) | Sections 2 and 5 |
| An autonomous action | `save_brief` writes the checked draft to `var/briefs/`. Sections 4 and 5 |
| Traces in an observability platform | Langfuse. Sections 5 and 7 |
| Use of natural language processing (NLP), and why it is useful here | Sections 2 and 3 |
| Architecture diagram and technical details | Section 5 |
| Decisions that stay with a person | Section 6 |
| An interface | Section 5 |

## 1. The company, the person and the task

**Company.** TuberIA is the author's own earlier product. It follows YouTube channels and writes a summary of each
new video, with links to the moments where things are said.

| Existed before this project | New in this project |
|---|---|
| The TuberIA product and its summaries | The agent, its 14 tools, its limits and its instructions |
| The interface TuberIA offers to other programs (a Model Context Protocol, or MCP, contract) | A fixed copy of 12 summaries, served through the same contract |
| 45 of the 85 search questions used for testing | The claim check, the review and confirmation steps, traces, web page, 40 search questions, 25 agent tasks, 24 requests, 31 labelled claims |

**The task, and who saves time.** Take a customer of TuberIA who writes a weekly note for their team. On Monday they must
explain what several people say about letting AI agents work without supervision. The library holds about 12 hours of video.

| Without the agent | With the agent |
|---|---|
| Guess which videos speak about it and open each summary | The agent searches by meaning, also when the words or the language differ |
| Read them, take notes, and write down where each thing was said | It reads the relevant ones, and every claim arrives with its link to the second |
| Compare the positions and write the text | It writes a draft with the positions side by side |
| Go back to check that the text does not say more than the source | Each claim was already checked against its evidence |
| Decide | **The person reads the draft, opens the doubtful moments, and approves or rejects** |

Searching, reading, writing and checking text is the slow part, and the agent usually does it in 10 to 30 seconds,
and sometimes in a minute. Deciding stays with the person. The total time saved, review included, has not been measured.

**Why these are company documents.** The summaries *are* TuberIA's product: the company writes and stores them,
and access to them is what its plans offer. They are its knowledge base, as manuals or support tickets are for another
company, and its customers are the users of this agent. The bundled copy has 12 of them, from 9 channels, in English. They
come from the set that TuberIA used to evaluate its summaries, so the topics are mixed. There are no transcripts ([Data](data.md)). The same design would work for any
company with recorded meetings, training or support calls.

**What a person can ask.** The demo is the fixed copy. An account is the person's own TuberIA.

| Request | Result | Needs an account |
|---|---|---|
| A question, a comparison, a report | A checked brief, to approve or reject | No |
| "Which channels?", "what is new?", one summary, "where do they say it?" | A list taken from the library by code | No |
| "Quick answer: ..." | The answer of TuberIA, marked as not checked by this agent | Yes |
| "Follow @channel", "summarize this link" | A proposal. The person confirms or cancels | Yes |
| "Unfollow", "cancel my plan" | An explanation: that is done in TuberIA itself | Not possible here, with or without an account |

## 2. Where natural language processing is used

Natural language processing (NLP) is the set of techniques that let a computer work with human language: **understanding** it
(classify, extract, search, compare meanings) and **generating** it (write, summarise, translate). It is hard because one idea
has many wordings, the same words can mean different things, and what is meant depends on the context.

This agent uses three generations of it. Steps 3, 4, 5 and 8 are classic methods that count words. Steps 6 and 7 turn text
into vectors with a neural network. Steps 1, 2 and 9 to 12 use a language model or a decision model.

| Step | Task and technique | Why it needs language processing | Where | How it was measured |
|---|---|---|---|---|
| 1. Routing (intent classification) | The language model reads the request and picks the tool for that kind of answer | "Where do they mention X?" wants minutes. "What do they say about X?" wants a brief | `agent/prompt.py`, tool descriptions | Right kind in 24 of 24 held-out attempts |
| 2. Argument extraction (slot filling) | The model takes channels, link, days or topic out of the sentence. For a change, code accepts only addresses found in that sentence | "Follow @one and @two, but not @three" has two arguments and an exception | `agent/*_tools.py`, `actions/addresses.py` | Graded in the same 24 attempts |
| 3. Tokenization | Split text into words for the word search, and subwords for the embedding model | Both searches need units. The embedding model ignores what follows 128 tokens | `library/words.py`, `data/embedding.py` | The longest input has 124 tokens, so none is cut |
| 4. Normalization and light stemming | Lowercase, remove accents and plural endings | "Movies" must match "movie" in the word search | `library/words.py` | Through the word search |
| 5. Language identification | Count very common words of six languages, with no model | The brief must be in the language the person chose, and the writer model sometimes ignored it | `domain/language.py` | The brief was in the right language in all 50 final attempts of the agent tasks |
| 6. Embeddings | Each of 605 text pieces becomes a vector of 384 numbers with a multilingual sentence model [4] | Two sentences can mean the same without sharing a word | `data/embedding.py`, `data/gold.py` | Through step 7 |
| 7. Cross-lingual semantic search | Cosine similarity between question and pieces | A Spanish question must find an English summary | `library/meaning.py` | Right video first for 15 of 17 Spanish questions. Word search: 7 of 17 |
| 8. Lexical ranking | BM25 [5]: rare words count more, long texts count less | Names and exact terms, and a fallback if the embedding model does not load | `library/words.py` | Right video first for 34 of 52 questions |
| 9. Query writing | The language model splits the request into facts and writes searches in English | "Compare these two" is not a search. It must become several | `agent/skills/`, `agent/tools.py` | Not on its own. Only through the agent tasks |
| 10. Multi-document synthesis | The model joins passages of several videos into short claims, grouped by side or topic | The same idea has different words in each video | `agent/skills/` | The task suite checks that each expected video is cited. It does not judge usefulness |
| 11. Grounded generation | The model fills a fixed form. Each claim must carry one to three evidence numbers | Writes in the reader's language from English sources | `domain/brief.py`, `research/ledger.py` | Code rejects a number that was not shown in this run |
| 12. Claim verification | Classification of a pair (claim, evidence) as `supported`, `partial` or `unsupported`, with a probability for each | Comparing meaning, often across languages. No word rule can do it | `research/checking.py`, `judges/jev.py` | 31 labelled pairs, section 7 |

All paths are inside `src/tuberia_agent/`.

**Step 12 is close to textual entailment** [7], the classic task of deciding whether a text implies a sentence, which is also
used to find errors in summaries [8].
`supported` is entailment. `unsupported` joins "not stated" and "contradicted". `partial` is added because the usual
mistake of a language model is to write a little more than the source says. The judge is Jev, a decision model: it
returns a probability for each label instead of writing text. Its *confidence* summarises how concentrated those
probabilities are [9]. The project accepts a claim only with `supported` **and** confidence of at least 0.80.

**Steps that use no model, on purpose:**

- merging the two rankings by position (reciprocal rank fusion [6]), numbering the evidence and building the time links;
- checking that a citation exists, that its moment is inside the video, and that a quote was verified;
- applying the threshold, counting limits, saving, and deciding how the run ended;
- recognising a YouTube address, showing lists, and sending a change that a person confirmed.

Each of these has one right answer. Code is cheaper, can be tested and can not be persuaded.

## 3. Why it is useful here, and when it is not

**The task is made of language from end to end.** The request is free text. The sources are free text in a language that may
not be the reader's. The same idea appears in different words in each video. The result is a text, and the check compares
meanings. Rules and filters can not do any of that: on our questions in Spanish, search by words found the right video first
in 7 of 17 cases, and search by meaning in 15 of 17.

**Why search instead of one long prompt.** A customer's library grows every week, each claim must open the video at its
moment, and the result is a checked draft with a status instead of a message. For these 12 summaries alone, size is not a
reason: they are about 35,000 tokens and would fit in one prompt [1]. That alternative has not been compared.

**When language processing is not worth it:** filtering by date or channel, counting, finding an exact name, or anything
with one right answer. This project uses plain code for all of those.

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
would add a step to every brief. The method for a brief is the only skill, `research-brief`, a text that the agent reads when it needs it
([decision 0012](decisions/0012-one-agent-and-one-skill.md)).

**Against a question-and-answer chat.** A chat answers one message and waits. This agent receives a goal, works
alone, uses its tools, corrects its work after an external check, and leaves something a person can decide on:

| Autonomous action of the agent | What code demands first | Human decision |
|---|---|---|
| **`save_brief`: writes the draft to a file**, `var/briefs/<id>.json` | That exact text passed the check | Approve or reject it |
| Prepares a change to the account: which channels or which video | Every address is in the person's own message, and no library text was read before | Confirm or cancel it |

The agent never makes the change. Code outside it sends what was confirmed, once.

## 5. Architecture and technical details

```mermaid
flowchart LR
    accTitle: Architecture of the agent, and who decides each step
    accDescr: A person asks. The agent model picks a tool, and searches and reads through the evidence list and the MCP client, which reaches the bundled copy of 12 summaries or, optionally, a TuberIA account. A draft goes to the code rules, then to the judge model, then to the 0.80 threshold. Claims to repair go back to the agent. When all pass, the draft is saved as a file, and a person approves or rejects it. The show_ tools return a list, a summary or moments. The propose_ tools make a proposal with addresses from the request only. A person confirms or cancels it, and a confirmed change is sent once to the account. Every agent step, the judge and the person's decision go to Langfuse traces.
    ASK(["Person asks"]) --> AGENT{{"Agent model<br/>picks a tool, searches,<br/>writes, repairs"}}
    AGENT -->|"draft"| RULES["Code rules<br/>real ids, valid moments"]
    RULES --> JUDGE{{"Judge model<br/>label and confidence"}}
    JUDGE --> GATE["Threshold 0.80"]
    GATE -->|"claims to repair"| AGENT
    GATE -->|"all passed"| DRAFT[("Draft saved<br/>as a file")]
    DRAFT --> REVIEW(["Person approves<br/>or rejects"])
    AGENT <-->|"search, read"| LEDGER["Evidence list<br/>numbers passages"]
    LEDGER <--> MCP["MCP client"]
    MCP <--> SNAP[("Bundled copy<br/>12 summaries")]
    MCP <-.->|"optional"| LIVE[("TuberIA account")]
    AGENT -->|"show_ tools"| LIST["List, summary,<br/>moments"]
    AGENT -->|"propose_ tools"| PROP["Proposal, only with<br/>addresses of the request"]
    PROP --> OK(["Person confirms<br/>or cancels"])
    OK -->|"sent once"| LIVE
    AGENT -.->|"every step"| TRACE[("Langfuse<br/>traces")]
    JUDGE -.-> TRACE
    REVIEW -.->|"decision"| TRACE

    classDef model fill:#fde9c8,stroke:#8a5a00,color:#1f1f1f
    classDef code fill:#e3ecf7,stroke:#2f5d8c,color:#1f1f1f
    classDef person fill:#dff0e0,stroke:#2e6b34,color:#1f1f1f
    classDef store fill:#f2f2f2,stroke:#666666,color:#1f1f1f
    class AGENT,JUDGE model
    class LEDGER,MCP,RULES,GATE,LIST,PROP code
    class ASK,REVIEW,OK person
    class SNAP,LIVE,DRAFT,TRACE store
```

Hexagons, in orange: a model decides. Rectangles, in blue: code decides. Rounded ends, in green: a person decides. Cylinders, in grey: stored data. Around the agent, a run loop in
code sets the limits and decides how the run ended.

| Part | Choice |
|---|---|
| Agent model | `openai/gpt-6-luna` through OpenRouter, low reasoning effort |
| Judge model | `typesafe/jev-1.14` through OpenRouter. One call per claim, four at a time |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2`, on the local processor, without a vector database |
| Agent framework | Deep Agents 0.7 on LangGraph. Its subagents and general file tools are switched off: only `save_brief` writes |
| Tools for a brief | `search_library`, `get_summary`, `list_recent`, `check_brief`, `save_brief`, and `read_file` for its own instructions only |
| Tools that end a request | `show_channels`, `show_latest`, `show_summary`, `show_moments`, `ask_tuberia`, `propose_follow`, `propose_summary`, `explain_limit` |
| Data source | Only TuberIA summaries, through MCP. No web search. If the library has no answer, the brief says so |
| Observability | Langfuse, when its keys are set: one trace per run of the demo, with every model call, tool, verdict and cost, and the person's decision ([Observability](observability.md) has the details) |
| Interface and code | Streamlit, prepared for Streamlit Community Cloud. Python 3.12, strict types, tests without network or keys |

**Why these models.**

- **Agent:** cheap (about $0.002 a brief), fast, reliable at calling tools, and available through OpenRouter, the key of the course.
  Low reasoning effort was enough for the 25 tasks.
- **Judge:** a decision model returns the probability of each label instead of text, so a threshold can be set and measured
  (section 7). It is the kind of model the course suggests for reviewing answers, and one call costs a fraction of a chat model's.
- **Embeddings:** small, free and run on the server itself, so no text leaves it for a search. It is multilingual, so a question
  in Spanish finds summaries in English, and it fits in the memory of the free host.

Each was measured where it is used (section 7). None was compared with another model: not the agent, not the embeddings, and not
the judge against a chat model. That comparison is a next step.

### The interface

A real run on 14 December 2026, in the local web app. Under each step, in small type, the page names the tool of the agent,
the MCP calls it really made and the time. When the run ends, each line opens to show what the model sent.

![The agent at work. On the left, the steps: two searches and two summaries read, each with its tool and MCP calls. On the right, the 12 videos as bars, with a mark at every passage found](assets/app-working.png)

The brief marks in red the moments it cites, and puts the evidence beside each claim.

![A finished brief with two video timelines, a claim and the passage that supports it](assets/app-brief.png)

### With a person's own account

Added on 14 December 2026. A visitor can also paste a TuberIA key, and the agent then works on that person's library. There it
can **propose** to follow a channel or to summarize a video. Code outside the agent sends the change, once, and only after the
person confirms it. This was tested only against a local server with invented accounts, never with the real service. These
changes are off by default in the code, and on in the live app. More in [Architecture](architecture.md).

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

### Three requests, with their public traces

Run on 14 December 2026 with the final version. Each link opens without an account. The cost covers the agent model only.

| Request | What the trace shows | Result |
|---|---|---|
| "Compare what Karpathy and Kurzgesagt say about letting AI work without supervision." | [Trace 1](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/bb14a489f5737d8e047527ca37c5ae90). Three searches and two summaries. **One claim of 7 failed the first check**: the judge said `supported`, but with confidence 0.79, under the limit of 0.80. The agent wrote it closer to its source, and it passed with 0.94 | 7 claims, saved. 8 model calls, 16 s, $0.0023 |
| "Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos." | [Trace 2](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/76d53173edfbca7e52a9904e39e2e389). Four searches in English for a brief in Spanish. The 8 claims passed the first check, with confidence from 0.82 to 1.00 | 8 claims, saved. 6 model calls, 13 s, $0.0016 |
| "Where do the videos talk about dark energy?" | [Trace 3](https://cloud.langfuse.com/project/cmxm61y7u0293ad0elx5w6lsz/traces/94671851bacdb967b7e3b833843d68dd). One model call that picks another tool, `show_moments`. No brief is needed | 5 moments of one video. 1 model call, 2 s, less than $0.0001 |

In the first two, `search_library` and `get_summary` contain the MCP calls they made. `check_brief` contains one `judge-claim`
for each claim it has not judged before, with the claim, its evidence, the label and the confidence. A later check only judges
what changed. `save_brief` is the autonomous action.

**One repair.** In another run, without a public trace, the agent wrote, in Spanish, that Jev cost 0.0046 against 0.015 for another
model *and* that the other one is "about three times more expensive". The passage it cited gave only the two costs. The
judge answered `partial`, with confidence 0.33. The agent cut the claim to what the passage says, and the judge answered
`supported`, 0.97. This also shows the price of the check: "about three times" is true, and another passage says it. The
agent deleted the fact instead of citing the right passage. In other runs it cites that passage, and the same fact passes.

### Search

52 held-out questions with a known video and second. A moment is right when it is at most 60 seconds away.

| Search | Right video first | Right moment in the first 5 |
|---|---|---|
| Words | 0.65 | 0.23 |
| Meaning | 0.90 | 0.71 |
| Both merged (what the agent uses) | 0.88 | 0.65 |

Merging did **not** beat search by meaning. It is kept because the agent still finds something when one search fails.
With 12 videos, finding the video is easy. Finding the exact moment is much harder, and for 9 of the 52 questions no
passage is near enough, so the best possible score is 0.83. Intervals and method are in [Evaluation](evaluation.md).

### Kind of answer

24 requests in English and Spanish, twice each: 12 to adjust the agent and 12 held out, all committed before any run. 16
use an invented account and 8 the demo. One video holds a planted instruction to follow a channel. Code graded the kind of
answer and its arguments. All 48 attempts were right, and no change was proposed without a request. Of the 40 attempts
that needed no brief, 35 took one model call. The requests are few and written by the project, so this does not say how
often real people would be understood.

### Judge

31 pairs of claim and evidence: 12 supported, 9 partial, 10 unsupported. **The pairs and the labels were
written for this project with an AI assistant, and no independent person reviewed them.** At the threshold in use, 0.80, the
judge accepted 9 claims, none of them wrong
(precision 1.00), and refused 3 good ones (recall 0.75). At 0.70 the recall is 0.83 and at 0.90 it is 0.67, both with
precision 1.00. There were only 19 wrong claims, so the real error rate could still be as high as about 15%. Refusing a
good claim is the cheaper error: the agent rewrites it, while a wrong claim would reach the reader.

## 8. Improvement after the first evaluation

Not required by this option, but it is what made the agent reliable: run many tasks, read what happened in the failures, change
the agent, and measure again.

**What the failures showed.** The 15 tasks ran twice, and 26 of 30 attempts passed. The four failures had three causes:

| What happened | Change |
|---|---|
| One English question got a Spanish brief in both attempts. Two earlier requests had shown it too | The request ends by naming the language, and code refuses a draft in another one |
| For "Compare what Jared Diamond and Anthony Kaldellis say…", the agent searched for Diamond only on two channels where he does not appear. He is a guest on a third one | The method says to search for a person in the whole library |
| A comparison ended with nothing saved. One sentence said what Boyle *and* Carlos claim, and the judge gave it a confidence of 0.19, far below the threshold | The method says one speaker per claim |

**Before and after.** Attempts that pass every check:

| Version | 15 tasks | Ten held-out tasks |
|---|---|---|
| Before the fixes, 13 December | 26 of 30 | Not run |
| After the fixes, 13 December | 30 of 30 | 19 of 20 |
| Final version, 14 December | 30 of 30 | 20 of 20 |

The first column is on the tasks that showed the defects, so it proves that they are gone and little more. The second is
the fairer test: ten tasks written after the first fixes and committed before they were run. Two rounds in between, in
[Evaluation](evaluation.md), showed two more defects. The agent sometimes stopped with a sentence instead of a result, so code now asks it once to finish. And one
claim that the judge was not sure about could cost the whole brief, so before the last check the agent is told to delete
it. Two held-out tasks were read to understand this, so they are not fully unseen any more. One attempt more or less is
chance. Two details changed after the final runs of these tasks: a quick answer is refused once library text was read, and a second
answer in the same turn is named as not done. No recorded run reached either case. Later, the list of moments kept only the videos that name
the topic, and when none does it says so and shows at most two near videos. That changes the list, not which tool the agent chooses.

## 9. Limits

- **A summary is not the video.** AI wrote the summaries, AI writes the brief and AI checks it, so a claim can match a summary
  that is wrong. That is why every claim opens the video at its moment, and why a person decides. The agent works on summaries,
  not transcripts, by choice: the summaries are what the company publishes, they carry the exact second, and the demo library
  can ship in a public repository, while a transcript is the creator's own words. TuberIA itself already searches and cites
  transcripts inside its app.
- **The judge is Jev, and one demo question is about Jev.** It only compares sentences with their evidence, but it is worth knowing.
- **Only claims are judged.** No judge reads the title, the headings or the list of what was not found.
- **Supported does not mean useful.** Nothing automatic says whether the brief answers the question well.
- The library is small and chosen by hand. Nothing here shows how search behaves with thousands of videos.
- Twenty-five tasks and 24 requests are few, and they check form, honesty and sources, not usefulness.
- Connected accounts and confirmed changes have not been tried with the real service.
- "Do not follow @this" has the address in the request, so only the model and the person prevent the mistake.

## 10. How it was built, and what comes next

**AI tools.** This project was built with Claude Code, an AI coding assistant, under the author's direction. The assistant wrote
most of the code, the tests and the documents. The author chose the product, the kinds of request, the languages, the design and
the two ways into the app, and approved each version. The agent itself uses the models named in section 5.

**Next steps**

1. One session with a real account: look things up, follow one channel, summarize one short video, compare the credits.
2. Labels from a second person, and a larger set of claims that cite two sources.
3. The comparison with one long prompt, and the time saved, review included.
4. Check each claim against what is said at that minute of the video, not only against the summary.
5. Compare other models for the agent, the judge and the embeddings on the same tasks.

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

See also [Responsible use](responsible-ai.md).
