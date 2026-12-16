"""Synchronous client: :class:`TubeSeek`."""

from __future__ import annotations

import re
import time
from typing import Any, Iterable, List, Optional, Tuple

import httpx

from ._dataapi import DataAPIBackend
from .errors import (
    BackendNotSupportedError,
    ConfigurationError,
    HTTPError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    RateLimitError,
    VideoUnavailableError,
)
from .filters import encode_search_params
from .models import Channel, Page, Playlist, SearchResults, Video
from .parsing import (
    parse_channel_browse,
    parse_channel_items,
    parse_oembed,
    parse_playlist_browse,
    parse_player,
    parse_related_response,
    parse_search_response,
    parse_suggestions,
)
from .utils import extract_playlist_id, extract_video_id, parse_channel_ref

INNERTUBE_BASE = "https://www.youtube.com/youtubei/v1"
YOUTUBE_BASE = "https://www.youtube.com"
SUGGEST_URL = "https://suggestqueries-clients6.youtube.com/complete/search"
OEMBED_URL = "https://www.youtube.com/oembed"
INNERTUBE_CLIENT_VERSION = "2.20240726.00.00"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# ``params`` values for the tabs of a channel page (base64 protobuf understood by /browse).
CHANNEL_TAB_PARAMS = {
    "videos": "EgZ2aWRlb3PyBgQKAjoA",
    "shorts": "EgZzaG9ydHPyBgUKA5oBAA==",
    "playlists": "EglwbGF5bGlzdHPyBgQKAkIA",
}

_RETRY_STATUSES = (429, 500, 502, 503, 504)
_CANONICAL_CHANNEL_RE = re.compile(
    r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"'
)
_VALID_BACKENDS = ("auto", "innertube", "dataapi")


def _filter_shorts(items: List[Any], include_shorts: bool) -> List[Any]:
    if include_shorts:
        return items
    return [item for item in items if not (isinstance(item, Video) and item.is_short)]


