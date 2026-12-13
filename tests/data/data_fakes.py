"""Small invented summaries in the two source shapes, and an embedder that needs no model."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

CITED_TEXT = "Stone resists pressure. An arch uses that [10]. Steel also pulls [95] [130]."


class FakeEmbedder:
    """Deterministic unit vectors; one token per word."""

    model_name = "fake-embedder"
    dimensions = 8
    max_tokens = 128

    def count_tokens(self, texts: Sequence[str]) -> list[int]:
        return [len(text.split()) for text in texts]

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        seeds = [int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big") for t in texts]
        rows = np.array([np.random.default_rng(s).normal(size=self.dimensions) for s in seeds])
        unit: NDArray[np.float32] = (rows / np.linalg.norm(rows, axis=1, keepdims=True)).astype(np.float32)
        return unit


def nested_summary() -> dict[str, Any]:
    """Short video: sections under `body`, moments written inside the text as [seconds]."""
    return {
        "meta": {
            "videoId": "short000001",
            "title": "How bridges stand",
            "channel": "Bridge Channel",
            "durationSec": 600,
            "at": "2026-01-02T23:59:00.000Z",
            "model": "secret-model",
            "strategy": "secret-strategy",
        },
        "calls": [{"prompt": "secret prompt", "costUsd": 1}],
        "output": {
            "outputLanguage": "en",
            "headline": "Arches push load into the ground",
            "tldr": "Arches carry load by compression.",
            "topics": ["bridges", "engineering"],
            "chapters": [{"startSec": 0, "title": "Arches", "gist": "Why arches hold."}],
            "body": {
                "coveragePlan": [{"plannedIn": "secret plan"}],
                "sections": [
                    {
                        "heading": "Arches work by compression",
                        "startSec": 10,
                        "anchor": "secret verbatim speech",
                        "blocks": [
                            {
                                "kind": "paragraph",
                                "lead": "Load",
                                "text": CITED_TEXT,
                                "items": [],
                            },
                            {
                                "kind": "numbered",
                                "lead": None,
                                "text": None,
                                "items": [{"lead": "Set the keystone.", "text": "It locks the arch. [200]"}],
                            },
                        ],
                    }
                ],
            },
            "takeaways": [
                {"text": "Arches turn weight into compression.", "startSec": 10, "anchor": "secret"}
            ],
            "openQuestions": [{"text": "How long do they last? [300]", "speaker": None, "startSec": 300}],
            "disagreements": [
                {
                    "topic": "Stone or steel",
                    "positions": [
                        {"speaker": "Ana", "position": "Stone lasts longer [400]."},
                        {"speaker": "Luis", "position": "Steel is cheaper."},
                    ],
                    "resolved": "no",
                    "startSec": 390,
                }
            ],
            "quotes": [
                {"startSec": 1, "speaker": "Ana", "originalText": "x" * 201, "text": "x" * 201},
                {"startSec": 2, "speaker": "Ana", "originalText": "so it holds.", "text": "So it holds."},
                {"startSec": 3, "speaker": "Ana", "originalText": "La piedra dura.", "text": "Stone lasts."},
                {"startSec": 4, "speaker": "Ana", "originalText": "Third.", "text": "Third."},
                {"startSec": 5, "speaker": "Ana", "originalText": "Fourth.", "text": "Fourth."},
            ],
        },
    }


def flat_summary() -> dict[str, Any]:
    """Long video: sections at the top level, moments listed per block, chapters called `timeline`."""
    return {
        "meta": {
            "videoId": "long0000001",
            "title": "A long talk",
            "channel": "Talk Channel",
            "durationSec": 7200,
            "at": "2026-01-05T08:00:00.000Z",
        },
        "output": {
            "outputLanguage": "en",
            "headline": "Rome lasted through taxes",
            "tldr": "Taxes paid for the state.",
            "topics": ["history"],
            "outline": [{"notes": "secret notes"}],
            "timeline": [{"startSec": 60, "title": "Taxes"}],
            "sections": [
                {
                    "heading": "Taxes held the state together",
                    "startSec": 60,
                    "anchor": "secret",
                    "blocks": [
                        {
                            "kind": "paragraph",
                            "lead": None,
                            "text": "The census made wealth visible. " * 20,
                            "secs": [65, 900],
                            "items": [],
                        }
                    ],
                }
            ],
            "takeaways": [{"text": "Taxes funded the army.", "startSec": 900, "anchor": "secret"}],
            "openQuestions": [],
            "disagreements": [],
            "quotes": [],
        },
    }


def write_source(folder: Path, *summaries: dict[str, Any]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for summary in summaries:
        (folder / f"{summary['meta']['videoId']}.json").write_text(json.dumps(summary), encoding="utf-8")
    return folder
