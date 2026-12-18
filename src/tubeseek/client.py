"""Synchronous client: :class:`TubeSeek`."""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterable, List, Optional, Tuple

import httpx

from .errors import (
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
    parse_channel_about_token,
    parse_channel_browse,
    parse_channel_items,
    parse_channel_links,
    parse_comment_count,
    parse_oembed,
    parse_playlist_browse,
    parse_player,
    parse_related_response,
    parse_search_response,
    parse_suggestions,
    parse_watch_page,
)
from .utils import extract_playlist_id, extract_video_id, parse_channel_ref

INNERTUBE_BASE = "https://www.youtube.com/youtubei/v1"
YOUTUBE_BASE = "https://www.youtube.com"
WATCH_URL = f"{YOUTUBE_BASE}/watch"
SUGGEST_URL = "https://suggestqueries-clients6.youtube.com/complete/search"
OEMBED_URL = "https://www.youtube.com/oembed"
INNERTUBE_CLIENT_VERSION = "2.20240726.00.00"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
# Used only for the watch-page fallback: YouTube serves the full structured player data in the
# HTML (ytInitialPlayerResponse) to crawlers even when /player asks a browser to sign in.
WATCH_PAGE_USER_AGENT = (
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
)

# ``params`` values for the tabs of a channel page (base64 protobuf understood by /browse).
CHANNEL_TAB_PARAMS = {
    "videos": "EgZ2aWRlb3PyBgQKAjoA",
    "shorts": "EgZzaG9ydHPyBgUKA5oBAA==",
    "playlists": "EglwbGF5bGlzdHPyBgQKAkIA",
}

_RETRY_STATUSES = (429, 500, 502, 503, 504)
_CANONICAL_CHANNEL_RE = re.compile(
    r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']https?://(?:www\.)?youtube\.com/channel/(UC[\w-]{22})',
    re.IGNORECASE,
)
_CANONICAL_CHANNEL_RE_ALT = re.compile(
    r'<link[^>]+href=["\']https?://(?:www\.)?youtube\.com/channel/(UC[\w-]{22})["\'][^>]+rel=["\']canonical["\']',
    re.IGNORECASE,
)


def _filter_shorts(items: List[Any], include_shorts: bool) -> List[Any]:
    if include_shorts:
        return items
    return [item for item in items if not (isinstance(item, Video) and item.is_short)]


def _compact_text(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.casefold(), flags=re.UNICODE)


def _tokens(value: str) -> set:
    return {token for token in re.findall(r"\w+", value.casefold(), flags=re.UNICODE) if token}


def _normalize_handle(value: str) -> str:
    return value.strip().lstrip("@").casefold()


def _channel_matches_query(channel: Channel, query: str) -> bool:
    """Relevance check for plain-name channel lookup (token / compact-string match)."""
    cleaned = query.strip()
    if cleaned.startswith("@"):
        cleaned = cleaned[1:]
    q_compact = _compact_text(cleaned)
    if not q_compact:
        return False
    q_tokens = _tokens(cleaned)
    for candidate in (channel.title or "", channel.handle or ""):
        c_compact = _compact_text(candidate)
        if not c_compact:
            continue
        if q_compact == c_compact:
            return True
        c_tokens = _tokens(candidate)
        if q_tokens and q_tokens <= c_tokens:
            return True
        if c_tokens and c_tokens <= q_tokens and len(c_tokens) >= 2:
            return True
        shorter = min(len(q_compact), len(c_compact))
        longer = max(len(q_compact), len(c_compact))
        if (
            shorter >= 4
            and shorter >= 0.6 * longer
            and (q_compact in c_compact or c_compact in q_compact)
        ):
            return True
    return False


def _channel_ref_matches(channel: Channel, kind: str, value: str) -> bool:
    """Strict check for a handle or /c/ /user/ URL path resolved through channel search."""
    if kind == "handle":
        return bool(
            channel.handle and _normalize_handle(channel.handle) == _normalize_handle(value)
        )
    segment = value.rstrip("/").split("/")[-1].lstrip("@")
    if channel.handle and _normalize_handle(channel.handle) == _normalize_handle(segment):
        return True
    title_compact = _compact_text(channel.title or "")
    return bool(title_compact and title_compact == _compact_text(segment))


