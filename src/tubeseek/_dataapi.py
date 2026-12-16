"""Official YouTube Data API v3 backend (used when an ``api_key`` is supplied)."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .errors import (
    APIError,
    InvalidAPIKeyError,
    NotFoundError,
    QuotaExceededError,
    RateLimitError,
)
from .filters import (
    FEATURE_ALIASES,
    encode_search_params,
    normalize_date,
    normalize_duration,
    normalize_sort,
    normalize_type,
)
from .models import Channel, Playlist, Thumbnail, Video
from .utils import (
    humanize_time_ago,
    parse_iso_datetime,
    parse_iso_duration,
)

API_BASE = "https://www.googleapis.com/youtube/v3"

_ORDER_MAP = {
    "relevance": "relevance",
    "popularity": "viewCount",
}

_TYPE_MAP = {
    "all": None,
    "video": "video",
    "channel": "channel",
    "playlist": "playlist",
    "movie": "video",
    "shorts": "video",
}

_DATE_WINDOWS = {
    "hour": timedelta(hours=1),
    "today": timedelta(days=1),
    "week": timedelta(days=7),
    "month": timedelta(days=30),
    "year": timedelta(days=365),
}


def _int_or_none(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _thumbnails_from_api(thumbnails: Optional[dict]) -> List[Thumbnail]:
    result = []
    for entry in (thumbnails or {}).values():
        if isinstance(entry, dict) and entry.get("url"):
            result.append(
                Thumbnail(url=entry["url"], width=entry.get("width"), height=entry.get("height"))
            )
    result.sort(key=lambda t: (t.width or 0) * (t.height or 0))
    return result


def video_from_api(item: dict) -> Video:
    """Convert a Data API ``video`` resource into a :class:`Video`."""
    snippet = item.get("snippet") or {}
    content = item.get("contentDetails") or {}
    stats = item.get("statistics") or {}

    views = _int_or_none(stats.get("viewCount"))
    published_at = parse_iso_datetime(snippet.get("publishedAt"))
    live_state = snippet.get("liveBroadcastContent") or "none"

    return Video(
        id=item.get("id") or "",
        title=snippet.get("title") or "",
        channel=Channel(
            id=snippet.get("channelId"),
            title=snippet.get("channelTitle") or "",
        )
        if (snippet.get("channelId") or snippet.get("channelTitle"))
        else None,
        thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
        duration=parse_iso_duration(content.get("duration")),
        views=views,
        views_text=f"{views:,} views" if views is not None else None,
        published_at=published_at,
        published_text=humanize_time_ago(published_at),
        description=snippet.get("description"),
        is_live=live_state == "live",
        is_upcoming=live_state == "upcoming",
        keywords=list(snippet.get("tags") or []),
        like_count=_int_or_none(stats.get("likeCount")),
        raw=item,
    )


def channel_from_api(item: dict) -> Channel:
    """Convert a Data API ``channel`` resource into a :class:`Channel`."""
    snippet = item.get("snippet") or {}
    stats = item.get("statistics") or {}

    custom_url = snippet.get("customUrl") or ""
    handle = None
    if custom_url:
        handle = custom_url if custom_url.startswith("@") else f"@{custom_url}"

    subscribers = None
    if not stats.get("hiddenSubscriberCount", False):
        subscribers = _int_or_none(stats.get("subscriberCount"))
    video_count = _int_or_none(stats.get("videoCount"))

    return Channel(
        id=item.get("id"),
        title=snippet.get("title") or "",
        handle=handle,
        thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
        description=snippet.get("description"),
        subscribers=subscribers,
        subscribers_text=f"{subscribers:,} subscribers" if subscribers is not None else None,
        video_count=video_count,
        video_count_text=f"{video_count:,} videos" if video_count is not None else None,
        raw=item,
    )


def playlist_from_api(item: dict) -> Playlist:
    """Convert a Data API ``playlist`` resource into a :class:`Playlist`."""
    snippet = item.get("snippet") or {}
    content = item.get("contentDetails") or {}
    count = _int_or_none(content.get("itemCount"))
    published_at = parse_iso_datetime(snippet.get("publishedAt"))

    return Playlist(
        id=item.get("id") or "",
        title=snippet.get("title") or "",
        channel=Channel(id=snippet.get("channelId"), title=snippet.get("channelTitle") or "")
        if (snippet.get("channelId") or snippet.get("channelTitle"))
        else None,
        thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
        video_count=count,
        video_count_text=f"{count:,} videos" if count is not None else None,
        updated_text=humanize_time_ago(published_at),
        description=snippet.get("description"),
        raw=item,
    )


def _search_item_from_api(item: dict) -> Optional[Any]:
    """Convert one ``search.list`` result into a Video / Channel / Playlist."""
    identifiers = item.get("id") or {}
    snippet = item.get("snippet") or {}

    if identifiers.get("videoId"):
        published_at = parse_iso_datetime(snippet.get("publishedAt"))
        live_state = snippet.get("liveBroadcastContent") or "none"
        return Video(
            id=identifiers["videoId"],
            title=snippet.get("title") or "",
            channel=Channel(id=snippet.get("channelId"), title=snippet.get("channelTitle") or "")
            if (snippet.get("channelId") or snippet.get("channelTitle"))
            else None,
            thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
            published_at=published_at,
            published_text=humanize_time_ago(published_at),
            description=snippet.get("description"),
            is_live=live_state == "live",
            is_upcoming=live_state == "upcoming",
            raw=item,
        )

    if identifiers.get("channelId"):
        return Channel(
            id=identifiers["channelId"],
            title=snippet.get("title") or "",
            thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
            description=snippet.get("description"),
            raw=item,
        )

    if identifiers.get("playlistId"):
        return Playlist(
            id=identifiers["playlistId"],
            title=snippet.get("title") or "",
            channel=Channel(id=snippet.get("channelId"), title=snippet.get("channelTitle") or "")
            if (snippet.get("channelId") or snippet.get("channelTitle"))
            else None,
            thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
            description=snippet.get("description"),
            raw=item,
        )

    return None


class DataAPIBackend:
    """Thin synchronous wrapper around the YouTube Data API v3."""

    def __init__(
        self,
        api_key: str,
        *,
        language: str = "en",
        region: str = "US",
        timeout: float = 10.0,
        max_retries: int = 3,
        retry_backoff: float = 0.5,
        http_client: Optional[httpx.Client] = None,
    ):
        self.api_key = api_key
        self.language = language
        self.region = region
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=timeout,
            headers={"Accept": "application/json"},
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    # ------------------------------------------------------------------ transport

    def _get(self, endpoint: str, params: Dict[str, Any]) -> dict:
        query = {"key": self.api_key, **{k: v for k, v in params.items() if v is not None}}
        url = f"{API_BASE}/{endpoint}"
        attempt = 0
        while True:
            try:
                response = self._client.get(url, params=query)
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise APIError(f"Could not reach the YouTube Data API: {exc}") from exc
            else:
                if response.status_code < 400:
                    return response.json()
                if response.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    pass
                else:
                    self._raise_for_status(response)
            attempt += 1
            time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
        raise APIError("unreachable")  # pragma: no cover

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        reasons: List[str] = []
        message = f"YouTube Data API request failed with HTTP {response.status_code}"
        try:
            error = (response.json() or {}).get("error") or {}
            for entry in error.get("errors") or []:
                if isinstance(entry, dict) and entry.get("reason"):
                    reasons.append(entry["reason"])
            for detail in error.get("details") or []:
                if isinstance(detail, dict) and detail.get("reason"):
                    reasons.append(detail["reason"])
            if error.get("message"):
                message = f"{message}: {error['message']}"
        except ValueError:
            pass

        status = response.status_code
        reason = reasons[0] if reasons else None
        if any(r in ("quotaExceeded", "dailyLimitExceeded", "RATE_LIMIT_EXCEEDED") for r in reasons):
            raise QuotaExceededError(message, status_code=status, reason=reason)
        if any(
            r in ("keyInvalid", "keyExpired", "ipRefererBlocked", "accessNotConfigured", "API_KEY_INVALID")
            for r in reasons
        ):
            raise InvalidAPIKeyError(message, status_code=status, reason=reason)
        if any(r in ("rateLimitExceeded", "userRateLimitExceeded") for r in reasons) or status == 429:
            raise RateLimitError(message, status_code=status, url=str(response.request.url))
        raise APIError(message, status_code=status, reason=reason)

    # ------------------------------------------------------------------ helpers

    def _enrich_videos(self, items: List[Any]) -> None:
        """Fill duration / views / likes / keywords for Video items using ``videos.list``."""
        videos = [item for item in items if isinstance(item, Video)]
        if not videos:
            return
        ids = [video.id for video in videos[:50]]
        data = self._get(
            "videos",
            {"part": "snippet,contentDetails,statistics", "id": ",".join(ids), "maxResults": 50},
        )
        by_id = {entry.get("id"): entry for entry in data.get("items") or []}
        for video in videos:
            entry = by_id.get(video.id)
            if not entry:
                continue
            enriched = video_from_api(entry)
            video.duration = enriched.duration
            video.views = enriched.views
            video.views_text = enriched.views_text
            video.like_count = enriched.like_count
            if enriched.published_at is not None:
                video.published_at = enriched.published_at
                video.published_text = enriched.published_text
            if enriched.keywords:
                video.keywords = enriched.keywords
            if enriched.description:
                video.description = enriched.description
            video.is_live = video.is_live or enriched.is_live
            video.is_upcoming = video.is_upcoming or enriched.is_upcoming
            video.raw = entry

    # ------------------------------------------------------------------ public operations

    def search_page(
        self,
        query: str,
        *,
        type: str = "all",
        sort: str = "relevance",
        date: Optional[str] = None,
        duration: Optional[str] = None,
        features: Optional[List[str]] = None,
        enrich: bool = True,
        page_token: Optional[str] = None,
    ) -> Tuple[List[Any], Optional[str], Optional[int]]:
        # Re-use the Innertube encoder for validation/normalisation (unknown values raise).
        encode_search_params(type=type, sort=sort, date=date, duration=duration, features=features)
        type_name = normalize_type(type)
        sort_name = normalize_sort(sort)
        date_name = normalize_date(date)
        duration_name = normalize_duration(duration)

        params: Dict[str, Any] = {
            "part": "snippet",
            "maxResults": 50,
            "q": query,
            "regionCode": self.region,
            "relevanceLanguage": self.language,
        }
        if page_token:
            params["pageToken"] = page_token

        api_type = _TYPE_MAP[type_name]
        if api_type:
            params["type"] = api_type
        if sort_name != "relevance":
            params["order"] = _ORDER_MAP[sort_name]
        if duration_name:
            params["videoDuration"] = duration_name
        elif type_name == "shorts":
            params["videoDuration"] = "short"

        if date_name:
            published_after = datetime.now(timezone.utc) - _DATE_WINDOWS[date_name]
            params["publishedAfter"] = published_after.strftime("%Y-%m-%dT%H:%M:%SZ")

        normalised = {
            FEATURE_ALIASES.get(str(f).strip().lower().replace("-", "_"), str(f).strip().lower().replace("-", "_"))
            for f in (features or [])
        }
        if "live" in normalised:
            params["eventType"] = "live"
        if normalised & {"hd", "4k"}:
            params["videoDefinition"] = "high"

        data = self._get("search", params)
        items = [
            item
            for item in (_search_item_from_api(entry) for entry in data.get("items") or [])
            if item is not None
        ]
        if enrich and api_type in (None, "video"):
            self._enrich_videos(items)

        next_token = data.get("nextPageToken")
        total = (data.get("pageInfo") or {}).get("totalResults")
        return items, next_token, _int_or_none(total)

    def video(self, video_id: str) -> Video:
        data = self._get(
            "videos",
            {"part": "snippet,contentDetails,statistics", "id": video_id},
        )
        items = data.get("items") or []
        if not items:
            raise NotFoundError(f"Video {video_id!r} was not found (it may be private or deleted).")
        return video_from_api(items[0])

    def channel(self, kind: str, value: str) -> Channel:
        params: Dict[str, Any] = {"part": "snippet,statistics,contentDetails,brandingSettings"}

        if kind == "id":
            params["id"] = value
        elif kind == "handle":
            params["forHandle"] = value.lstrip("@")
        elif kind == "path":
            name = value.rstrip("/").split("/")[-1]
            if value.startswith("/user/"):
                params["forUsername"] = name
            else:
                params["forHandle"] = name
        else:
            items, _, _ = self.search_page(value, type="channel", enrich=False)
            channels = [item for item in items if isinstance(item, Channel) and item.id]
            if not channels:
                raise NotFoundError(f"No channel found for {value!r}.")
            return self.channel("id", channels[0].id)

        data = self._get("channels", params)
        entries = data.get("items") or []

        if not entries and kind == "path":
            # Custom /c/ names are not handles; fall back to a channel search.
            query = value.rstrip("/").split("/")[-1]
            items, _, _ = self.search_page(query, type="channel", enrich=False)
            channels = [item for item in items if isinstance(item, Channel) and item.id]
            if channels:
                return self.channel("id", channels[0].id)

        if not entries:
            raise NotFoundError(f"Channel {value!r} was not found.")
        return channel_from_api(entries[0])

    def playlist_page(
        self, playlist_id: str, page_token: Optional[str] = None, *, enrich: bool = True
    ) -> Tuple[List[Video], Optional[str]]:
        params: Dict[str, Any] = {
            "part": "snippet,contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50,
        }
        if page_token:
            params["pageToken"] = page_token
        data = self._get("playlistItems", params)

        videos: List[Video] = []
        for entry in data.get("items") or []:
            snippet = entry.get("snippet") or {}
            content = entry.get("contentDetails") or {}
            video_id = content.get("videoId") or (snippet.get("resourceId") or {}).get("videoId")
            if not video_id:
                continue
            published_at = parse_iso_datetime(
                content.get("videoPublishedAt") or snippet.get("publishedAt")
            )
            videos.append(
                Video(
                    id=video_id,
                    title=snippet.get("title") or "",
                    channel=Channel(
                        id=snippet.get("videoOwnerChannelId") or snippet.get("channelId"),
                        title=snippet.get("videoOwnerChannelTitle") or snippet.get("channelTitle") or "",
                    ),
                    thumbnails=_thumbnails_from_api(snippet.get("thumbnails")),
                    published_at=published_at,
                    published_text=humanize_time_ago(published_at),
                    playlist_id=playlist_id,
                    index=_int_or_none(snippet.get("position")),
                    raw=entry,
                )
            )
        if enrich:
            self._enrich_videos(videos)
        return videos, data.get("nextPageToken")

    def playlist(self, playlist_id: str, *, enrich: bool = True) -> Playlist:
        data = self._get("playlists", {"part": "snippet,contentDetails", "id": playlist_id})
        entries = data.get("items") or []
        if not entries:
            raise NotFoundError(f"Playlist {playlist_id!r} was not found.")
        playlist = playlist_from_api(entries[0])
        playlist.videos, playlist.continuation = self.playlist_page(playlist_id, None, enrich=enrich)
        playlist._next_index = len(playlist.videos)
        return playlist

    def trending(
        self, region: Optional[str] = None, page_token: Optional[str] = None
    ) -> Tuple[List[Video], Optional[str]]:
        params: Dict[str, Any] = {
            "part": "snippet,contentDetails,statistics",
            "chart": "mostPopular",
            "maxResults": 50,
            "regionCode": region or self.region,
        }
        if page_token:
            params["pageToken"] = page_token
        data = self._get("videos", params)
        videos = [video_from_api(entry) for entry in data.get("items") or []]
        return videos, data.get("nextPageToken")
