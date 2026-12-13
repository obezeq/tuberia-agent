# 0003. Exact search, without a vector database

Status: accepted, 13 December 2026

## Context

Search by meaning needs vectors. The library has 605 of them, with 384 numbers each. Questions can be in Spanish while the summaries are in English, so search by words alone is not enough.

## Decision

Vectors are computed once and stored in a Parquet file. A search embeds the question on the local processor and compares it with every vector in NumPy. Word search (BM25) is plain Python. The two results are merged by position.

## Consequences

- Nothing to install, host or pay for, and the result is exact instead of approximate.
- A test can rebuild the index from the files in the repository.
- Comparing every vector gets slower as the library grows. A library thousands of times larger would need an index.
- The search model takes most of the memory of the app. When it is not available, word search still works.
- Merging did not beat search by meaning in [our evaluation](../evaluation.md). It stays because either search can fail and the other still answers.
- The twelve summaries are small enough to fit in one prompt of many current models. Retrieval is here for libraries that grow, not because this one needs it. The comparison with a single prompt has not been run.
