"""Asynchronous client: :class:`AsyncTubeSeek`."""

from __future__ import annotations

import asyncio
from typing import Any, Iterable, List, Optional

import httpx

from .client import (
    CHANNEL_TAB_PARAMS,
    DEFAULT_USER_AGENT,
    INNERTUBE_BASE,
    OEMBED_URL,
    SUGGEST_URL,
    WATCH_PAGE_USER_AGENT,
    WATCH_URL,
    YOUTUBE_BASE,
    INNERTUBE_CLIENT_VERSION,
    _CANONICAL_CHANNEL_RE,
    _CANONICAL_CHANNEL_RE_ALT,
    _RETRY_STATUSES,
    _channel_matches_query,
    _channel_ref_matches,
    _filter_shorts,
)
from .errors import (
    HTTPError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    RateLimitError,
    VideoUnavailableError,
)
from .filters import encode_search_params
from .models import (
    AsyncPage,
    AsyncPlaylist,
    AsyncSearchResults,
    Channel,
    Page,
    Playlist,
    SearchResults,
    Video,
)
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


def _to_async_playlist(playlist: Playlist) -> AsyncPlaylist:
    """Re-wrap a parsed :class:`Playlist` so its ``next_page()`` is awaitable."""
    return AsyncPlaylist(
        id=playlist.id,
        title=playlist.title,
        channel=playlist.channel,
        thumbnails=list(playlist.thumbnails),
        video_count=playlist.video_count,
        video_count_text=playlist.video_count_text,
        views=playlist.views,
        views_text=playlist.views_text,
        updated_text=playlist.updated_text,
        description=playlist.description,
        videos=list(playlist.videos),
        continuation=playlist.continuation,
        _next_index=playlist._next_index,
        _pending=list(playlist._pending),
        raw=playlist.raw,
    )


