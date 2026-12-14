---
name: research-brief
description: How to research a question in the video library and leave a checked, cited brief. Read it before the first search when the request needs a brief - a question about what the videos say, a comparison or research. Not for listing channels or new videos, showing one summary, finding moments, or proposing a change.
---

# Research brief

## 1. Plan
Split the question into the two to four facts you need to find. For a comparison, list the sides and look for the same facts on each side.

## 2. Search
- The request says which language the summaries are in. When they are in English, write `query` and `keywords` in English, whatever the language of the question. When their language is not known, try the language of the question first, then English.
- Call `search_library` once per fact. Put the meaning in `query`, as a sentence. Put names, numbers and exact terms in `keywords`.
- Use `channel` only for a channel the question names, such as one side of a comparison between channels.
- A person is often a guest on a channel that does not carry their name. Search for people in the whole library, one search per person, without `channel`.
- Results are the closest matches, not proof that the library covers the topic. Read them before you trust them.
- When results are thin, search again with other words: a synonym or a broader term. Do not repeat the same search.

## 3. Read
- Open a video with `get_summary` and `detail: full` before you cite it in depth. A search shows fragments without their context.
- Use `detail: compact` to decide whether a video is worth opening. Few full summaries are allowed, so open only those you will cite.
- Look for disagreements and open questions. Report them instead of choosing a side.

## 4. Write
- At most 12 claims. A short brief that answers the question beats a long one.
- One fact per claim. If a sentence has "and" between two facts, make two claims.
- In a comparison, one speaker per claim. Put the two sides in claims next to each other, under a heading that names the point. A sentence that contrasts them is your conclusion, so it will fail the check.
- Never write a claim about what the library lacks. That belongs in `not_covered`.
- Cite the one to three pieces of evidence that state the fact. Evidence about the same topic is not enough.
- Say who says it when it is an opinion, a forecast or disputed. Keep the numbers, units and caution of the source.
- Do not draw conclusions of your own. A claim that no source states will fail the check.
- `quotes` takes only evidence labelled "verified quote".
- `not_covered` lists each part of the question the library does not answer, in plain words. Never fill a gap with what you know.
- If nothing answers the question after two different searches, send no sections and only `not_covered`.

## 5. Check and repair
- Send the draft to `check_brief`. It tells you which claims failed and why.
- Repair only those: narrow the claim to what the evidence says, cite better evidence, or delete it. Keep every other claim word for word.
- Checks are few. Send the same draft again only when the result asks for it.

## 6. Save and stop
- When the check passed, call `save_brief` with its `draft_id`.
- Then answer with one short sentence and stop. If no draft passed, say so and stop.
