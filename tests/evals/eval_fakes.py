"""Small builders shared by the evaluation tests."""

from tuberia_agent.domain.evidence import Passage, PassageKind, SearchHit, Video


def video(youtube_id: str) -> Video:
    return Video(video_id=f"id-{youtube_id}", youtube_id=youtube_id, title=youtube_id, channel="A channel")


def hit(youtube_id: str, *seconds: int | None) -> SearchHit:
    found = video(youtube_id)
    passages = [Passage(video=found, text="text", kind=PassageKind.SUMMARY, start_sec=s) for s in seconds]
    return SearchHit(video=found, passages=tuple(passages))
