import asyncio
import json

import httpx
import pytest
from conftest import (
    CHANNEL_C,
    CHANNEL_D,
    SEARCH_CHANNELS,
)

import tubeseek.aio as aio_module
from tubeseek import (
    AsyncTubeSeek,
    BackendNotSupportedError,
    Channel,
    ConfigurationError,
    HTTPError,
    InvalidAPIKeyError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    Playlist,
    RateLimitError,
    SearchResults,
    Video,
    VideoUnavailableError,
)
from tubeseek.client import CHANNEL_TAB_PARAMS, INNERTUBE_BASE, SUGGEST_URL
from tubeseek.filters import encode_search_params


def run(coro):
    return asyncio.run(coro)


def body_of(request: httpx.Request) -> dict:
    return json.loads(request.content.decode("utf-8"))


def endpoint_of(request: httpx.Request) -> str:
    return request.url.path.rsplit("/", 1)[-1]


def posts_to(fake, endpoint: str):
    return [r for r in fake.requests if r.method == "POST" and endpoint_of(r) == endpoint]


def gets_to(fake, host: str):
    return [r for r in fake.requests if r.method == "GET" and r.url.host == host]


@pytest.fixture
def make_async(fake):
    clients = []

    def factory(*, http_client=None, **kwargs):
        kwargs.setdefault("retry_backoff", 0)
        http = http_client or httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
        yt = AsyncTubeSeek(http_client=http, **kwargs)
        clients.append(yt)
        return yt

    yield factory
    for yt in clients:
        run(yt.aclose())


# --------------------------------------------------------------------------- construction / lifecycle


def test_async_configuration_and_context_manager(fake, make_async):
    with pytest.raises(ConfigurationError):
        AsyncTubeSeek(backend="dataapi")
    with pytest.raises(InvalidInputError):
        AsyncTubeSeek(backend="nope")
    with pytest.raises(InvalidInputError):
        AsyncTubeSeek(max_retries=-2)

    async def main():
        async with make_async(language="si", region="LK") as yt:
            assert yt.backend == "innertube"
            assert yt.language == "si"
            assert yt.region == "LK"
            results = await yt.search("x")
            assert len(results) == 8
            payload = body_of(fake.requests[-1])
            assert payload["context"]["client"]["hl"] == "si"
            assert payload["context"]["client"]["gl"] == "LK"
        await yt.aclose()  # idempotent

    run(main())


# --------------------------------------------------------------------------- search


def test_async_search_filters_and_results(fake, make_async):
    async def main():
        yt = make_async()
        results = await yt.search(
            "  python  ",
            type="video",
            sort="views",
            date="week",
            duration="short",
            features="hd",
            include_shorts=False,
        )
        assert isinstance(results, SearchResults)
        assert len(results) == 6
        assert results.shorts == []
        assert results.estimated == 123456
        assert results.has_more is True
        assert results.continuation == "SEARCH_PAGE_2"
        assert [v.id for v in results.videos] == [
            "vid00000001",
            "live0000001",
            "upcom000001",
            "lockvid0001",
        ]
        assert results.channels[0].id == CHANNEL_C
        assert results.playlists[0].id == "PLabcdefghijklmnop"

        payload = body_of(fake.requests[-1])
        assert str(fake.requests[-1].url).startswith(f"{INNERTUBE_BASE}/search")
        assert payload["query"] == "python"
        assert payload["params"] == encode_search_params(
            type="video", sort="views", date="week", duration="short", features=["hd"]
        )

    run(main())


def test_async_search_validation(fake, make_async):
    async def main():
        yt = make_async()
        for bad_query in ("", "   ", None):
            with pytest.raises(InvalidInputError):
                await yt.search(bad_query)
        with pytest.raises(InvalidInputError):
            await yt.search("x", limit=-1)
        with pytest.raises(InvalidInputError):
            await yt.search("x", sort="rating")
        with pytest.raises(InvalidInputError):
            await yt.search_videos("x", features=["8k"])
        assert fake.requests == []

    run(main())


