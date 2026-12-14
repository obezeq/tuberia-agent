# TuberIA Research: project report

Course project, option A (individual): an agent for a company and a concrete task. Written on 13 December 2026.

**In one paragraph.** A person asks a question. An agent searches a library of video summaries, writes a short
brief, has every claim checked against the passages it cites, repairs what fails and saves a private draft. The
person opens the evidence and approves or rejects it. The agent has no tool to approve.

## 1. The company, the person and the task

**Company.** TuberIA is the author's own earlier product. It follows YouTube channels and writes a summary of each
new video, with links to the moments where things are said.

| Existed before this project | New in this project |
|---|---|
| The TuberIA product and its summaries | The agent, its six tools, its limits and its instructions |
| The interface TuberIA offers to other programs (an MCP contract) | A fixed copy of 12 summaries, served through the same contract |
| 45 of the 85 search questions used for testing | The claim check, the review step, traces, web page, 40 search questions, 25 agent tasks, 31 labelled claims |

**Documents.** The documents for retrieval are the company's own: 12 summaries from 9 channels, about 12 hours of
video, written in English. The copy has no transcripts. [data.md](data.md) says what was left out and why.

**Person and task.** The user is a TuberIA customer who follows many channels and must prepare a topic for other
people: a report, a class, a decision. TuberIA already saves them from watching each video. What is left is slow:
find which summaries speak about the topic, read them, compare them, note where each thing was said, and make sure
the text does not say more than the source. The agent does that part and leaves a document to review.

**Time saved: not measured.** No figure is claimed. To measure it, the author can take three questions, and for each
one write a brief by hand from the same summaries with a stopwatch, with a time link for every claim. Then use the
agent and time everything: asking, waiting, **and reviewing the draft**. Different questions of similar difficulty
should be used for each method, because the second attempt at the same question is always faster.

## 2. Where natural language processing is used

| Step | Task and technique | Why it needs language processing | Where | How it was measured |
|---|---|---|---|---|
| 1. Tokenization | Split text into units: words for the word search, subwords for the embedding model | Both searches need units to count or to encode. The embedding model reads 128 tokens and silently ignores the rest | `library/words.py`, `data/embedding.py` | Texts are split at 400 characters. The longest input has 124 tokens, and none is cut |
| 2. Normalization and light stemming | Lowercase, remove accents and plural endings | "Movies" must match "movie" in the word search | `library/words.py` | Through the word search |
| 3. Language identification | Count very common words of six languages, with no model | The brief must be in the language the person chose, and the writer model sometimes ignored it | `domain/language.py` | No good draft refused among the 128 saved during development |
| 4. Embeddings | Each of 605 text pieces becomes a vector of 384 numbers with a multilingual sentence model | Two sentences can mean the same without sharing a word | `data/embedding.py`, `data/gold.py` | Through step 5 |
| 5. Cross-lingual semantic search | Cosine similarity between question and pieces | A Spanish question must find an English summary | `library/meaning.py` | Right video first for 15 of 17 Spanish questions. Word search: 7 of 17 |
| 6. Lexical ranking | BM25: rare words count more, long texts count less | Names and exact terms, and a fallback if the embedding model does not load | `library/words.py` | Right video first for 34 of 52 questions |
| 7. Query writing | The language model splits the request into facts and writes searches in English | "Compare these two" is not a search. It must become several | `agent/skills/`, `agent/tools.py` | Not on its own. Only through the agent tasks |
| 8. Multi-document synthesis | The model joins passages of several videos into short claims, grouped by side or topic | The same idea has different words in each video | `agent/skills/` | The task suite checks that each expected video is cited. It does not judge usefulness |
| 9. Grounded generation | The model fills a fixed form. Each claim must carry one to three evidence numbers | Writes in the reader's language from English sources | `domain/brief.py`, `research/ledger.py` | Code rejects a number that was not shown in this run |
| 10. Claim verification | Classification of a pair (claim, evidence) as `supported`, `partial` or `unsupported`, with a probability for each | Comparing meaning, often across languages. No word rule can do it | `research/checking.py`, `judges/jev.py` | 31 labelled pairs, section 7 |

All paths are inside `src/tuberia_agent/`.

**Step 10 is close to textual entailment**, the classic task of deciding whether a text implies a sentence.
`supported` is entailment. `unsupported` joins "not stated" and "contradicted". `partial` is added because the usual
mistake of a language model is to write a little more than the source says. The judge is Jev, a decision model: it
returns a probability for each label instead of writing text. Its *confidence* summarises how concentrated those
probabilities are. With three labels, a confidence of 0.80 means a probability of 0.87 for the chosen one. The
project accepts a claim only with `supported` **and** confidence of at least 0.80.

