"""tubeseek — search YouTube without an API key.

Quick start::

    from tubeseek import TubeSeek

    yt = TubeSeek()
    results = yt.search("lofi hip hop", limit=10)

    for video in results.videos:
        print(video.title, "—", video.channel_title, "—", video.url)

    videos = yt.search_videos("python tutorial", sort="view_count", limit=5)
    channels = yt.search_channels("lofi girl", limit=3)
    playlists = yt.search_playlists("lofi", limit=3)

    details = yt.video("QHGrpDSp-1Y")
    channel = yt.channel("@LofiGirl")
    playlist = yt.playlist("PLD4WCKZfeUfs", limit=25)
    suggestions = yt.suggest("lofi")

Async::

    from tubeseek import AsyncTubeSeek

    async with AsyncTubeSeek() as yt:
        results = await yt.search("lofi hip hop", limit=10)
"""

from __future__ import annotations

from ._version import __version__
from .aio import AsyncTubeSeek
from .client import TubeSeek
from .errors import (
    APIError,
    BackendNotSupportedError,
    ConfigurationError,
    HTTPError,
    InvalidAPIKeyError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    ParseError,
    QuotaExceededError,
    RateLimitError,
    TubeSeekError,
    VideoUnavailableError,
)
from .models import (
    AsyncPage,
    AsyncPlaylist,
    AsyncSearchResults,
    Channel,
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
    "Playlist",
    "Thumbnail",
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
    "ConfigurationError",
    "NotFoundError",
    "VideoUnavailableError",
    "HTTPError",
    "NetworkError",
    "RateLimitError",
    "ParseError",
    "APIError",
    "QuotaExceededError",
    "InvalidAPIKeyError",
    "BackendNotSupportedError",
]