class TubeSeek:
    """Search YouTube — videos, channels, playlists, shorts, suggestions and more.

    By default the client talks to YouTube's public web ("Innertube") endpoints, so **no API key
    is required**. Pass ``api_key=...`` to switch to the official YouTube Data API v3 for the
    operations it supports (search, video, channel, playlist, trending); keyless helper endpoints
    (suggestions, related videos, channel tabs) keep working the same way.

    Args:
        api_key: Optional YouTube Data API v3 key.
        backend: ``"auto"`` (default: Data API when ``api_key`` is given, otherwise Innertube),
            ``"innertube"`` or ``"dataapi"``.
        language: Content language (``hl``), e.g. ``"en"``, ``"si"``, ``"ja"``.
        region: Content region (``gl``), e.g. ``"US"``, ``"LK"``, ``"GB"``.
        timeout: Per-request timeout in seconds.
        max_retries: Retries for transient failures (5xx, 429, network errors).
        retry_backoff: Base delay in seconds for exponential backoff.
        user_agent: Override the ``User-Agent`` header.
        http_client: Optional custom :class:`httpx.Client` (useful for proxies or tests).

    Example:
        >>> from tubeseek import TubeSeek
        >>> yt = TubeSeek()
        >>> results = yt.search("lofi hip hop", limit=10)
        >>> for video in results.videos:
        ...     print(video.title, video.url)
    """

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        backend: str = "auto",
        language: str = "en",
        region: str = "US",
        timeout: float = 10.0,
        max_retries: int = 3,
        retry_backoff: float = 0.5,
        user_agent: Optional[str] = None,
        http_client: Optional[httpx.Client] = None,
    ):
        if backend not in _VALID_BACKENDS:
            raise InvalidInputError(f"backend must be one of {_VALID_BACKENDS}, got {backend!r}")
        if backend == "dataapi" and not api_key:
            raise ConfigurationError(
                "backend='dataapi' requires api_key=... (a YouTube Data API v3 key). "
                "Omit both to use the keyless default backend."
            )
        if max_retries < 0:
            raise InvalidInputError("max_retries must be >= 0")

        self.api_key = api_key
        self.language = language
        self.region = region
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self.user_agent = user_agent or DEFAULT_USER_AGENT

        if backend == "auto":
            self.backend = "dataapi" if api_key else "innertube"
        else:
            self.backend = backend

        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=self._default_headers(),
        )
        self._api: Optional[DataAPIBackend] = None
        if self.backend == "dataapi" and api_key:
            self._api = DataAPIBackend(
                api_key,
                language=language,
                region=region,
                timeout=timeout,
                max_retries=max_retries,
                retry_backoff=retry_backoff,
                http_client=http_client,
            )
        self._channel_id_cache: dict = {}

    # ------------------------------------------------------------------ lifecycle / transport

    def _default_headers(self) -> dict:
        return {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": f"{self.language},en;q=0.8",
            "Content-Type": "application/json",
            "Origin": YOUTUBE_BASE,
            "Referer": f"{YOUTUBE_BASE}/",
        }

    def close(self) -> None:
        """Release network resources (safe to call multiple times)."""
        if self._owns_http:
            self._http.close()
        if self._api is not None:
            self._api.close()

    def __enter__(self) -> "TubeSeek":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def _context(self) -> dict:
        return {
            "client": {
                "clientName": "WEB",
                "clientVersion": INNERTUBE_CLIENT_VERSION,
                "hl": self.language,
                "gl": self.region,
                "userAgent": self.user_agent,
                "originalUrl": f"{YOUTUBE_BASE}/",
                "platform": "DESKTOP",
            }
        }

    def _sleep(self, attempt: int) -> None:
        time.sleep(min(self.retry_backoff * (2 ** attempt), 30.0))

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """HTTP request with retries for transient failures."""
        attempt = 0
        while True:
            try:
                response = self._http.request(method, url, **kwargs)
            except httpx.TransportError as exc:
                if attempt >= self.max_retries:
                    raise NetworkError(f"Request to {url} failed: {exc}") from exc
            else:
                if response.status_code < 400:
                    return response
                if response.status_code in _RETRY_STATUSES and attempt < self.max_retries:
                    pass
                else:
                    if response.status_code == 429:
                        raise RateLimitError(
                            f"YouTube rate-limited the request (HTTP 429) for {url}",
                            status_code=429,
                            url=url,
                        )
                    raise HTTPError(
                        f"Request to {url} failed with HTTP {response.status_code}",
                        status_code=response.status_code,
                        url=url,
                    )
            attempt += 1
            self._sleep(attempt - 1)
        raise NetworkError("unreachable")  # pragma: no cover

    def _get(self, url: str, params: Optional[dict] = None) -> httpx.Response:
        return self._request("GET", url, params=params)

    def _post(self, endpoint: str, body: dict) -> dict:
        payload = {"context": self._context(), **body}
        response = self._request("POST", f"{INNERTUBE_BASE}/{endpoint}?prettyPrint=false", json=payload)
        try:
            return response.json()
        except ValueError as exc:
            raise HTTPError(
                f"YouTube returned a non-JSON response for /{endpoint}",
                status_code=response.status_code,
                url=str(response.request.url),
            ) from exc

    @staticmethod
    def _expand(page: Page, limit: Optional[int]):
        if limit is None:
            return page
        if limit < 0:
            raise InvalidInputError("limit must be >= 0")
        page._expand(limit)
        return page

    # ------------------------------------------------------------------ search

    def search(
        self,
        query: str,
        *,
        type: str = "all",
        sort: str = "relevance",
        date: Optional[str] = None,
        duration: Optional[str] = None,
        features: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        include_shorts: bool = True,
        enrich: bool = True,
    ) -> SearchResults:
        """Search YouTube for ``query``.

        Args:
            query: Search keywords.
            type: ``"all"``, ``"video"``, ``"channel"``, ``"playlist"``, ``"movie"`` or
                ``"shorts"``.
            sort: ``"relevance"`` or ``"popularity"`` (alias: ``"views"`` / ``"view_count"``).
            date: Upload-date window: ``"hour"``, ``"today"``, ``"week"``, ``"month"`` or
                ``"year"``.
            duration: ``"short"`` (under 3 min), ``"medium"`` (3–20 min) or ``"long"``
                (over 20 min).
            features: Any of ``"hd"``, ``"4k"``, ``"subtitles"``, ``"cc"``, ``"live"``,
                ``"creative_commons"``, ``"3d"``, ``"360"``, ``"hdr"``, ``"vr180"``,
                ``"location"``, ``"purchased"``.
            limit: Maximum number of results to collect (auto-paginates). ``None`` returns the
                first page (~20 results) and lets you call :meth:`SearchResults.next_page`.
            include_shorts: Set to ``False`` to drop Shorts from the results.
            enrich: Data API backend only — fetch durations / exact view counts for videos
                with one extra (cheap) request.

        Returns:
            A :class:`SearchResults` page. Use ``.videos``, ``.channels``, ``.playlists``,
            ``.shorts`` or iterate over all items.
        """
        if not isinstance(query, str) or not query.strip():
            raise InvalidInputError("query must be a non-empty string")
        if limit is not None and limit < 0:
            raise InvalidInputError("limit must be >= 0")
        query = query.strip()
        if features is None:
            feature_list = None
        elif isinstance(features, str):
            feature_list = [features]
        else:
            feature_list = list(features)

        if self.backend == "dataapi" and self._api is not None:
            api = self._api

            def fetch(token: Optional[str]) -> SearchResults:
                items, next_token, estimated = api.search_page(
                    query,
                    type=type,
                    sort=sort,
                    date=date,
                    duration=duration,
                    features=feature_list,
                    enrich=enrich,
                    page_token=token,
                )
                items = _filter_shorts(items, include_shorts)
                return SearchResults(
                    items, continuation=next_token, estimated=estimated, fetch_next=fetch
                )

            page = fetch(None)
        else:
            params = encode_search_params(
                type=type, sort=sort, date=date, duration=duration, features=feature_list
            )

            def fetch(token: Optional[str]) -> SearchResults:
                body: dict = {"continuation": token} if token else {"query": query}
                if not token and params:
                    body["params"] = params
                data = self._post("search", body)
                items, next_token, estimated = parse_search_response(data)
                items = _filter_shorts(items, include_shorts)
                return SearchResults(
                    items, continuation=next_token, estimated=estimated, fetch_next=fetch
                )

            page = fetch(None)

        return self._expand(page, limit)  # type: ignore[return-value]

    def search_videos(
        self,
        query: str,
        *,
        sort: str = "relevance",
        date: Optional[str] = None,
        duration: Optional[str] = None,
        features: Optional[Iterable[str]] = None,
        limit: Optional[int] = None,
        include_shorts: bool = True,
        enrich: bool = True,
    ) -> SearchResults:
        """Search only videos. See :meth:`search` for the arguments."""
        return self.search(
            query,
            type="video",
            sort=sort,
            date=date,
            duration=duration,
            features=features,
            limit=limit,
            include_shorts=include_shorts,
            enrich=enrich,
        )

    def search_channels(
        self, query: str, *, limit: Optional[int] = None, enrich: bool = True
    ) -> SearchResults:
        """Search only channels. See :meth:`search` for the arguments."""
        return self.search(query, type="channel", limit=limit, enrich=enrich)

    def search_playlists(
        self, query: str, *, limit: Optional[int] = None, enrich: bool = True
    ) -> SearchResults:
        """Search only playlists. See :meth:`search` for the arguments."""
        return self.search(query, type="playlist", limit=limit, enrich=enrich)

    def suggest(
        self, query: str, *, language: Optional[str] = None, region: Optional[str] = None
    ) -> List[str]:
        """Return YouTube's search-box autocomplete suggestions for ``query``."""
        if not isinstance(query, str) or not query.strip():
            raise InvalidInputError("query must be a non-empty string")
        response = self._get(
            SUGGEST_URL,
            params={
                "client": "youtube",
                "ds": "yt",
                "hl": language or self.language,
                "gl": region or self.region,
                "q": query.strip(),
            },
        )
        return parse_suggestions(response.text)

    # ------------------------------------------------------------------ videos

    def video(self, video: str) -> Video:
        """Fetch full details for a video (id or URL): description, keywords, exact dates, likes."""
        video_id = extract_video_id(video)
        if self.backend == "dataapi" and self._api is not None:
            return self._api.video(video_id)

        data = self._post(
            "player", {"videoId": video_id, "contentCheckOk": True, "racyCheckOk": True}
        )
        parsed = parse_player(data, video_id)
        if parsed is not None:
            return parsed

        reason = ((data.get("playabilityStatus") or {}).get("reason")) or "Video unavailable"
        try:
            response = self._get(
                OEMBED_URL,
                params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            )
            return parse_oembed(response.json(), video_id)
        except (HTTPError, ValueError) as exc:
            raise VideoUnavailableError(f"{reason} (video id: {video_id})") from exc

    def related(
        self, video: str, *, limit: Optional[int] = None, include_shorts: bool = False
    ) -> Page:
        """Fetch the related videos shown next to ``video`` (id or URL)."""
        video_id = extract_video_id(video)

        def fetch(token: Optional[str]) -> Page:
            body = {"continuation": token} if token else {"videoId": video_id}
            data = self._post("next", body)
            videos, next_token = parse_related_response(data)
            if not include_shorts:
                videos = [item for item in videos if not item.is_short]
            return Page(videos, continuation=next_token, fetch_next=fetch)

        return self._expand(fetch(None), limit)  # type: ignore[return-value]

    # ------------------------------------------------------------------ channels

    def _resolve_channel_id(self, kind: str, value: str) -> str:
        if kind == "id":
            return value
        cache_key = f"{kind}:{value}"
        cached = self._channel_id_cache.get(cache_key)
        if cached:
            return cached

        if kind in ("handle", "path"):
            path = value if value.startswith("/") else f"/{value}"
            try:
                response = self._get(f"{YOUTUBE_BASE}{path}")
                match = _CANONICAL_CHANNEL_RE.search(response.text)
                if match:
                    self._channel_id_cache[cache_key] = match.group(1)
                    return match.group(1)
            except (HTTPError, NetworkError):
                pass

        query = value.lstrip("@").strip("/").split("/")[-1] if kind != "query" else value
        results = self.search_channels(query, limit=3)
        for item in results.items:
            if isinstance(item, Channel) and item.id:
                self._channel_id_cache[cache_key] = item.id
                return item.id
        raise NotFoundError(f"Could not resolve {value!r} to a YouTube channel.")

    def channel(self, channel: str) -> Channel:
        """Fetch a channel by id (``UC...``), handle (``@name``), URL or channel name."""
        kind, value = parse_channel_ref(channel)
        if self.backend == "dataapi" and self._api is not None:
            return self._api.channel(kind, value)

        channel_id = self._resolve_channel_id(kind, value)
        data = self._post("browse", {"browseId": channel_id})
        parsed = parse_channel_browse(data, channel_id)
        if not parsed.title:
            raise NotFoundError(f"Channel {channel!r} was not found.")
        return parsed

    def _channel_tab(
        self, channel: str, kind: str, limit: Optional[int]
    ) -> Page:
        channel_id = self._resolve_channel_id(*parse_channel_ref(channel))

        def fetch(token: Optional[str]) -> Page:
            if token:
                data = self._post("browse", {"continuation": token})
            else:
                data = self._post(
                    "browse", {"browseId": channel_id, "params": CHANNEL_TAB_PARAMS[kind]}
                )
            items, next_token = parse_channel_items(data, kind)
            return Page(items, continuation=next_token, fetch_next=fetch)

        return self._expand(fetch(None), limit)  # type: ignore[return-value]

    def channel_videos(self, channel: str, *, limit: Optional[int] = None) -> Page:
        """Videos uploaded by a channel (paginated :class:`Page` of :class:`Video`)."""
        return self._channel_tab(channel, "videos", limit)

    def channel_shorts(self, channel: str, *, limit: Optional[int] = None) -> Page:
        """Shorts uploaded by a channel (paginated :class:`Page` of :class:`Video`)."""
        return self._channel_tab(channel, "shorts", limit)

    def channel_playlists(self, channel: str, *, limit: Optional[int] = None) -> Page:
        """Public playlists of a channel (paginated :class:`Page` of :class:`Playlist`)."""
        return self._channel_tab(channel, "playlists", limit)

    # ------------------------------------------------------------------ playlists

    def playlist(
        self, playlist: str, *, limit: Optional[int] = None, enrich: bool = True
    ) -> Playlist:
        """Fetch a playlist (id or URL) with its videos.

        By default the first page of videos (~100 items on the keyless backend, 50 on the Data
        API) is loaded; pass ``limit`` to auto-paginate, or call :meth:`Playlist.next_page`.
        """
        playlist_id = extract_playlist_id(playlist)

        if self.backend == "dataapi" and self._api is not None:
            api = self._api
            initial = api.playlist(playlist_id, enrich=enrich)

            def fetch(token: Optional[str], start_index: int, template: Playlist) -> Playlist:
                videos, next_token = api.playlist_page(playlist_id, token, enrich=enrich)
                for offset, video in enumerate(videos):
                    video.playlist_id = playlist_id
                    video.index = start_index + offset
                page = Playlist(
                    id=template.id,
                    title=template.title,
                    channel=template.channel,
                    thumbnails=list(template.thumbnails),
                    video_count=template.video_count,
                    video_count_text=template.video_count_text,
                    views=template.views,
                    views_text=template.views_text,
                    updated_text=template.updated_text,
                    description=template.description,
                    videos=videos,
                    continuation=next_token,
                    _next_index=start_index + len(videos),
                    raw=template.raw,
                )
                page._fetch_next = lambda tok, start, _t=page: fetch(tok, start, _t)
                return page

            initial._fetch_next = lambda tok, start, _t=initial: fetch(tok, start, _t)
            result = initial
        else:

            def fetch(token: Optional[str], start_index: int, template: Optional[Playlist]) -> Playlist:
                if token:
                    data = self._post("browse", {"continuation": token})
                else:
                    data = self._post("browse", {"browseId": f"VL{playlist_id}"})
                page = parse_playlist_browse(
                    data, playlist_id, start_index=start_index, template=template
                )
                page._fetch_next = lambda tok, start, _t=page: fetch(tok, start, _t)
                return page

            result = fetch(None, 0, None)
            if not result.title and not result.videos and not result.continuation:
                raise NotFoundError(f"Playlist {playlist!r} was not found.")

        if limit is not None:
            if limit < 0:
                raise InvalidInputError("limit must be >= 0")
            videos = list(result.videos)
            page = result
            while len(videos) < limit and page.has_more:
                following = page.next_page()
                if following is None:
                    break
                videos.extend(following.videos)
                page = following
            result.videos = videos[:limit]
            result.continuation = page.continuation
            result._fetch_next = page._fetch_next
            result._next_index = page._next_index
        return result

    # ------------------------------------------------------------------ trending

    def trending(self, region: Optional[str] = None, *, limit: Optional[int] = None) -> Page:
        """Most popular videos for a region.

        Requires the official YouTube Data API backend (``TubeSeek(api_key="...")``): YouTube
        retired the keyless Trending feed, so this raises :class:`BackendNotSupportedError` on the
        Innertube backend.
        """
        if self.backend != "dataapi" or self._api is None:
            raise BackendNotSupportedError(
                "trending() needs the official YouTube Data API backend. Create the client with "
                "TubeSeek(api_key='YOUR_API_KEY') to use it — YouTube no longer exposes a keyless "
                "Trending feed."
            )
        api = self._api

        def fetch(token: Optional[str]) -> Page:
            items, next_token = api.trending(region or self.region, page_token=token)
            return Page(items, continuation=next_token, fetch_next=fetch)

        return self._expand(fetch(None), limit)  # type: ignore[return-value]