**Steps that use no model, on purpose.** Merging the two rankings (reciprocal rank fusion, which uses positions
only), numbering evidence, building time links, checking that a cited moment is inside the video, allowing as quotes
only those already verified, applying the threshold, counting limits, saving, and deciding how the run ended. These
have one right answer, so code is cheaper, testable and can not be persuaded.

## 3. When language processing is worth it, and when it is not

It is worth it here because the sources are free text, two languages are mixed, the same idea appears in different
words, and the result is text. It is **not** worth it for a filter by date or channel, a count, an exact name, or
anything a rule solves. This project uses plain code for all of those.

**Why not paste the twelve summaries in a chat?** You can. Printed as the agent reads them, they are about 35,000
tokens (140,313 characters, at four per token). That fits in one prompt, and Anthropic advises to skip retrieval
below 200,000 tokens [1]. For these twelve summaries, size is not a reason to use retrieval. The reasons are:

- **The library grows.** A person who follows channels adds videos every week, and a pasted prompt does not scale.
- **Evidence.** Each claim points to numbered passages. Almost all of them open the video at the moment, and code builds
  those links. A claim that rests on a video's overview opens the video at the start.
- **Checking.** A second model with a different job reviews each claim, and code refuses to save a draft that fails.
- **A document with a status.** The result is a draft that a person approves or rejects, not a message in a chat.

The comparison "all summaries in one prompt, with the same check" has not been run, so this report does not say that
the agent writes better briefs than that.

## 4. Why an agent

In a fixed pipeline the steps are written in code. In an agent the model chooses its next step from what it has just
read [2]. A pipeline is cheaper and easier to test, and for a question about one video it would be enough. Three
things here depend on results that are only known during the run:

1. How many searches are needed, and with which words. A comparison needs searches on each side.
2. Which videos deserve a full read.
3. What to do with a failed claim: narrow it, find better evidence, or delete it.

The first three real runs used 8, 9 and 5 model calls. Many runs do follow the same order (search, read, write,
check, save), and the freedom is limited: at most 16 model calls, 24 tool calls and 3 checks.

**Against a question-and-answer chat.** A chat answers one message and waits. This agent receives a goal, works
alone, uses its tools, corrects its work after an external check, and leaves a saved document. **Its autonomous
action is saving the draft**, and code only allows it when that exact text passed the check.

## 5. Architecture and technical details

```mermaid
flowchart TB
    ASK(["Person asks"]) --> UI["Web page or command line"]
    UI --> RUN["Run loop<br/>limits, final outcome"]
    RUN --> AGENT{{"Agent model<br/>plans, searches, writes, repairs"}}
    AGENT -->|"search_library<br/>get_summary<br/>list_recent"| LEDGER["Search and evidence list<br/>merges rankings, numbers passages"]
    LEDGER -->|"numbered passages"| AGENT
    LEDGER --> MCP["MCP client"]
    MCP --> SNAP[("Bundled copy<br/>12 summaries, 605 vectors")]
    MCP -.->|"optional, not shown<br/>in this hand-in"| LIVE[("Live TuberIA account")]
    AGENT -->|"check_brief"| RULES["Code rules<br/>real ids, valid moments"]
    RULES -->|"each claim and its evidence"| JUDGE{{"Judge model<br/>label and confidence"}}
    JUDGE --> GATE["Threshold 0.80"]
    RULES -->|"problems"| AGENT
    GATE -->|"claims to repair"| AGENT
    GATE -->|"all passed"| SAVE["save_brief<br/>saves the checked text"]
    SAVE --> DRAFT[("Private draft")]
    DRAFT --> REVIEW(["Person approves or rejects"])
    RUN -.-> TRACE[("Langfuse trace")]
    JUDGE -.-> TRACE
    REVIEW -.-> TRACE

    classDef model fill:#fde9c8,stroke:#8a5a00,color:#1f1f1f
    classDef code fill:#e3ecf7,stroke:#2f5d8c,color:#1f1f1f
    classDef person fill:#dff0e0,stroke:#2e6b34,color:#1f1f1f
    classDef store fill:#f2f2f2,stroke:#666666,color:#1f1f1f
    class AGENT,JUDGE model
    class UI,RUN,LEDGER,MCP,RULES,GATE,SAVE code
    class ASK,REVIEW person
    class SNAP,LIVE,DRAFT,TRACE store
```

