# 0004. A decision model as the judge, failing closed

Status: accepted, 13 December 2026

## Context

A model can write a fluent sentence that its source does not say. Code can check that a citation exists, but not that it supports the claim. Asking the same model to review its own text is a weak check.

## Decision

After the code rules, a second model compares each claim with the evidence it cites. It is [Jev](https://openrouter.ai/typesafe/jev-1.14), a model that chooses between given answers instead of writing text. A claim passes only with the answer `supported` and a confidence of at least 0.8. A refusal, an error, a timeout or a partial answer does not pass.

## Consequences

- The judge can not be talked into a long argument: its answer is one of three labels.
- A problem at the provider blocks saving. The person gets no brief instead of an unchecked one.
- Some good claims are refused, and the agent spends a check on rewriting them.
- [Confidence](https://docs.typesafe.ai/confidence.md) says how concentrated the probabilities are. It is not the chance of being right. With three labels, 0.8 means that the chosen label has a probability of 0.87.
- The endpoint is an alpha version. The judge is behind a protocol, and a chat model is ready as an alternative. It is never used silently, and it would need its own threshold.
- The judge compares a claim with a summary. A mistake in the summary goes through.