def test_async_search_variants(fake, make_async):
    async def main():
        yt = make_async()
        await yt.search_videos("q")
        assert body_of(fake.requests[-1])["params"] == encode_search_params(type="video")
        await yt.search_channels("q")
        assert body_of(fake.requests[-1])["params"] == encode_search_params(type="channel")
        await yt.search_playlists("q")
        assert body_of(fake.requests[-1])["params"] == encode_search_params(type="playlist")
        assert len(posts_to(fake, "search")) == 3

    run(main())


def test_async_search_pagination_and_limit(fake, make_async):
    async def main():
        yt = make_async()
        page1 = await yt.search("x")
        page2 = await page1.next_page()
        assert [v.id for v in page2.videos] == ["vid00000011", "vid00000012"]
        assert page2.estimated is None
        page3 = await page2.next_page()
        assert [v.id for v in page3.videos] == ["vid00000021"]
        assert page3.has_more is False
        assert await page3.next_page() is None
        assert [body_of(r).get("continuation") for r in posts_to(fake, "search")] == [
            None,
            "SEARCH_PAGE_2",
            "SEARCH_PAGE_3",
        ]

        fake.requests.clear()
        results = await yt.search("x", limit=9)
        assert len(results) == 9
        assert results.continuation == "SEARCH_PAGE_3"
        assert results.has_more is True
        assert len(posts_to(fake, "search")) == 2
        last = await results.next_page()
        assert [v.id for v in last.videos] == ["vid00000021"]

        fake.requests.clear()
        results = await yt.search("x", limit=11)
        assert len(results) == 11
        assert results.continuation is None
        assert results.has_more is False
        assert len(posts_to(fake, "search")) == 3

        fake.requests.clear()
        results = await yt.search("x", limit=100)
        assert len(results) == 11
        assert results.has_more is False

        fake.requests.clear()
        results = await yt.search("x", limit=0)
        assert list(results) == []
        assert results.has_more is True
        assert len(posts_to(fake, "search")) == 1

        fake.requests.clear()
        results = await yt.search("x", limit=3)
        assert len(results) == 3
        assert results.continuation == "SEARCH_PAGE_2"
        assert len(posts_to(fake, "search")) == 1

    run(main())


def test_async_results_are_awaitable_page_variants(fake, make_async):
    from tubeseek import AsyncPage, AsyncPlaylist, AsyncSearchResults

    async def main():
        yt = make_async()
        results = await yt.search("x")
        assert isinstance(results, AsyncSearchResults)
        assert isinstance(results, SearchResults)
        collected = await results.collect(limit=12)
        assert len(collected) == 11
        assert await results.collect(limit=0) == []
        assert await results.next_page() is not None

        related = await yt.related("dQw4w9WgXcQ")
        assert isinstance(related, AsyncPage)
        assert len(await related.collect()) == 3

        playlist = await yt.playlist("PLtestplaylist001")
        assert isinstance(playlist, AsyncPlaylist)
        assert isinstance(playlist, Playlist)

    run(main())


def test_async_search_include_shorts_false_paginates(fake, make_async):
    async def main():
        yt = make_async()
        results = await yt.search("x", include_shorts=False, limit=20)
        assert results.shorts == []
        assert [v.id for v in results.videos][-3:] == [
            "vid00000011",
            "vid00000012",
            "vid00000021",
        ]

    run(main())


# --------------------------------------------------------------------------- suggest


def test_async_suggest(fake, make_async):
    async def main():
        yt = make_async()
        assert await yt.suggest("  lofi ") == ["lofi hip hop", "lofi girl", "lofi beats"]
        request = fake.requests[-1]
        assert str(request.url).startswith(SUGGEST_URL)
        assert dict(request.url.params)["q"] == "lofi"

        await yt.suggest("kottu", language="si", region="LK")
        params = dict(fake.requests[-1].url.params)
        assert params["hl"] == "si" and params["gl"] == "LK"

        with pytest.raises(InvalidInputError):
            await yt.suggest("")

    run(main())


# --------------------------------------------------------------------------- video


