"""tubeseek — search YouTube without an API key.

Quick start::

    from tubeseek import TubeSeek

    with TubeSeek() as yt:
        results = yt.search("lofi hip hop", limit=10)

        results.videos      # regular videos
        results.live        # live / upcoming streams
        results.shorts      # Shorts
        results.playlists   # playlists (alias: .lists)
        results.channels    # channels (alias: .accounts)
        results.all         # everything, in YouTube's order

        video = yt.video("QHGrpDSp-1Y")
        print(video.title, video.timestamp, video.views, video.channel.title)

Async::

    from tubeseek import AsyncTubeSeek

    async with AsyncTubeSeek() as yt:
        results = await yt.search("lofi hip hop", limit=10)
        video = await yt.video("QHGrpDSp-1Y")
"""

from __future__ import annotations

from ._version import __version__
from .aio import AsyncTubeSeek
from .client import TubeSeek
from .errors import (
    HTTPError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    ParseError,
    RateLimitError,
    TubeSeekError,
    VideoUnavailableError,
)
from .models import (
    AsyncPage,
    AsyncPlaylist,
    AsyncSearchResults,
    Caption,
    Channel,
    ChannelLink,
    Page,
    Playlist,
    SearchResults,
    Thumbnail,
    Video,
)
from .utils import (
    extract_playlist_id,
    extract_video_id,
    format_duration,
    parse_channel_ref,
    parse_count,
    parse_duration,
)

__all__ = [
    "__version__",
    # clients
    "TubeSeek",
    "AsyncTubeSeek",
    # models
    "Video",
    "Channel",
    "ChannelLink",
    "Playlist",
    "Thumbnail",
    "Caption",
    "Page",
    "SearchResults",
    "AsyncPage",
    "AsyncSearchResults",
    "AsyncPlaylist",
    # helpers
    "extract_video_id",
    "extract_playlist_id",
    "parse_channel_ref",
    "parse_count",
    "parse_duration",
    "format_duration",
    # errors
    "TubeSeekError",
    "InvalidInputError",
    "NotFoundError",
    "VideoUnavailableError",
    "HTTPError",
    "NetworkError",
    "RateLimitError",
    "ParseError",
]
