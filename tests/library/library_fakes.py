"""A tiny invented library, and an embedder that needs no model."""

import datetime as dt
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from time import sleep
from typing import Any

import numpy as np
import uvicorn
from numpy.typing import NDArray

from tuberia_agent.data.bronze import BronzeVideo
from tuberia_agent.data.gold import Chunk, GoldLibrary, deep_link
from tuberia_agent.library.snapshot import SnapshotLibrary

EXAMPLES: dict[str, Any] = json.loads(
    Path(__file__).with_name("contract_examples.json").read_text(encoding="utf-8")
)
SNAPSHOT_DATE = dt.date(2026, 10, 24)
MODEL = "fake-embedder"
TOPICS = ("bridge", "tax", "bread")
BRIDGES, ROME, BREAD = "bridges0001", "romantaxes1", "breadbaking"


class TopicEmbedder:
    """One axis per topic: a text points at the topics it names."""

    model_name = MODEL

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        rows = np.array([[float(topic in text.lower()) for topic in TOPICS] for text in texts]) + 0.01
        unit: NDArray[np.float32] = (rows / np.linalg.norm(rows, axis=1, keepdims=True)).astype(np.float32)
        return unit


class BrokenEmbedder(TopicEmbedder):
    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        raise OSError("no network")


def _video(video_id: str, title: str, channel: str, day: int, **fields: Any) -> BronzeVideo:
    defaults: dict[str, Any] = {
        "video_id": video_id,
        "title": title,
        "channel": channel,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "duration_sec": 900,
        "language": "en",
        "summary_date": dt.date(2026, 10, day),
        "chapters": [],
        "sections": [],
        "takeaways": [],
        "open_questions": [],
        "disagreements": [],
        "quotes": [],
    }
    return BronzeVideo.model_validate(defaults | fields)


def videos() -> list[BronzeVideo]:
    return [
        _video(
            BRIDGES,
            "How a bridge stands",
            "Bridge Channel",
            21,
            headline="Arches push load into the ground",
            tldr="An arch carries load by compression. Stone suits a bridge that lasts.",
            topics=["bridges", "engineering"],
            chapters=[{"title": "Arches", "gist": "Why a bridge arch holds.", "start_sec": 5}],
            sections=[
                {
                    "heading": "Arches work by compression",
                    "start_sec": 10,
                    "blocks": [
                        {
                            "heading": "Load.",
                            "text": "Stone holds. A bridge uses that [10]. Steel pulls [95] [130].",
                            "moments": [],
                        },
                        {"heading": None, "text": "Engineers test every bridge.", "moments": [200, 210, 220]},
                    ],
                }
            ],
            takeaways=[{"text": "Arches turn weight into compression.", "start_sec": 12}],
            open_questions=[{"text": "How long will it last? [300]", "speaker": "Ana", "start_sec": 300}],
            disagreements=[
                {
                    "topic": "Stone or steel",
                    "positions": [
                        {"speaker": "Ana", "position": "Stone lasts longer [400]."},
                        {"speaker": "Luis", "position": "Steel is cheaper."},
                    ],
                    "resolved": "no",
                    "start_sec": 390,
                }
            ],
            quotes=[
                {"text": text, "speaker": "Ana", "start_sec": 2, "verbatim": exact, "verified": checked}
                for text, exact, checked in [
                    ("so it holds", True, True),
                    ("Stone lasts", False, True),
                    ("or maybe not", True, False),
                ]
            ],
        ),
        _video(
            ROME,
            "Why Rome lasted",
            "Talk Channel",
            24,
            headline="Rome lasted through taxes",
            tldr="Taxes paid for the state.",
            topics=["history"],
            takeaways=[{"text": "A steady tax funded the army.", "start_sec": 60}],
        ),
        _video(
            BREAD,
            "Bread at home",
            "Talk Channel",
            10,
            headline="Cold dough tastes better",
            tldr="Bread needs time.",
            topics=["baking"],
            takeaways=[{"text": "Let bread rest overnight.", "start_sec": 70}],
        ),
    ]


def gold() -> GoldLibrary:
    rows = [
        (BRIDGES, "section", "Arches work by compression", "A bridge uses pressure.", 10),
        (BRIDGES, "takeaway", None, "The bridge arch turns weight into compression.", 12),
        (BRIDGES, "section", None, "Engineers test every bridge for tax reasons.", 200),
        (BRIDGES, "quote", None, "a bridge, so it holds", 500),
        (ROME, "takeaway", None, "A steady tax funded the army.", 60),
        (BREAD, "takeaway", None, "Let bread rest overnight.", 70),
    ]
    channels = {video.video_id: (video.title, video.channel) for video in videos()}
    chunks = tuple(
        Chunk.model_validate(
            {
                "chunk_id": f"{video_id}:{i}",
                "passage_id": f"{video_id}:{i}",
                "video_id": video_id,
                "title": channels[video_id][0],
                "channel": channels[video_id][1],
                "kind": kind,
                "heading": heading,
                "speaker": None,
                "text": text,
                "start_sec": second,
                "moments": (second,),
                "deep_link": deep_link(video_id, second),
            }
        )
        for i, (video_id, kind, heading, text, second) in enumerate(rows)
    )
    return GoldLibrary(chunks, TopicEmbedder().embed([chunk.text for chunk in chunks]), MODEL)


def snapshot(embedder: TopicEmbedder | None = None) -> SnapshotLibrary:
    return SnapshotLibrary(videos(), gold(), SNAPSHOT_DATE, embedder)


@contextmanager
def http_server(app: Any, port: int = 0) -> Iterator[str]:
    """Serve an ASGI app on a local port, by default any free one."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        sleep(0.01)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