def test_async_video(fake, make_async):
    async def main():
        yt = make_async()
        video = await yt.video("https://youtu.be/dQw4w9WgXcQ")
        assert video.id == "dQw4w9WgXcQ"
        assert video.title == "Player Video"
        assert video.duration == 212
        assert video.views == 1_500_000_000
        assert body_of(posts_to(fake, "player")[0])["videoId"] == "dQw4w9WgXcQ"

        live = await yt.video("live0000001")
        assert live.is_live is True

        with pytest.raises(InvalidInputError):
            await yt.video("nope")

    run(main())


def test_async_video_unavailable_and_oembed_fallback(fake, make_async):
    async def main():
        yt = make_async()
        fallback = await yt.video("oembed00001")
        assert fallback.title == "oEmbed Title"
        assert fallback.channel == Channel(title="oEmbed Author")

        fake.oembed_status = 404
        with pytest.raises(VideoUnavailableError) as excinfo:
            await yt.video("gone0000001")
        assert "gone0000001" in str(excinfo.value)

    run(main())


# --------------------------------------------------------------------------- related


def test_async_related(fake, make_async):
    async def main():
        yt = make_async()
        page = await yt.related("dQw4w9WgXcQ")
        assert [v.id for v in page] == ["relvid00001", "relvid00002"]
        assert page.has_more is True
        page2 = await page.next_page()
        assert [v.id for v in page2] == ["relvid00021"]
        assert page2.has_more is False
        next_posts = posts_to(fake, "next")
        assert body_of(next_posts[0])["videoId"] == "dQw4w9WgXcQ"
        assert body_of(next_posts[1])["continuation"] == "RELATED_PAGE_2"

        fake.requests.clear()
        page = await yt.related("dQw4w9WgXcQ", include_shorts=True)
        assert [v.id for v in page] == ["relvid00001", "relvid00002", "relshort001"]

        fake.requests.clear()
        page = await yt.related("dQw4w9WgXcQ", include_shorts=True, limit=4)
        assert [v.id for v in page] == [
            "relvid00001",
            "relvid00002",
            "relshort001",
            "relvid00021",
        ]
        assert page.has_more is False
        assert len(posts_to(fake, "next")) == 2

        fake.requests.clear()
        page = await yt.related("dQw4w9WgXcQ", limit=1)
        assert [v.id for v in page] == ["relvid00001"]
        assert page.continuation == "RELATED_PAGE_2"
        assert len(posts_to(fake, "next")) == 1

    run(main())


# --------------------------------------------------------------------------- channel


def test_async_channel(fake, make_async):
    async def main():
        yt = make_async()
        channel = await yt.channel("@LofiGirl")
        assert channel.id == CHANNEL_D
        assert channel.title == "Lofi Girl"
        assert channel.verified is True
        assert channel.subscribers == 15_800_000
        assert len(gets_to(fake, "www.youtube.com")) == 1

        # Cached handle resolution: only the browse request is repeated.
        fake.requests.clear()
        assert (await yt.channel("@LofiGirl")).id == CHANNEL_D
        assert [endpoint_of(r) for r in fake.requests] == ["browse"]

        # Handle page 404 -> channel search fallback.
        fake.requests.clear()
        channel = await yt.channel("@Missing")
        assert channel.id == CHANNEL_C
        assert [r.method for r in fake.requests] == ["GET", "POST", "POST"]
        assert body_of(posts_to(fake, "search")[0])["params"] == encode_search_params(type="channel")

        # Plain name and /c/ path also go through search.
        fake.requests.clear()
        assert (await yt.channel("Some Channel")).id == CHANNEL_C
        assert gets_to(fake, "www.youtube.com") == []

        fake.requests.clear()
        assert (await yt.channel("https://www.youtube.com/c/SomeName")).id == CHANNEL_C
        assert str(gets_to(fake, "www.youtube.com")[0].url) == "https://www.youtube.com/c/SomeName"

        # Not found: empty search results / empty browse payload.
        fake.channel_search_response = {"contents": {}}
        with pytest.raises(NotFoundError):
            await yt.channel("@Nobody")
        fake.channel_search_response = SEARCH_CHANNELS
        fake.channel_browses[CHANNEL_C] = {}
        with pytest.raises(NotFoundError):
            await yt.channel("@Missing")

    run(main())


