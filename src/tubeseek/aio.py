"""Asynchronous client: :class:`AsyncTubeSeek`."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Iterable, List, Optional

import httpx

from ._dataapi import DataAPIBackend
from .client import (
    CHANNEL_TAB_PARAMS,
    DEFAULT_USER_AGENT,
    INNERTUBE_BASE,
    OEMBED_URL,
    SUGGEST_URL,
    YOUTUBE_BASE,
    INNERTUBE_CLIENT_VERSION,
    _CANONICAL_CHANNEL_RE,
    _RETRY_STATUSES,
    _VALID_BACKENDS,
    _filter_shorts,
)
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

    The keyless (Innertube) backend uses ``httpx.AsyncClient`` natively. When an ``api_key`` is
    supplied, Data API calls are executed in a worker thread (``asyncio.to_thread``) because they
    reuse the synchronous :class:`~tubeseek._dataapi.DataAPIBackend`.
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
        http_client: Optional[httpx.AsyncClient] = None,
    ):
        if backend not in _VALID_BACKENDS:
            raise InvalidInputError(f"backend must be one of {_VALID_BACKENDS}, got {backend!r}")
        if backend == "dataapi" and not api_key:
            raise ConfigurationError(
                "backend='dataapi' requires api_key=... (a YouTube Data API v3 key)."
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
        self.backend = ("dataapi" if api_key else "innertube") if backend == "auto" else backend

        self._owns_http = http_client is None
        self._http = http_client or httpx.AsyncClient(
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

    async def aclose(self) -> None:
        """Release network resources (safe to call multiple times)."""
        if self._owns_http:
            await self._http.aclose()
        if self._api is not None:
            self._api.close()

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

    # ------------------------------------------------------------------ search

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
        enrich: bool = True,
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

        if self.backend == "dataapi" and self._api is not None:
            api = self._api

            async def fetch(token: Optional[str]) -> SearchResults:
                items, next_token, estimated = await asyncio.to_thread(
                    api.search_page,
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
                return AsyncSearchResults(
                    items, continuation=next_token, estimated=estimated, fetch_next=fetch
                )

            page = await fetch(None)
        else:
            params = encode_search_params(
                type=type, sort=sort, date=date, duration=duration, features=feature_list
            )

            async def fetch(token: Optional[str]) -> AsyncSearchResults:
                body: dict = {"continuation": token} if token else {"query": query}
                if not token and params:
                    body["params"] = params
                data = await self._post("search", body)
                items, next_token, estimated = parse_search_response(data)
                items = _filter_shorts(items, include_shorts)
                return AsyncSearchResults(
                    items, continuation=next_token, estimated=estimated, fetch_next=fetch
                )

            page = await fetch(None)

        return await self._expand_async(page, limit)  # type: ignore[return-value]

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
        enrich: bool = True,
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
            enrich=enrich,
        )

    async def search_channels(
        self, query: str, *, limit: Optional[int] = None, enrich: bool = True
    ) -> SearchResults:
        return await self.search(query, type="channel", limit=limit, enrich=enrich)

    async def search_playlists(
        self, query: str, *, limit: Optional[int] = None, enrich: bool = True
    ) -> SearchResults:
        return await self.search(query, type="playlist", limit=limit, enrich=enrich)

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

    # ------------------------------------------------------------------ videos

    async def video(self, video: str) -> Video:
        video_id = extract_video_id(video)
        if self.backend == "dataapi" and self._api is not None:
            return await asyncio.to_thread(self._api.video, video_id)

        data = await self._post(
            "player", {"videoId": video_id, "contentCheckOk": True, "racyCheckOk": True}
        )
        parsed = parse_player(data, video_id)
        if parsed is not None:
            return parsed

        reason = ((data.get("playabilityStatus") or {}).get("reason")) or "Video unavailable"
        try:
            response = await self._get(
                OEMBED_URL,
                params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            )
            return parse_oembed(response.json(), video_id)
        except (HTTPError, ValueError) as exc:
            raise VideoUnavailableError(f"{reason} (video id: {video_id})") from exc

    async def related(
        self, video: str, *, limit: Optional[int] = None, include_shorts: bool = False
    ) -> Page:
        video_id = extract_video_id(video)

        async def fetch(token: Optional[str]) -> AsyncPage:
            body = {"continuation": token} if token else {"videoId": video_id}
            data = await self._post("next", body)
            videos, next_token = parse_related_response(data)
            if not include_shorts:
                videos = [item for item in videos if not item.is_short]
            return AsyncPage(videos, continuation=next_token, fetch_next=fetch)

        page = await fetch(None)
        return await self._expand_async(page, limit)  # type: ignore[return-value]

    # ------------------------------------------------------------------ channels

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
                match = _CANONICAL_CHANNEL_RE.search(response.text)
                if match:
                    self._channel_id_cache[cache_key] = match.group(1)
                    return match.group(1)
            except (HTTPError, NetworkError):
                pass

        query = value.lstrip("@").strip("/").split("/")[-1] if kind != "query" else value
        results = await self.search_channels(query, limit=3)
        for item in results.items:
            if isinstance(item, Channel) and item.id:
                self._channel_id_cache[cache_key] = item.id
                return item.id
        raise NotFoundError(f"Could not resolve {value!r} to a YouTube channel.")

    async def channel(self, channel: str) -> Channel:
        kind, value = parse_channel_ref(channel)
        if self.backend == "dataapi" and self._api is not None:
            return await asyncio.to_thread(self._api.channel, kind, value)

        channel_id = await self._resolve_channel_id(kind, value)
        data = await self._post("browse", {"browseId": channel_id})
        parsed = parse_channel_browse(data, channel_id)
        if not parsed.title:
            raise NotFoundError(f"Channel {channel!r} was not found.")
        return parsed

    async def _channel_tab(self, channel: str, kind: str, limit: Optional[int]) -> Page:
        channel_id = await self._resolve_channel_id(*parse_channel_ref(channel))

        async def fetch(token: Optional[str]) -> AsyncPage:
            if token:
                data = await self._post("browse", {"continuation": token})
            else:
                data = await self._post(
                    "browse", {"browseId": channel_id, "params": CHANNEL_TAB_PARAMS[kind]}
                )
            items, next_token = parse_channel_items(data, kind)
            return AsyncPage(items, continuation=next_token, fetch_next=fetch)

        page = await fetch(None)
        return await self._expand_async(page, limit)  # type: ignore[return-value]

    async def channel_videos(self, channel: str, *, limit: Optional[int] = None) -> Page:
        return await self._channel_tab(channel, "videos", limit)

    async def channel_shorts(self, channel: str, *, limit: Optional[int] = None) -> Page:
        return await self._channel_tab(channel, "shorts", limit)

    async def channel_playlists(self, channel: str, *, limit: Optional[int] = None) -> Page:
        return await self._channel_tab(channel, "playlists", limit)

    # ------------------------------------------------------------------ playlists

    async def playlist(
        self, playlist: str, *, limit: Optional[int] = None, enrich: bool = True
    ) -> Playlist:
        playlist_id = extract_playlist_id(playlist)

        if self.backend == "dataapi" and self._api is not None:
            api = self._api
            parsed = await asyncio.to_thread(api.playlist, playlist_id, enrich=enrich)

            async def fetch(token: Optional[str], start_index: int, template: Playlist) -> AsyncPlaylist:
                videos, next_token = await asyncio.to_thread(
                    api.playlist_page, playlist_id, token, enrich=enrich
                )
                for offset, video in enumerate(videos):
                    video.playlist_id = playlist_id
                    video.index = start_index + offset
                page = AsyncPlaylist(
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

            result = _to_async_playlist(parsed)
            result._fetch_next = lambda tok, start, _t=result: fetch(tok, start, _t)
        else:

            async def fetch(
                token: Optional[str], start_index: int, template: Optional[Playlist]
            ) -> AsyncPlaylist:
                if token:
                    data = await self._post("browse", {"continuation": token})
                else:
                    data = await self._post("browse", {"browseId": f"VL{playlist_id}"})
                parsed = parse_playlist_browse(
                    data, playlist_id, start_index=start_index, template=template
                )
                page = _to_async_playlist(parsed)
                page._fetch_next = lambda tok, start, _t=page: fetch(tok, start, _t)
                return page

            result = await fetch(None, 0, None)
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
            result.continuation = page.continuation
            result._fetch_next = page._fetch_next
            result._next_index = page._next_index
        return result

    # ------------------------------------------------------------------ trending

    async def trending(self, region: Optional[str] = None, *, limit: Optional[int] = None) -> Page:
        if self.backend != "dataapi" or self._api is None:
            raise BackendNotSupportedError(
                "trending() needs the official YouTube Data API backend. Create the client with "
                "AsyncTubeSeek(api_key='YOUR_API_KEY') to use it."
            )
        api = self._api

        async def fetch(token: Optional[str]) -> AsyncPage:
            items, next_token = await asyncio.to_thread(
                api.trending, region or self.region, token
            )
            return AsyncPage(items, continuation=next_token, fetch_next=fetch)

        page = await fetch(None)
        return await self._expand_async(page, limit)  # type: ignore[return-value]
