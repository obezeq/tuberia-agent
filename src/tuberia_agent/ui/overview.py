"""What the page says about the library before anyone asks."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from tuberia_agent.domain.evidence import LibraryInfo, Video


@dataclass(frozen=True)
class LibraryOverview:
    info: LibraryInfo
    videos: tuple[Video, ...] = ()
    chapters: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    """Where the chapters of a video start, in seconds, by YouTube id. A bar without them is drawn whole."""
