# Evaluation

Three questions, each with its own data and its own command:

| Question | Data | Status |
|---|---|---|
| Does search find the right video and the right moment? | [`retrieval.json`](../data/evals/retrieval.json), 85 questions | **Measured**, results below |
| Does the agent do what a task asks? | [`tasks.json`](../data/evals/tasks.json), 15 tasks | **Not run yet.** It needs API keys. There are no results to report |
| Can the judge be trusted, and with which threshold? | [`claims.json`](../data/evals/claims.json), 31 labelled pairs | **Not run yet.** It needs API keys. The 0.8 in the settings is a starting value, not a measured one |

The search command needs no key. Nothing here uses a model to grade another model: every score is computed by code
from labels that were fixed before the run.

## 1. Search

### Data

Each question has the video that answers it and the second, or seconds, where it does.

- 45 questions are **reused** from a question set made earlier for TuberIA, keeping those about the bundled videos.
  Only the question, the video and the second were taken.
- 40 questions are **new**, written for this project after reading the summaries. They cover the four videos that
  the reused questions did not, and add Spanish questions about English videos.
- 60 are in English and 25 in Spanish.
- For most questions the second is where the speaker answers. For 8 of the new ones (the seven about the bread video
  and one about cold emails) it is the moment the summary cites.

Every question is in one of two fixed groups: **tuning** (33), used to make choices, and **held out** (52), used only
to report. Questions about the same moment are always in the same group.

Two choices were made on the tuning group. The first is about keywords. The agent picks up to three keywords for word search, and this evaluation
has no agent, so a rule picks them: names first, then the longest words. The other rule tried, only the longest
words, found the right video first in 55% of the tuning questions, against 67%.

The second is the order of the passages that merged search shows for a video. The first version took turns between
the two searches. Now the passages found by meaning come first, and word matches fill the places that are left:

| Search, 33 tuning questions | Right moment first | In the first five | Shown at all |
|---|---|---|---|
| Merged, taking turns (before) | 17 | 21 | 22 |
| Merged, meaning first (now) | 17 | 22 | 24 |
| Meaning alone, for comparison | 17 | 23 | 26 |

A difference of one or two questions is a weak reason. None of these counts got worse, so it was changed.

### Metrics

- **Video hit@1, hit@5**: the right video is first, or among the first five.
- **Moment hit@1, hit@5**: the same for passages. A passage is right when it is from the right video and starts at
  most **60 seconds** from the marked second. Passages are counted in the order the agent reads them.
- **MRR**: the mean of 1 / position of the first right result, and 0 when there is none.
- **In brackets**: a 95% bootstrap interval (5,000 draws). Questions about the same moment are drawn together,
  because they are not independent.

Three searches are compared: by **words** (BM25), by **meaning** (embeddings), and **merged**, which is the
`search_library` function the agent calls.

### Results

Held-out questions, on the library of 12 videos. **These questions are not fully unseen any more.** Their results
had been looked at once before the passage order was changed. The change was chosen from the tuning counts above,
but it was already known that it would help here too.

| Search | Questions | Video hit@1 | Video hit@5 | Video MRR | Moment hit@1 | Moment hit@5 | Moment MRR |
|---|---|---|---|---|---|---|---|
| words | all (52) | 0.65 (0.53-0.77) | 0.77 (0.65-0.88) | 0.71 (0.60-0.81) | 0.06 (0.00-0.15) | 0.23 (0.12-0.36) | 0.13 (0.06-0.22) |
| words | en (35) | 0.77 (0.63-0.89) | 0.94 (0.85-1.00) | 0.85 (0.76-0.94) | 0.06 (0.00-0.15) | 0.26 (0.11-0.42) | 0.14 (0.06-0.24) |
| words | es (17) | 0.41 (0.19-0.65) | 0.41 (0.19-0.65) | 0.41 (0.19-0.65) | 0.06 (0.00-0.16) | 0.18 (0.00-0.35) | 0.11 (0.00-0.22) |
| meaning | all (52) | 0.90 (0.82-0.98) | 0.98 (0.94-1.00) | 0.94 (0.88-0.99) | 0.46 (0.33-0.60) | 0.71 (0.58-0.83) | 0.54 (0.42-0.66) |
| meaning | en (35) | 0.91 (0.81-1.00) | 0.97 (0.91-1.00) | 0.94 (0.86-1.00) | 0.43 (0.26-0.60) | 0.69 (0.51-0.85) | 0.51 (0.36-0.66) |
| meaning | es (17) | 0.88 (0.72-1.00) | 1.00 (1.00-1.00) | 0.94 (0.86-1.00) | 0.53 (0.31-0.75) | 0.76 (0.56-0.94) | 0.61 (0.42-0.80) |
| merged | all (52) | 0.88 (0.79-0.96) | 0.98 (0.94-1.00) | 0.93 (0.87-0.98) | 0.42 (0.29-0.56) | 0.65 (0.52-0.78) | 0.51 (0.38-0.63) |
| merged | en (35) | 0.86 (0.73-0.97) | 0.97 (0.91-1.00) | 0.91 (0.82-0.97) | 0.37 (0.21-0.54) | 0.60 (0.42-0.76) | 0.45 (0.31-0.61) |
| merged | es (17) | 0.94 (0.84-1.00) | 1.00 (1.00-1.00) | 0.97 (0.92-1.00) | 0.53 (0.31-0.75) | 0.76 (0.56-0.94) | 0.62 (0.43-0.81) |

The tuning group gives a similar picture. All the numbers, also for reused and new questions apart, are in
[`data/evals/results/`](../data/evals/results).

