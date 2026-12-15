# Data: the bundled summary library

The agent researches a small library of video summaries written by TuberIA. A fixed copy lives in
[`data/`](../data), so the project runs and can be tested without a TuberIA account.

This page follows the idea of a datasheet: what is inside, what was left out and why, and how to rebuild it.

## At a glance

| Item | Value |
|---|---|
| Videos | 12 public YouTube videos, 43,389 seconds in total (about 12 h 3 min) |
| Channels | 9 |
| Language | Every summary is in English. One video is in Spanish; the rest are in English |
| Summaries written | 2026-10-21 to 2026-10-24 (dates come from the source files) |
| Snapshot date | 2026-10-24, the newest summary |
| Silver | 12 videos, 580 passages |
| Gold | 605 chunks, 605 vectors of 384 numbers |
| Size | About 1.3 MB |

Chunks by kind: 412 section, 77 takeaway, 51 chapter, 35 quote, 18 open question, 12 disagreement.

| Video | Channel | Length | Chunks |
|---|---|---|---|
| [Biggest Mysteries in Physics (Don Lincoln)](https://www.youtube.com/watch?v=1M3Vdl6DRkU) | Lex Fridman | 2:53:42 | 69 |
| [What Makes Great Leaders (Jared Diamond)](https://www.youtube.com/watch?v=2oqBvTRYcv0) | Andrew Huberman | 1:53:20 | 46 |
| [Bake the Perfect Sourdough Bread](https://www.youtube.com/watch?v=4gEoh3sk2AE) | Natashas Kitchen | 11:52 | 25 |
| [¿Qué es JEV?](https://www.youtube.com/watch?v=AwYYpXfFM9k) | Dot CSV Lab | 22:51 | 36 |
| [Software Is Changing (Again) (Andrej Karpathy)](https://www.youtube.com/watch?v=LCEmiRjPEtQ) | Y Combinator | 39:31 | 58 |
| [Anthropic Just Filed to Go Public](https://www.youtube.com/watch?v=T-oXyXwD6sE) | Patrick Boyle | 34:36 | 76 |
| [The Big Misconception About Electricity](https://www.youtube.com/watch?v=bHIhgxav9LY) | Veritasium | 14:48 | 30 |
| [Why US elections only give you two choices](https://www.youtube.com/watch?v=bqWwV3xk9Qk) | Vox | 9:47 | 24 |
| [Roman Empire, Byzantine Empire (Anthony Kaldellis)](https://www.youtube.com/watch?v=pv1TUJSEM2k) | Lex Fridman | 3:51:47 | 77 |
| [AI Just Crossed the Terrifying Line](https://www.youtube.com/watch?v=ujkD4SxPKOI) | Kurzgesagt – In a Nutshell | 21:44 | 63 |
| [Why You're Getting Zero Replies To Your Cold Emails](https://www.youtube.com/watch?v=wr6PMD06hP0) | Y Combinator | 12:42 | 43 |
| [The State of Startups in 2026](https://www.youtube.com/watch?v=yslXlV2BP_Y) | Y Combinator | 36:29 | 58 |

## Layers

```mermaid
flowchart LR
    accTitle: How the snapshot is built
    accDescr: export_bronze copies only the allowed fields of the summary files, which are not in this repository, into bronze: one JSON file for each of the 12 videos. build_silver validates them, splits them by citation and removes repeats, which gives 12 videos and 580 passages. build_gold applies the size limit and adds deep links, which gives 605 chunks, and the embedder turns them into 605 vectors of 384 numbers. check_quality reads all four with DuckDB. With no defects it writes manifest.json with the counts and sha256 hashes. With any defect the build stops.
    S["Summary files<br/>(not in this repository)"] -->|"export_bronze<br/>allowlist"| B["Bronze<br/>data/bronze/*.json<br/>12 videos"]
    B -->|"build_silver<br/>validate, split by citation, remove repeats"| V["Silver<br/>videos.parquet: 12<br/>passages.parquet: 580"]
    V -->|"build_gold<br/>size limit, deep links"| C["Gold<br/>chunks.parquet: 605"]
    C -->|"Embedder"| E["Gold<br/>embeddings.parquet: 605 x 384"]
    B & V & C & E --> Q{"check_quality<br/>(DuckDB)"}
    Q -->|"no defects"| M["manifest.json<br/>counts and sha256"]
    Q -->|"any defect"| X["Build stops"]
```

- **Bronze** is the reviewed copy: one readable JSON file per video. It is enough to rebuild the rest.
- **Silver** has one row per statement. Each passage has a stable id made from its own content, at least one
  cited moment inside the video, and the heading it came under.
- **Gold** is what search reads. Each chunk has a link that opens the video at its first moment.

Source fields that are not listed never reach bronze, because
[`source.py`](../src/tuberia_agent/data/source.py) only declares the allowed ones.

## What is excluded, and why

| Left out | Why |
|---|---|
| Transcripts and verbatim speech, except the quotes below | It is the creators' work, and the agent does not need it |
| Quotes beyond 3 per video or longer than 200 characters | Keeps quotation short. Longer quotes are dropped, not cut |
| Prompts, costs, model and provider details, file paths | Internal to TuberIA |
| Two videos | Editorial reasons: the topics were not suitable for a public demo |

## Reading the moments

Moments are seconds from the start of the video. How exact they are depends on the video:

- In the nine videos under 60 minutes, each passage carries the moments cited for that statement
  or step.
- In the three longer ones, the source lists moments per paragraph. Each passage is a whole paragraph, and all of
  its chunks share the same moments. A chunk's link opens the paragraph's first moment, and the exact statement
  may be at another one. Use `moments`, not only `start_sec`, when checking a claim.

A quote has `verbatim: false` in bronze when it was translated into English or lightly cleaned. Do not present
those as exact words. `verified: true` means the original words were matched against the video when the
summary was written; only those quotes may be cited as quotes. All 35 quotes in this snapshot are verified.

## Chunk size

The embedding model is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. It is small enough for a
laptop CPU and it lets a question in Spanish find an English summary. It reads at most 128 tokens and silently
ignores the rest, so the limit matters.

Measured on this library with the model's own tokenizer:

- The 191 source paragraphs have a median of 108 tokens, and the longest has 254. Whole paragraphs would be cut.
- Split at each citation, they become 351 passages with a median of 53 tokens. The longest still has 160.

So a chunk is **one cited statement**, split at sentence ends when it is over **400 characters**. Short statements
are not joined, because that would mix moments. The model reads the heading (or the video title) plus the text.
These were the options:

| Limit (characters) | Chunks | Passages split | Longest input (tokens) | Inputs over 128 |
|---|---|---|---|---|
| 300 | 675 | 108 | 98 | 0 |
| 350 | 635 | 82 | 110 | 0 |
| **400** | **605** | **61** | **124** | **0** |
| 450 | 580 | 36 | 133 | 3 |
| none | 544 | 0 | 181 | 31 |

The limit is in characters so that chunks can be rebuilt without downloading the model. `build_gold` counts real
tokens and fails if any input is over the model's limit. The effect of
the chunk size on search has not been measured. [Evaluation](evaluation.md) measures search with this size.

## Quality checks

`check_quality` reads the stored files and `build_library` stops on any defect:

- repeated ids, or repeated text inside a video
- empty text, or citation marks left in the text
- passages with no moment, or with a moment outside the video
- quotes over the limits
- passages without a video, chunks without a passage, chunks without a vector, videos without sections
- links that do not match the video and second
- vectors that are not unit length
- forbidden field names, at any depth in bronze

## Rebuild

From the committed bronze files, at the root of the repository:

```bash
uv run python -c "
from pathlib import Path
from tuberia_agent.data.embedding import FastEmbedEmbedder
from tuberia_agent.data.pipeline import build_library
print(build_library(Path('data'), FastEmbedEmbedder()).counts)"
```

The first run downloads the model (about 220 MB). Set `FASTEMBED_CACHE_PATH` to choose where it is kept.

To make a new bronze layer, put one summary JSON file per video in a folder and call
`export_bronze(source_dir, Path('data/bronze'))`. Those source files are not public. If a video leaves the
library, delete its bronze file first: the export stops when it finds files it does not know.

**What is reproducible.** Two builds on the same machine, with different thread counts, gave identical bytes for
every file. With other versions of Polars, the Parquet bytes may change while the rows stay the same. With another
processor or ONNX Runtime version, the last digits of the vectors may change. `uv.lock` pins the versions.

[`manifest.json`](../data/manifest.json) holds the schema version, counts, snapshot date, embedding model and the
sha256 of every file. The tests compare it with the files, and rebuild silver and the chunks from bronze.

## Rights and limits

- The videos, their titles and the quoted words belong to their creators. The summaries were written by TuberIA
  and are included here for this university project. No video, audio or transcript is included.
- To ask for an entry to be removed, send a [private report](https://github.com/obezeq/tuberia-agent/security/advisories/new).
- **A summary is not the video.** Summaries are written by a language model and can be wrong. The library records
  what a speaker said, not whether it is true. Open the cited moment before relying on a claim.
- The sample is small and hand-picked. It leans towards technology, science and business in English. It does not
  represent YouTube, or any topic.
- It is a fixed snapshot. News, prices and company figures in it were already dated when it was made.
- Some names are spelled as the summary wrote them and may be misspelled.
- Nothing here is financial, medical or legal advice.