def test_async_channel_tabs(fake, make_async):
    async def main():
        yt = make_async()
        page = await yt.channel_videos(CHANNEL_D)
        assert [v.id for v in page] == ["cvid0000001", "cvid0000002"]
        assert page.has_more is True
        assert body_of(posts_to(fake, "browse")[0])["params"] == CHANNEL_TAB_PARAMS["videos"]
        page2 = await page.next_page()
        assert [v.id for v in page2] == ["cvid0000003"]
        assert page2.has_more is False
        assert body_of(posts_to(fake, "browse")[1])["continuation"] == "CHVIDEOS_P2"

        fake.requests.clear()
        shorts = await yt.channel_shorts(CHANNEL_D)
        assert [v.id for v in shorts] == ["chshort0001"]
        assert shorts[0].is_short is True
        assert body_of(posts_to(fake, "browse")[0])["params"] == CHANNEL_TAB_PARAMS["shorts"]
        assert [v.id for v in await shorts.next_page()] == ["chshort0002"]

        fake.requests.clear()
        playlists = await yt.channel_playlists(CHANNEL_D)
        assert [p.id for p in playlists] == ["PLchannelPl0001", "PLchannelPl0002"]
        assert body_of(posts_to(fake, "browse")[0])["params"] == CHANNEL_TAB_PARAMS["playlists"]
        assert [p.id for p in await playlists.next_page()] == ["PLchannelPl0003"]

        fake.requests.clear()
        limited = await yt.channel_videos(CHANNEL_D, limit=1)
        assert [v.id for v in limited] == ["cvid0000001"]
        assert limited.has_more is True
        assert len(posts_to(fake, "browse")) == 1

        fake.requests.clear()
        limited = await yt.channel_videos(CHANNEL_D, limit=3)
        assert [v.id for v in limited] == ["cvid0000001", "cvid0000002", "cvid0000003"]
        assert limited.has_more is False
        assert len(posts_to(fake, "browse")) == 2

        fake.requests.clear()
        resolved = await yt.channel_videos("@LofiGirl", limit=1)
        assert [v.id for v in resolved] == ["cvid0000001"]
        assert [r.method for r in fake.requests] == ["GET", "POST"]

    run(main())


# --------------------------------------------------------------------------- playlist


def test_async_playlist(fake, make_async):
    async def main():
        yt = make_async()
        playlist = await yt.playlist("https://www.youtube.com/playlist?list=PLtestplaylist001")
        assert isinstance(playlist, Playlist)
        assert playlist.id == "PLtestplaylist001"
        assert playlist.title == "Playlist Title"
        assert playlist.channel.handle == "@Owner"
        assert playlist.video_count == 25
        assert [v.id for v in playlist] == ["plvideo0001", "plvideo0002"]
        assert [v.index for v in playlist.videos] == [0, 1]
        assert playlist.has_more is True
        assert body_of(posts_to(fake, "browse")[0])["browseId"] == "VLPLtestplaylist001"

        page2 = await playlist.next_page()
        assert page2.id == playlist.id
        assert page2.title == playlist.title
        assert page2.video_count == 25
        assert [v.id for v in page2] == ["plvideo0003", "plvideo0004", "plvideo0005"]
        assert [v.index for v in page2.videos] == [2, 3, 4]
        assert all(v.playlist_id == "PLtestplaylist001" for v in page2.videos)
        assert page2.has_more is False
        assert await page2.next_page() is None
        assert body_of(posts_to(fake, "browse")[1])["continuation"] == "PLAYLIST_PAGE_2"

    run(main())