Orange: a model decides. Blue: code decides. Green: a person decides. Grey: stored data.

| Part | Choice |
|---|---|
| Agent model | `openai/gpt-6-luna` through OpenRouter, low reasoning effort |
| Judge model | `typesafe/jev-1.14` through OpenRouter. One call per claim, four at a time |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2`, on the local processor, without a vector database |
| Agent framework | Deep Agents 0.7 on LangGraph. Subagents and file writing are switched off |
| Tools | `search_library`, `get_summary`, `list_recent`, `check_brief`, `save_brief`, and `read_file` for its own instructions only |
| Data source | Only TuberIA summaries, through MCP. No web search. If the library has no answer, the brief says so |
| Observability | Langfuse: one trace per run with model calls, tools, searches, each verdict, the cost of the agent model and the person's decision. See [observability.md](observability.md) |
| Interface | Streamlit: ask, watch the steps, read, open evidence, approve or reject, download. Prepared for Streamlit Community Cloud, and not deployed yet on the date of this report |
| Quality | Python 3.12, strict types, and tests that need no network and no keys |

### The interface

Screenshots of a real run on 13 December 2026, in the local web app. Here the agent has read its method and is making its
first two searches. When a search ends, the page marks the passages found on the bar of each video.

![The request and the first steps of the agent on the left, and the 12 videos of the library as bars on the right](assets/app-working.png)

The finished brief marks in red the moments it cites, and puts the evidence beside each claim.

![A finished brief with two video timelines, a claim and the passage that supports it](assets/app-brief.png)

### A visitor's own account

Added on 14 December 2026. The same MCP client that reads the bundled copy can now read the account of a visitor of the
web app, who pastes a read-only TuberIA key. Each browser session has its own connection and its own agent, the run is
not traced, and the brief stays in memory. This has been tested only against a local server with the same contract, with
invented accounts and a scripted model. It has not been tried with the real service. The results in section 7 are from
the bundled copy, with the instructions as they were before this change.

## 6. What stays with a person

| Decision | Why the agent does not take it |
|---|---|
| What to ask, and how the brief will be used | The agent does not know the purpose |
| Whether the evidence is good enough | The check compares a claim with a *summary*. Only a person can open the video and listen |
| Approve or reject | Responsibility. The page shows the least certain claims first, beside their evidence, and asks for a reason to reject |
| Which video to add when something is missing | It would spend credits and change the account. The agent only says what it did not find |
| Whether a trace becomes public | It contains the question. It is off by default |

## 7. The verification loop and the results

**How the loop works.** Code checks the citations first, so a false evidence number never costs a judge call. The
judge then reads each claim next to its evidence. The agent receives only the claims that failed, the reason and the
evidence, and is told to repair those and keep the rest. It has three checks. If none passes, nothing is saved.

### First three requests with the real model

Made on 13 December 2026 from the command line. The cost covers the agent model only, not the judge.

| Request | What it shows | Result | Model calls | Time | Cost |
|---|---|---|---|---|---|
| "Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos" | Spanish question, English sources, two videos | 9 claims, saved. **2 failed the first check** and were repaired | 8 | 27 s | $0.0022 |
| "Compare what Andrej Karpathy and Kurzgesagt say about letting AI work without supervision" | Comparison of two sources | 6 claims, saved. **1 failed the first check** and was repaired | 9 | 26 s | $0.0021 |
| "How do lithium batteries lose capacity over time?" | Admits a gap | No claims. Saved as not covered | 5 | 11 s | $0.0010 |

**What the saved briefs prove about the repairs.** In the first two, the stored report has one check left of three,
so the first draft was refused and the second one passed. The saved file keeps only the text that passed. The
wording that was refused is in the trace of the run. After the repair, the judge marked
all 15 claims as `supported`, with confidence from 0.82 to 1.00.

The claim with 0.82 is a good one to discuss. It says in Spanish that Jev "clasifica directamente en vez de generar
una respuesta palabra por palabra, y puede abordar tareas de clasificación variadas sin entrenamiento específico para
cada tarea". It cites two English passages, at 3:01 and 4:01 of the video. Both halves are there, but they are two
facts in one sentence. The agent's instructions ask for one fact per claim, so it did not follow them fully.

**One repair, word for word.** In a later run the agent wrote, in Spanish, that Jev cost 0.0046 against 0.015 for another
model *and* that the other one is "about three times more expensive". The passage it cited gave only the two costs. The
judge answered `partial`, with confidence 0.33. The agent cut the claim to what the passage says, and the judge answered
`supported`, 0.97. The example also shows the price of the check: "about three times" is true, and another passage of the
same video says it. The agent had cited the wrong passage, and it deleted the fact instead of citing the right one.

**A defect these runs showed.** The second and third questions were in English and their briefs came out in Spanish.
The rule "write in the language of the question" was only in the instructions, and the model did not always follow it.
The section "Improvement loop" explains how it was measured and fixed.

### Search

52 held-out questions with a known video and second. A moment is right when it is at most 60 seconds away.

| Search | Right video first | Right moment in the first 5 |
|---|---|---|
| Words | 0.65 | 0.23 |
| Meaning | 0.90 | 0.71 |
| Both merged (what the agent uses) | 0.88 | 0.65 |

Merging did **not** beat search by meaning. It is kept because the agent still finds something when one search fails.
With 12 videos, finding the video is easy. Finding the exact moment is much harder, and for 9 of the 52 questions no
passage is near enough, so the best possible score is 0.83. These questions had been seen once before the last change
to the order of passages. Intervals and method are in [evaluation.md](evaluation.md).

### Judge

31 pairs of claim and evidence: 12 supported, 9 partial, 10 unsupported. Seven claims are in Spanish. **The project
wrote both the pairs and the labels. No independent person reviewed them.**

| Threshold | Claims accepted | Wrongly accepted | Precision | Recall |
|---|---|---|---|---|
| 0.70 | 10 | 0 | 1.00 | 0.83 |
| **0.80 (in use)** | 9 | 0 | 1.00 | 0.75 |
| 0.90 | 8 | 0 | 1.00 | 0.67 |

The judge never called a partial or unsupported claim `supported`, but there were only 19 of them. With 0 errors in 19, the
real rate could still be as high as about 15%. The pairs were also written for the test, not taken from real briefs. At 0.80, three good claims of 12 are refused. That
error is the cheaper one: the agent rewrites the claim, while a wrong claim would reach the reader. A threshold of
0.70 did as well on precision, but with 12 supported pairs one pair moves recall by 8 points, so this is a sensible
choice and not a precise one.

## Improvement loop

This loop belongs to option B. It is included because it is what made the agent reliable: run many tasks, read the
traces of the failures, change the agent, and measure again.

**What the traces showed.** The 15 tasks ran twice. 26 of 30 attempts passed every check. The four failures had three
causes:

| Found in the traces | Change |
|---|---|
| One English question got a Spanish brief in both attempts | The request ends by naming the language. Code also refuses a draft that is clearly in another language |
| For "Compare what Jared Diamond and Anthony Kaldellis say…", the agent searched for Diamond only on two channels where he does not appear. He is a guest on a third one | The method says to search for a person in the whole library |
| A comparison ended with nothing saved. One sentence said what Boyle *and* Carlos claim, and the judge gave it a confidence of 0.19, far below the threshold | The method says one speaker per claim |

**Before and after.**

| | Before | After | Ten new tasks, after |
|---|---|---|---|
| Attempts that pass every check | 26 of 30 | 30 of 30 | 19 of 20 |
| Brief in the right language | 27 of 30 | 30 of 30 | 19 of 20 |

An attempt that saved nothing has no brief to grade, so it counts as failed in both rows.

The 30 of 30 is on the same tasks that showed the defects, so it proves that they are gone and little more. The last
column is the fair test: ten tasks written after the fixes and committed before they were run. The one failure there is
a comparison whose claims did not all pass the check, so nothing was saved and there was no brief to grade. It has not
been fixed, because a held-out task used to improve the agent stops being held out.

The language defect came back at random, so it was measured apart with repeated questions. English questions got an
English brief in 14 of 17 runs before the change and in 18 of 18 after it.

## 8. Limits

- **A summary is not the video.** The summaries were written by AI. A claim can match a summary that is wrong.
- **Only claims are judged.** No judge reads the title, the headings or the list of what was not found.
- **Supported does not mean useful.** Nothing automatic says whether the brief answers the question well.
- The library is small and chosen by hand, so nothing here shows how search behaves with thousands of videos.
- The judge is an external model, reached through an interface still marked as alpha. If it fails, the claim fails.
- Twenty-five tasks are few, and they check form, honesty and sources, not usefulness.

## 9. What comes next

1. Labels from a second person, and a larger set of claims that cite two sources.
2. The comparison of section 3: all summaries in one prompt, with the same check and the same 15 tasks.
3. Time saved, measured as described in section 1.
4. A request to add a missing video, with a person's approval before it spends anything.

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