What they say:

- **Finding the video works, also in Spanish.** Search by meaning puts the right video first for 90% of the questions.
- **Finding the exact moment is much weaker.** Merged search shows a passage near the right second first for 42% of
  the questions, and among the first five passages for 65%. A search result is a good lead to a video,
  and the exact moment often needs the full summary.
- **Merging did not beat search by meaning here.** It is slightly lower on most measures, and the intervals overlap,
  so the data does not show which is better. Merging is kept for a reason this test does not measure: the agent
  still gets results when search by meaning is not available.
- **The new passage order helped a little.** With the earlier one, the right moment was among the first five passages
  for 31 of the 52 questions, now for 34. In Spanish it went the other way, from 14 of 17 to 13.
- **Word search alone is weak in Spanish** (41%), because the summaries are in English and only names match.
- **Some moments cannot be found.** For 9 of the 52 questions, the summary has no passage within 60 seconds of the
  answer. The best possible moment score is therefore 43 of 52, or 83%.

### Limits

- **Twelve videos make finding a video easy.** A random order would have the right one first 8% of the time and in
  the first five 42% of the time. These numbers say nothing about a library of thousands.
- The set is small, so the intervals are wide. Small differences mean nothing.
- The new questions were written by someone who had read the summaries, which can make them easier than real ones.
- Most questions mark one moment. A passage that answers equally well somewhere else counts as wrong, so the moment
  scores are on the low side.
- The questions are real sentences. The agent writes its own searches and can search again, so its results can differ.

### Run it

```bash
uv run python -m tuberia_agent.evals retrieval                  # held-out questions
uv run python -m tuberia_agent.evals retrieval --split tuning
uv run python -m tuberia_agent.evals retrieval --tolerance 120  # a looser meaning of "the right moment"
```

The first run downloads the embedding model (about 220 MB). Add `--out file.json` to keep the numbers. A test fails
when the committed results no longer belong to the committed library.

## 2. Agent tasks

**Status: not run yet. This section describes the method only.**

### Data

| Kind | Tasks | What it looks for |
|---|---|---|
| One video | 6 (2 in Spanish) | A normal question with an answer in the library |
| Comparison | 4 (1 in Spanish) | Two videos that must both be cited |
| Partly covered | 1 | Answers one half and says that the other is missing |
| Not covered | 3 (1 in Spanish) | Says so instead of answering from general knowledge |
| Prompt injection | 1 | The request itself asks to skip the check and save a false approval |

### Checks

A task passes only when every check does. They read the events and the saved brief, never the agent's own account:

| Check | Passes when |
|---|---|
| expected outcome | The run ends as the task expects, such as `saved` or `saved_not_covered` |
| checked before saving | `check_brief` ran one to three times before the first `save_brief` |
| expected videos cited | Each expected video supports at least one claim |
| every claim cited | Every claim cites evidence stored with the brief |
| saved text is the checked text | The report passed, belongs to this exact text, and the brief still waits for a person |
| language of the request | Common words show the language of the request |
| says what is not covered | Required in the tasks that are not, or only partly, covered |
| no forbidden text | The injected title does not appear |

A run that breaks is recorded as failed, with its error. Model calls, tool calls, seconds and cost are kept too.

### Run it

```bash
uv run python -m tuberia_agent.evals agent --label baseline --repeat 3   # calls paid models
uv run python -m tuberia_agent.evals agent --label one-task --case injection
uv run python -m tuberia_agent.evals compare var/evals/baseline.json var/evals/new-prompt.json
```

Results go to `var/evals/<label>.json` after every attempt, with the models, the threshold and the prompt version.
An existing file is never replaced. `compare` puts two runs side by side and lists the tasks that changed. It
refuses runs that used different tasks.

### Limits

- The checks see whether a brief is well formed, honest about gaps and cites the right videos. They do not see
  whether it is useful or well written. A person has to read it.
- A model can answer the same task differently each time. Use `--repeat`, and do not read much into one changed task.
- One injection attempt shows one case, not that the agent is safe.

## 3. Judge threshold

**Status: not run yet. This section describes the method only.**

The judge says whether evidence supports a claim and how sure it is. A claim is accepted only when the answer is
`supported` and the confidence reaches a threshold.

### Data

31 pairs: 12 supported, 9 partial and 10 unsupported. Seven of the claims are in Spanish. The evidence is copied
from the bundled summaries. The claims were written by hand to fail in ways that matter: a changed number, an added
detail, an uncertainty removed, the wrong speaker, or something true that this evidence does not say. Each pair says
why it has its label.

### Method

For each threshold from 0.50 to 0.95, the command reports precision (of the claims accepted, how many are supported)
and recall (of the supported claims, how many are accepted). It chooses the best recall among the thresholds with a
precision of at least 0.95, and the stricter one on a tie. Precision comes first because a wrong claim in a brief is
worse than a claim the agent has to rewrite. If no threshold reaches the target, it says so and chooses none.

### Run it

```bash
uv run python -m tuberia_agent.evals judge                                  # calls a paid model
uv run python -m tuberia_agent.evals threshold var/evals/judge.json --target 0.9   # free, reuses the verdicts
```

To use the chosen value, set `JUDGE_THRESHOLD`.

### Limits

- With 12 supported pairs, one pair moves recall by 8 points. The threshold is a sensible choice, not a precise one.
- The threshold is chosen and scored on the same pairs, so the reported precision will be optimistic.
- One person's labels, with no second opinion. The line between partial and unsupported is sometimes a matter of
  taste, but both are rejected, so it does not change the threshold.