def test_async_playlist_limit_and_errors(fake, make_async):
    async def main():
        yt = make_async()
        playlist = await yt.playlist("PLtestplaylist001", limit=4)
        assert [v.id for v in playlist] == [
            "plvideo0001",
            "plvideo0002",
            "plvideo0003",
            "plvideo0004",
        ]
        assert [v.index for v in playlist.videos] == [0, 1, 2, 3]
        assert playlist.has_more is False
        assert playlist.continuation is None
        assert await playlist.next_page() is None
        assert len(posts_to(fake, "browse")) == 2

        fake.requests.clear()
        playlist = await yt.playlist("PLtestplaylist001", limit=10)
        assert len(playlist.videos) == 5
        assert playlist.has_more is False
        assert len(posts_to(fake, "browse")) == 2

        fake.requests.clear()
        playlist = await yt.playlist("PLtestplaylist001", limit=1)
        assert [v.id for v in playlist] == ["plvideo0001"]
        assert playlist.has_more is True
        assert len(posts_to(fake, "browse")) == 1
        following = await playlist.next_page()
        assert [v.id for v in following] == ["plvideo0003", "plvideo0004", "plvideo0005"]

        with pytest.raises(NotFoundError):
            await yt.playlist("PLemptyplaylist1")
        with pytest.raises(InvalidInputError):
            await yt.playlist("not a playlist")
        with pytest.raises(InvalidInputError):
            await yt.playlist("PLtestplaylist001", limit=-1)

    run(main())


# --------------------------------------------------------------------------- trending / transport errors


def test_async_trending_unsupported_on_innertube(fake, make_async):
    async def main():
        yt = make_async()
        with pytest.raises(BackendNotSupportedError):
            await yt.trending()
        assert fake.requests == []

    run(main())


def test_async_retries_and_errors(fake, make_async):
    async def main():
        yt = make_async(max_retries=2)
        fake.fail_next_with.extend([httpx.Response(503, text="busy"), httpx.ReadTimeout("slow")])
        assert len(await yt.search("x")) == 8
        assert len(fake.requests) == 3

        fake.requests.clear()
        fake.fail_next_with.extend([httpx.Response(500, text="oops")] * 3)
        with pytest.raises(HTTPError) as excinfo:
            await yt.search("x")
        assert excinfo.value.status_code == 500
        assert len(fake.requests) == 3

        fake.requests.clear()
        fake.fail_next_with.extend([httpx.ConnectError("down")] * 3)
        with pytest.raises(NetworkError):
            await yt.search("x")
        assert len(fake.requests) == 3

        fake.requests.clear()
        fake.fail_next_with.extend([httpx.Response(429, text="slow")] * 3)
        with pytest.raises(RateLimitError) as excinfo:
            await yt.search("x")
        assert excinfo.value.status_code == 429
        assert len(fake.requests) == 3  # initial attempt + two retries

        fake.requests.clear()
        fake.fail_next_with.append(httpx.Response(404, text="nope"))
        with pytest.raises(HTTPError) as excinfo:
            await yt.search("x")
        assert excinfo.value.status_code == 404
        assert len(fake.requests) == 1

        fake.requests.clear()
        fake.fail_next_with.append(httpx.Response(200, text="<html>not json</html>"))
        with pytest.raises(HTTPError) as excinfo:
            await yt.search("x")
        assert "non-JSON" in str(excinfo.value)

    run(main())


# --------------------------------------------------------------------------- Data API via worker threads