class TubeSeek:
    """Search YouTube and fetch video, channel and playlist metadata — no API key needed.

    The client talks to YouTube's public web (Innertube) endpoints, the same ones the YouTube
    website uses. No API key, account or quota is required.

    Args:
        language: Content language (``hl``), e.g. ``"en"``, ``"si"``, ``"ja"``.
        region: Content region (``gl``), e.g. ``"US"``, ``"LK"``, ``"GB"``.
        timeout: Per-request timeout in seconds.
        max_retries: Retries for transient failures (5xx, 429, network errors).
        retry_backoff: Base delay in seconds for exponential backoff.
        user_agent: Override the ``User-Agent`` header.
        http_client: Optional custom :class:`httpx.Client` (useful for proxies or tests).
        comment_counts: Fetch ``Video.comment_count`` for videos (default ``True``). YouTube's
            listing responses do not include comment counts, so this makes one extra ``/next``
            request per video (in parallel). Set to ``False`` to skip those requests.

    Example:
        >>> from tubeseek import TubeSeek
        >>> with TubeSeek() as yt:
        ...     results = yt.search("lofi hip hop", limit=10)
        ...     print(results.videos, results.live, results.playlists, results.channels)
        ...     video = yt.video("dQw4w9WgXcQ")
        ...     print(video.title, video.timestamp, video.channel.title)
    """

    def __init__(
        self,
        *,
        language: str = "en",
        region: str = "US",
        timeout: float = 10.0,
        max_retries: int = 3,
        retry_backoff: float = 0.5,
        user_agent: Optional[str] = None,
        http_client: Optional[httpx.Client] = None,
        comment_counts: bool = True,
    ):
        if max_retries < 0:
            raise InvalidInputError("max_retries must be >= 0")

        self.language = language
        self.region = region
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self.comment_counts = comment_counts

        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers=self._default_headers(),
        )
        self._channel_id_cache: dict = {}

    #lifecycle / transport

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

    #comment counts

    def _comment_count_for(self, video_id: str) -> Optional[int]:
        """Fetch a single video's comment count from its ``/next`` (watch-next) response."""
        try:
            data = self._post("next", {"videoId": video_id})
        except (HTTPError, NetworkError):
            return None
        return parse_comment_count(data)

    def _enrich_comment_counts(self, videos: Iterable[Video]) -> None:
        """Fill in ``Video.comment_count`` for the given videos (best-effort, in parallel)."""
        if not self.comment_counts:
            return
        items = [video for video in videos if isinstance(video, Video)]
        ids = list(dict.fromkeys(video.id for video in items if video.comment_count is None))
        if not ids:
            return
        if len(ids) == 1:
            counts = {ids[0]: self._comment_count_for(ids[0])}
        else:
            with ThreadPoolExecutor(max_workers=min(8, len(ids))) as pool:
                counts = dict(zip(ids, pool.map(self._comment_count_for, ids)))
        for video in items:
            if video.comment_count is None and counts.get(video.id) is not None:
                video.comment_count = counts[video.id]

    #search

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
            limit: Maximum number of *items in the mixed result stream* to collect
                (videos, Shorts, channels and playlists all count toward ``limit``). Use
                ``type="video"`` and/or ``include_shorts=False`` to count only regular videos.
                ``None`` returns the first page (~20 results) and lets you call
                :meth:`SearchResults.next_page`.
            include_shorts: Set to ``False`` to drop Shorts from the results. Shorts still count
                toward ``limit`` when this is ``True``.

        Returns:
            A :class:`SearchResults` page. Use ``.videos``, ``.live``, ``.shorts``,
            ``.channels``, ``.playlists`` (aliases ``.accounts`` / ``.lists``) or ``.all``.
            Groups may be empty depending on what YouTube returns for the query.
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

        params = encode_search_params(
            type=type, sort=sort, date=date, duration=duration, features=feature_list
        )

        def fetch(token: Optional[str], enrich: bool = True) -> SearchResults:
            body: dict = {"continuation": token} if token else {"query": query}
            if not token and params:
                body["params"] = params
            data = self._post("search", body)
            items, next_token, estimated = parse_search_response(data)
            items = _filter_shorts(items, include_shorts)
            page = SearchResults(
                items,
                continuation=next_token,
                estimated=estimated,
                fetch_next=lambda tok: fetch(tok, True),
            )
            if enrich:
                self._enrich_comment_counts(items)
            return page

        page = fetch(None, enrich=False)
        self._expand(page, limit)
        self._enrich_comment_counts(page.items)
        return page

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
    ) -> SearchResults:
        """Search only regular videos (``type="video"``).

        Returns a :class:`SearchResults` (use ``.videos`` or iterate it). Shorts are included
        unless ``include_shorts=False``; ``limit`` counts all returned items. See
        :meth:`search` for the arguments.
        """
        return self.search(
            query,
            type="video",
            sort=sort,
            date=date,
            duration=duration,
            features=features,
            limit=limit,
            include_shorts=include_shorts,
        )

    def search_channels(self, query: str, *, limit: Optional[int] = None) -> SearchResults:
        """Search only channels and return a :class:`SearchResults` (use ``.channels``).

        Channel objects in search results are lightweight (for example ``video_count`` and
        ``links`` may be missing/empty); call :meth:`channel` with the id for full details.
        """
        return self.search(query, type="channel", limit=limit)

    def search_playlists(self, query: str, *, limit: Optional[int] = None) -> SearchResults:
        """Search only playlists and return a :class:`SearchResults` (use ``.playlists``)."""
        return self.search(query, type="playlist", limit=limit)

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

    #videos

    def video(self, video: str) -> Video:
        """Fetch full details for a video id or URL.

        Tries YouTube's ``/player`` endpoint first. When YouTube asks that endpoint to sign in
        (a common bot check), the public watch page is parsed instead, and if even that fails the
        video's oEmbed metadata is returned as a last resort.
        """
        video_id = extract_video_id(video)
        data = self._post(
            "player", {"videoId": video_id, "contentCheckOk": True, "racyCheckOk": True}
        )
        parsed = parse_player(data, video_id)
        if parsed is not None:
            self._enrich_comment_counts([parsed])
            return parsed

        reason = ((data.get("playabilityStatus") or {}).get("reason")) or "Video unavailable"

        # Fallback 1: parse the public watch page (ytInitialPlayerResponse / ytInitialData).
        try:
            response = self._request(
                "GET",
                WATCH_URL,
                params={"v": video_id, "hl": self.language, "gl": self.region},
                headers={
                    "User-Agent": WATCH_PAGE_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
            parsed = parse_watch_page(response.text, video_id)
            if parsed is not None:
                self._enrich_comment_counts([parsed])
                return parsed
        except (HTTPError, NetworkError):
            pass

        # Fallback 2: oEmbed (title, author and thumbnail only).
        try:
            response = self._get(
                OEMBED_URL,
                params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            )
            parsed = parse_oembed(response.json(), video_id)
            self._enrich_comment_counts([parsed])
            return parsed
        except (HTTPError, ValueError) as exc:
            raise VideoUnavailableError(f"{reason} (video id: {video_id})") from exc

    def related(
        self, video: str, *, limit: Optional[int] = None, include_shorts: bool = False
    ) -> Page:
        """Fetch the related videos shown next to ``video`` (id or URL)."""
        video_id = extract_video_id(video)

        def fetch(token: Optional[str], enrich: bool = True) -> Page:
            body = {"continuation": token} if token else {"videoId": video_id}
            data = self._post("next", body)
            videos, next_token = parse_related_response(data)
            if not include_shorts:
                videos = [item for item in videos if not item.is_short]
            page = Page(videos, continuation=next_token, fetch_next=lambda tok: fetch(tok, True))
            if enrich:
                self._enrich_comment_counts(videos)
            return page

        page = fetch(None, enrich=False)
        self._expand(page, limit)
        self._enrich_comment_counts(page.items)
        return page

    #channels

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
                match = _CANONICAL_CHANNEL_RE.search(response.text) or _CANONICAL_CHANNEL_RE_ALT.search(response.text)
                if match:
                    self._channel_id_cache[cache_key] = match.group(1)
                    return match.group(1)
            except (HTTPError, NetworkError):
                pass

            # Do not return an unrelated channel from a fuzzy search: require an exact
            # handle (or, for /c/ and /user/ paths, an exact title) match.
            query = value.lstrip("@").strip("/").split("/")[-1]
            results = self.search_channels(query, limit=5)
            for item in results.items:
                if (
                    isinstance(item, Channel)
                    and item.id
                    and _channel_ref_matches(item, kind, value)
                ):
                    self._channel_id_cache[cache_key] = item.id
                    return item.id
            raise NotFoundError(f"Could not resolve channel {value!r} to a YouTube channel.")

        results = self.search_channels(value, limit=5)
        for item in results.items:
            if isinstance(item, Channel) and item.id and _channel_matches_query(item, value):
                self._channel_id_cache[cache_key] = item.id
                return item.id
        raise NotFoundError(f"No YouTube channel matched the name {value!r}.")

    def channel(self, channel: str) -> Channel:
        """Fetch a channel by id (``UC...``), handle (``@name``), URL or channel name.

        Handles and URLs must resolve canonically (or match an exact handle/title); otherwise
        :class:`NotFoundError` is raised. Plain names use a channel search with a relevance
        check (token/compact-string match), so random text does not return an unrelated channel.
        Search payloads are lightweight; this method returns the full channel including
        ``links`` from the About/Info panel.
        """
        kind, value = parse_channel_ref(channel)
        channel_id = self._resolve_channel_id(kind, value)
        data = self._post("browse", {"browseId": channel_id})
        parsed = parse_channel_browse(data, channel_id)
        if not parsed.title:
            raise NotFoundError(f"Channel {channel!r} was not found.")

        # Extra request: the About/Info panel holds the external links ("Links" section).
        about_token = parse_channel_about_token(data)
        if about_token:
            try:
                about = self._post("browse", {"continuation": about_token})
            except (HTTPError, NetworkError):
                about = None
            if isinstance(about, dict):
                links = parse_channel_links(about)
                if links:
                    parsed.links = links
        return parsed

    def _channel_tab(
        self, channel: str, kind: str, limit: Optional[int]
    ) -> Page:
        channel_id = self._resolve_channel_id(*parse_channel_ref(channel))

        def fetch(token: Optional[str], enrich: bool = True) -> Page:
            if token:
                data = self._post("browse", {"continuation": token})
            else:
                data = self._post(
                    "browse", {"browseId": channel_id, "params": CHANNEL_TAB_PARAMS[kind]}
                )
            items, next_token = parse_channel_items(data, kind)
            page = Page(items, continuation=next_token, fetch_next=lambda tok: fetch(tok, True))
            if enrich:
                self._enrich_comment_counts(items)
            return page

        page = fetch(None, enrich=False)
        self._expand(page, limit)
        self._enrich_comment_counts(page.items)
        return page

    def channel_videos(self, channel: str, *, limit: Optional[int] = None) -> Page:
        """Videos uploaded by a channel (paginated :class:`Page` of :class:`Video`)."""
        return self._channel_tab(channel, "videos", limit)

    def channel_shorts(self, channel: str, *, limit: Optional[int] = None) -> Page:
        """Shorts uploaded by a channel (paginated :class:`Page` of :class:`Video`)."""
        return self._channel_tab(channel, "shorts", limit)

    def channel_playlists(self, channel: str, *, limit: Optional[int] = None) -> Page:
        """Public playlists of a channel (paginated :class:`Page` of :class:`Playlist`)."""
        return self._channel_tab(channel, "playlists", limit)

    #playlists

    def playlist(self, playlist: str, *, limit: Optional[int] = None) -> Playlist:
        """Fetch a playlist (id or URL) with its videos.

        By default the first page of videos (~100 items) is loaded; pass ``limit`` to
        auto-paginate, or call :meth:`Playlist.next_page`.
        """
        playlist_id = extract_playlist_id(playlist)

        def fetch(
            token: Optional[str],
            start_index: int,
            template: Optional[Playlist],
            enrich: bool = True,
        ) -> Playlist:
            if token:
                data = self._post("browse", {"continuation": token})
            else:
                data = self._post("browse", {"browseId": f"VL{playlist_id}"})
            page = parse_playlist_browse(
                data, playlist_id, start_index=start_index, template=template
            )
            page._fetch_next = lambda tok, start, _t=page: fetch(tok, start, _t, True)
            if enrich:
                self._enrich_comment_counts(page.videos)
            return page

        try:
            result = fetch(None, 0, None, False)
        except HTTPError as exc:
            if exc.status_code in (400, 404):
                raise NotFoundError(
                    f"Playlist {playlist!r} was not found — check that the id or URL is "
                    "complete and the playlist is public."
                ) from exc
            raise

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
            # Keep unreturned videos from fetched pages so next_page() does not skip them.
            result._pending = videos[limit:]
            result.continuation = page.continuation
            result._fetch_next = page._fetch_next
            result._next_index = page._next_index
        self._enrich_comment_counts(result.videos)
        return result