class AsyncTubeSeek:
    """Async twin of :class:`tubeseek.TubeSeek` — same methods, same models, ``await`` everything.

    Example:
        >>> import asyncio
        >>> from tubeseek import AsyncTubeSeek
        >>> async def main():
        ...     async with AsyncTubeSeek() as yt:
        ...         results = await yt.search("lofi hip hop", limit=10)
        ...         print([v.title for v in results.videos])
        >>> asyncio.run(main())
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
        http_client: Optional[httpx.AsyncClient] = None,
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
        self._http = http_client or httpx.AsyncClient(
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

    async def aclose(self) -> None:
        """Release network resources (safe to call multiple times)."""
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> "AsyncTubeSeek":
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        await self.aclose()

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

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        attempt = 0
        while True:
            try:
                response = await self._http.request(method, url, **kwargs)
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
            await asyncio.sleep(min(self.retry_backoff * (2 ** (attempt - 1)), 30.0))
        raise NetworkError("unreachable")  # pragma: no cover

    async def _get(self, url: str, params: Optional[dict] = None) -> httpx.Response:
        return await self._request("GET", url, params=params)

    async def _post(self, endpoint: str, body: dict) -> dict:
        payload = {"context": self._context(), **body}
        response = await self._request(
            "POST", f"{INNERTUBE_BASE}/{endpoint}?prettyPrint=false", json=payload
        )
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
        """Async pages cannot paginate lazily inside ``__init__``; expansion happens in methods."""
        return page

    async def _expand_async(self, page: Page, limit: Optional[int]):
        if limit is None:
            return page
        if limit < 0:
            raise InvalidInputError("limit must be >= 0")
        items = list(page.items)
        current: Page = page
        while len(items) < limit and current.has_more:
            following = await current.next_page()  # type: ignore[misc]
            if following is None:
                break
            items.extend(following.items)
            current = following
        page.items = items[:limit]
        page.continuation = current.continuation
        page._fetch_next = current._fetch_next
        return page

    #comment counts

    async def _comment_count_for(self, video_id: str) -> Optional[int]:
        """Fetch a single video's comment count from its ``/next`` (watch-next) response."""
        try:
            data = await self._post("next", {"videoId": video_id})
        except (HTTPError, NetworkError):
            return None
        return parse_comment_count(data)

    async def _enrich_comment_counts(self, videos: Iterable[Video]) -> None:
        """Fill in ``Video.comment_count`` for the given videos (best-effort, concurrently)."""
        if not self.comment_counts:
            return
        items = [video for video in videos if isinstance(video, Video)]
        ids = list(dict.fromkeys(video.id for video in items if video.comment_count is None))
        if not ids:
            return
        semaphore = asyncio.Semaphore(8)

        async def fetch(video_id: str) -> Optional[int]:
            async with semaphore:
                return await self._comment_count_for(video_id)

        results = await asyncio.gather(*(fetch(video_id) for video_id in ids))
        counts = dict(zip(ids, results))
        for video in items:
            if video.comment_count is None and counts.get(video.id) is not None:
                video.comment_count = counts[video.id]

    #search

    async def search(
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
        """Async version of :meth:`TubeSeek.search`."""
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

        async def fetch(token: Optional[str], enrich: bool = True) -> AsyncSearchResults:
            body: dict = {"continuation": token} if token else {"query": query}
            if not token and params:
                body["params"] = params
            data = await self._post("search", body)
            items, next_token, estimated = parse_search_response(data)
            items = _filter_shorts(items, include_shorts)
            page = AsyncSearchResults(
                items,
                continuation=next_token,
                estimated=estimated,
                fetch_next=lambda tok: fetch(tok, True),
            )
            if enrich:
                await self._enrich_comment_counts(items)
            return page

        page = await fetch(None, enrich=False)
        await self._expand_async(page, limit)
        await self._enrich_comment_counts(page.items)
        return page  # type: ignore[return-value]

    async def search_videos(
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
        return await self.search(
            query,
            type="video",
            sort=sort,
            date=date,
            duration=duration,
            features=features,
            limit=limit,
            include_shorts=include_shorts,
        )

    async def search_channels(
        self, query: str, *, limit: Optional[int] = None
    ) -> SearchResults:
        return await self.search(query, type="channel", limit=limit)

    async def search_playlists(
        self, query: str, *, limit: Optional[int] = None
    ) -> SearchResults:
        return await self.search(query, type="playlist", limit=limit)

    async def suggest(
        self, query: str, *, language: Optional[str] = None, region: Optional[str] = None
    ) -> List[str]:
        if not isinstance(query, str) or not query.strip():
            raise InvalidInputError("query must be a non-empty string")
        response = await self._get(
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

    async def video(self, video: str) -> Video:
        video_id = extract_video_id(video)
        data = await self._post(
            "player", {"videoId": video_id, "contentCheckOk": True, "racyCheckOk": True}
        )
        parsed = parse_player(data, video_id)
        if parsed is not None:
            await self._enrich_comment_counts([parsed])
            return parsed

        reason = ((data.get("playabilityStatus") or {}).get("reason")) or "Video unavailable"

        try:
            response = await self._request(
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
                await self._enrich_comment_counts([parsed])
                return parsed
        except (HTTPError, NetworkError):
            pass

        try:
            response = await self._get(
                OEMBED_URL,
                params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            )
            parsed = parse_oembed(response.json(), video_id)
            await self._enrich_comment_counts([parsed])
            return parsed
        except (HTTPError, ValueError) as exc:
            raise VideoUnavailableError(f"{reason} (video id: {video_id})") from exc

    async def related(
        self, video: str, *, limit: Optional[int] = None, include_shorts: bool = False
    ) -> Page:
        video_id = extract_video_id(video)

        async def fetch(token: Optional[str], enrich: bool = True) -> AsyncPage:
            body = {"continuation": token} if token else {"videoId": video_id}
            data = await self._post("next", body)
            videos, next_token = parse_related_response(data)
            if not include_shorts:
                videos = [item for item in videos if not item.is_short]
            page = AsyncPage(
                videos, continuation=next_token, fetch_next=lambda tok: fetch(tok, True)
            )
            if enrich:
                await self._enrich_comment_counts(videos)
            return page

        page = await fetch(None, enrich=False)
        await self._expand_async(page, limit)
        await self._enrich_comment_counts(page.items)
        return page  # type: ignore[return-value]

    #channels

    async def _resolve_channel_id(self, kind: str, value: str) -> str:
        if kind == "id":
            return value
        cache_key = f"{kind}:{value}"
        cached = self._channel_id_cache.get(cache_key)
        if cached:
            return cached

        if kind in ("handle", "path"):
            path = value if value.startswith("/") else f"/{value}"
            try:
                response = await self._get(f"{YOUTUBE_BASE}{path}")
                match = _CANONICAL_CHANNEL_RE.search(response.text) or _CANONICAL_CHANNEL_RE_ALT.search(response.text)
                if match:
                    self._channel_id_cache[cache_key] = match.group(1)
                    return match.group(1)
            except (HTTPError, NetworkError):
                pass

            query = value.lstrip("@").strip("/").split("/")[-1]
            results = await self.search_channels(query, limit=5)
            for item in results.items:
                if (
                    isinstance(item, Channel)
                    and item.id
                    and _channel_ref_matches(item, kind, value)
                ):
                    self._channel_id_cache[cache_key] = item.id
                    return item.id
            raise NotFoundError(f"Could not resolve channel {value!r} to a YouTube channel.")

        results = await self.search_channels(value, limit=5)
        for item in results.items:
            if isinstance(item, Channel) and item.id and _channel_matches_query(item, value):
                self._channel_id_cache[cache_key] = item.id
                return item.id
        raise NotFoundError(f"No YouTube channel matched the name {value!r}.")

    async def channel(self, channel: str) -> Channel:
        kind, value = parse_channel_ref(channel)
        channel_id = await self._resolve_channel_id(kind, value)
        data = await self._post("browse", {"browseId": channel_id})
        parsed = parse_channel_browse(data, channel_id)
        if not parsed.title:
            raise NotFoundError(f"Channel {channel!r} was not found.")

        # Extra request: the About/Info panel holds the external links ("Links" section).
        about_token = parse_channel_about_token(data)
        if about_token:
            try:
                about = await self._post("browse", {"continuation": about_token})
            except (HTTPError, NetworkError):
                about = None
            if isinstance(about, dict):
                links = parse_channel_links(about)
                if links:
                    parsed.links = links
        return parsed

    async def _channel_tab(self, channel: str, kind: str, limit: Optional[int]) -> Page:
        channel_id = await self._resolve_channel_id(*parse_channel_ref(channel))

        async def fetch(token: Optional[str], enrich: bool = True) -> AsyncPage:
            if token:
                data = await self._post("browse", {"continuation": token})
            else:
                data = await self._post(
                    "browse", {"browseId": channel_id, "params": CHANNEL_TAB_PARAMS[kind]}
                )
            items, next_token = parse_channel_items(data, kind)
            page = AsyncPage(
                items, continuation=next_token, fetch_next=lambda tok: fetch(tok, True)
            )
            if enrich:
                await self._enrich_comment_counts(items)
            return page

        page = await fetch(None, enrich=False)
        await self._expand_async(page, limit)
        await self._enrich_comment_counts(page.items)
        return page  # type: ignore[return-value]

    async def channel_videos(self, channel: str, *, limit: Optional[int] = None) -> Page:
        return await self._channel_tab(channel, "videos", limit)

    async def channel_shorts(self, channel: str, *, limit: Optional[int] = None) -> Page:
        return await self._channel_tab(channel, "shorts", limit)

    async def channel_playlists(self, channel: str, *, limit: Optional[int] = None) -> Page:
        return await self._channel_tab(channel, "playlists", limit)

    #playlists

    async def playlist(self, playlist: str, *, limit: Optional[int] = None) -> Playlist:
        playlist_id = extract_playlist_id(playlist)

        async def fetch(
            token: Optional[str],
            start_index: int,
            template: Optional[Playlist],
            enrich: bool = True,
        ) -> AsyncPlaylist:
            if token:
                data = await self._post("browse", {"continuation": token})
            else:
                data = await self._post("browse", {"browseId": f"VL{playlist_id}"})
            parsed = parse_playlist_browse(
                data, playlist_id, start_index=start_index, template=template
            )
            page = _to_async_playlist(parsed)
            page._fetch_next = lambda tok, start, _t=page: fetch(tok, start, _t, True)
            if enrich:
                await self._enrich_comment_counts(page.videos)
            return page

        try:
            result = await fetch(None, 0, None, False)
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
            page: Playlist = result
            while len(videos) < limit and page.has_more:
                following = await page.next_page()  # type: ignore[misc]
                if following is None:
                    break
                videos.extend(following.videos)
                page = following
            result.videos = videos[:limit]
            result._pending = videos[limit:]
            result.continuation = page.continuation
            result._fetch_next = page._fetch_next
            result._next_index = page._next_index
        await self._enrich_comment_counts(result.videos)
        return result