class FakeDataAPI:
    """Stands in for ``tubeseek._dataapi.DataAPIBackend`` inside the async client."""

    instances = []

    def __init__(self, api_key, **kwargs):
        self.api_key = api_key
        self.kwargs = kwargs
        self.closed = False
        self.calls = []
        FakeDataAPI.instances.append(self)

    def close(self):
        self.closed = True

    def search_page(
        self,
        query,
        *,
        type="all",
        sort="relevance",
        date=None,
        duration=None,
        features=None,
        enrich=True,
        page_token=None,
    ):
        self.calls.append(("search_page", query, type, sort, date, duration, features, enrich, page_token))
        if page_token is None:
            short = Video(id="short000001", title="Short", is_short=True)
            regular = Video(id="apivid00001", title="API Video", is_short=False)
            return [regular, short], "NEXT_TOKEN", 42
        return [Video(id="apivid00002", title="API Video 2")], None, 42

    def video(self, video_id):
        self.calls.append(("video", video_id))
        if video_id == "gone0000001":
            raise NotFoundError("missing")
        return Video(id=video_id, title="API Video Detail")

    def channel(self, kind, value):
        self.calls.append(("channel", kind, value))
        return Channel(id="UC" + "x" * 22, title="API Channel", handle="@ApiChannel")

    def playlist(self, playlist_id, *, enrich=True):
        self.calls.append(("playlist", playlist_id, enrich))
        return Playlist(
            id=playlist_id,
            title="API Playlist",
            video_count=2,
            videos=[Video(id="apivid00001", title="API Video", playlist_id=playlist_id, index=0)],
            continuation="PL_NEXT",
            _next_index=1,
        )

    def playlist_page(self, playlist_id, page_token=None, *, enrich=True):
        self.calls.append(("playlist_page", playlist_id, page_token, enrich))
        if page_token == "PL_NEXT":
            return [Video(id="apivid00002", title="API Video 2")], None
        return [], None

    def trending(self, region=None, page_token=None):
        self.calls.append(("trending", region, page_token))
        if page_token is None:
            return [Video(id="apivid00001", title="Trending 1")], "TREND_NEXT"
        return [Video(id="apivid00002", title="Trending 2")], None


@pytest.fixture
def fake_dataapi(monkeypatch):
    FakeDataAPI.instances = []
    monkeypatch.setattr(aio_module, "DataAPIBackend", FakeDataAPI)
    return FakeDataAPI


def test_async_dataapi_search(fake_dataapi):
    async def main():
        yt = AsyncTubeSeek(api_key="ASYNCKEY", language="si", region="LK", max_retries=1)
        assert yt.backend == "dataapi"
        assert len(fake_dataapi.instances) == 1
        backend = fake_dataapi.instances[0]
        assert backend.api_key == "ASYNCKEY"
        assert backend.kwargs["language"] == "si"
        assert backend.kwargs["region"] == "LK"

        results = await yt.search(
            "kottu",
            type="video",
            sort="views",
            date="week",
            duration="short",
            features=["hd", "cc"],
            include_shorts=False,
        )
        assert isinstance(results, SearchResults)
        assert [v.id for v in results.videos] == ["apivid00001"]
        assert results.shorts == []
        assert results.estimated == 42
        assert results.continuation == "NEXT_TOKEN"
        assert results.has_more is True
        assert backend.calls[0] == (
            "search_page",
            "kottu",
            "video",
            "views",
            "week",
            "short",
            ["hd", "cc"],
            True,
            None,
        )

        page2 = await results.next_page()
        assert [v.id for v in page2.videos] == ["apivid00002"]
        assert page2.has_more is False
        assert await page2.next_page() is None
        assert backend.calls[1][-1] == "NEXT_TOKEN"
        assert backend.calls[1][1] == "kottu"

        # limit expansion works through the async fetch_next coroutines
        backend.calls.clear()
        limited = await yt.search("kottu", limit=3)
        assert [v.id for v in limited.videos] == ["apivid00001", "apivid00002"]
        assert limited.has_more is False
        assert [call[-1] for call in backend.calls] == [None, "NEXT_TOKEN"]

        await yt.aclose()
        await yt.aclose()
        assert backend.closed is True

    run(main())


def test_async_dataapi_search_passes_string_feature_and_shorts_filter(fake_dataapi):
    async def main():
        yt = AsyncTubeSeek(api_key="ASYNCKEY")
        backend = fake_dataapi.instances[-1]
        results = await yt.search("q", features="4k", include_shorts=True)
        assert backend.calls[-1][6] == ["4k"]
        assert len(results.items) == 2
        await yt.aclose()

    run(main())


def test_async_dataapi_video_and_channel(fake_dataapi):
    async def main():
        yt = AsyncTubeSeek(api_key="ASYNCKEY")
        backend = fake_dataapi.instances[-1]

        video = await yt.video("https://youtu.be/dQw4w9WgXcQ")
        assert video.id == "dQw4w9WgXcQ"
        assert video.title == "API Video Detail"
        assert backend.calls[-1] == ("video", "dQw4w9WgXcQ")

        with pytest.raises(NotFoundError):
            await yt.video("gone0000001")
        with pytest.raises(InvalidInputError):
            await yt.video("bad id")

        channel = await yt.channel("@ApiChannel")
        assert channel.id == "UC" + "x" * 22
        assert channel.title == "API Channel"
        assert backend.calls[-1] == ("channel", "handle", "@ApiChannel")

        await yt.channel(f"https://www.youtube.com/channel/UC{'y' * 22}")
        assert backend.calls[-1] == ("channel", "id", "UC" + "y" * 22)
        await yt.channel("Just A Name")
        assert backend.calls[-1] == ("channel", "query", "Just A Name")
        await yt.aclose()

    run(main())


def test_async_dataapi_playlist(fake_dataapi):
    async def main():
        yt = AsyncTubeSeek(api_key="ASYNCKEY")
        backend = fake_dataapi.instances[-1]

        playlist = await yt.playlist("PLdataplaylist001")
        assert playlist.id == "PLdataplaylist001"
        assert playlist.title == "API Playlist"
        assert [v.id for v in playlist.videos] == ["apivid00001"]
        assert playlist.has_more is True
        assert backend.calls[-1] == ("playlist", "PLdataplaylist001", True)

        page2 = await playlist.next_page()
        assert page2.id == "PLdataplaylist001"
        assert page2.title == "API Playlist"
        assert page2.video_count == 2
        assert [v.id for v in page2.videos] == ["apivid00002"]
        assert page2.videos[0].playlist_id == "PLdataplaylist001"
        assert page2.videos[0].index == 1  # start_index from template._next_index
        assert page2.has_more is False
        assert await page2.next_page() is None
        assert backend.calls[-1] == ("playlist_page", "PLdataplaylist001", "PL_NEXT", True)

        backend.calls.clear()
        limited = await yt.playlist("PLdataplaylist001", limit=2, enrich=False)
        assert [v.id for v in limited.videos] == ["apivid00001", "apivid00002"]
        assert limited.has_more is False
        assert backend.calls[0] == ("playlist", "PLdataplaylist001", False)
        assert backend.calls[1] == ("playlist_page", "PLdataplaylist001", "PL_NEXT", False)

        await yt.aclose()

    run(main())


def test_async_dataapi_trending_and_errors(fake_dataapi):
    async def main():
        yt = AsyncTubeSeek(api_key="ASYNCKEY", region="LK")
        backend = fake_dataapi.instances[-1]

        page = await yt.trending()
        assert [v.id for v in page] == ["apivid00001"]
        assert page.has_more is True
        assert backend.calls[-1] == ("trending", "LK", None)

        page2 = await page.next_page()
        assert [v.id for v in page2] == ["apivid00002"]
        assert page2.has_more is False
        assert backend.calls[-1] == ("trending", "LK", "TREND_NEXT")

        limited = await yt.trending("US", limit=2)
        assert [v.id for v in limited] == ["apivid00001", "apivid00002"]
        assert limited.has_more is False

        # Backend exceptions propagate unchanged through asyncio.to_thread.
        def boom(*args, **kwargs):
            raise InvalidAPIKeyError("bad key", status_code=400, reason="API_KEY_INVALID")

        backend.search_page = boom
        with pytest.raises(InvalidAPIKeyError):
            await yt.search("x")

        await yt.aclose()

    run(main())


def test_async_dataapi_closes_backend_on_context_exit(fake_dataapi):
    async def main():
        async with AsyncTubeSeek(api_key="ASYNCKEY") as yt:
            await yt.video("apivid00001")
            backend = fake_dataapi.instances[-1]
            assert backend.closed is False
        assert backend.closed is True
        assert yt.backend == "dataapi"

    run(main())
