#This file generate  by AI
import asyncio
import json
from datetime import datetime, timezone

import httpx
import pytest
from conftest import (
    CHANNEL_C,
    CHANNEL_D,
    CHANNEL_E,
    SEARCH_CHANNELS,
    WATCH_PAGE_HTML,
)

import tubeseek.aio as aio_module
from tubeseek import (
    AsyncTubeSeek,
    Channel,
    HTTPError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    Playlist,
    RateLimitError,
    SearchResults,
    Video,
    VideoUnavailableError,
)
from tubeseek.client import (
    CHANNEL_TAB_PARAMS,
    INNERTUBE_BASE,
    SUGGEST_URL,
    WATCH_PAGE_USER_AGENT,
)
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
        # Keep legacy request-count tests focused on their own calls; comment-count tests opt in.
        kwargs.setdefault("comment_counts", False)
        http = http_client or httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
        yt = AsyncTubeSeek(http_client=http, **kwargs)
        clients.append(yt)
        return yt

    yield factory
    for yt in clients:
        run(yt.aclose())


# --------------------------------------------------------------------------- construction / lifecycle


def test_async_configuration_and_context_manager(fake, make_async):
    with pytest.raises(TypeError):
        AsyncTubeSeek(api_key="KEY")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        AsyncTubeSeek(backend="dataapi")  # type: ignore[call-arg]
    with pytest.raises(InvalidInputError):
        AsyncTubeSeek(max_retries=-2)

    async def main():
        async with make_async(language="si", region="LK") as yt:
            assert not hasattr(yt, "api_key")
            assert not hasattr(yt, "backend")
            assert not hasattr(yt, "trending")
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
        watch = [r for r in gets_to(fake, "www.youtube.com") if r.url.path == "/watch"]
        assert len(watch) == 1
        assert watch[0].headers["user-agent"] == WATCH_PAGE_USER_AGENT
        assert watch[0].url.params["v"] == "oembed00001"

        fake.oembed_status = 404
        with pytest.raises(VideoUnavailableError) as excinfo:
            await yt.video("gone0000001")
        assert "gone0000001" in str(excinfo.value)

    run(main())


def test_async_video_watch_page_fallback(fake, make_async):
    fake.watch_pages["oembed00001"] = WATCH_PAGE_HTML

    async def main():
        yt = make_async()
        video = await yt.video("oembed00001")
        assert video.title == "Watch Video"
        assert video.duration == 872
        assert video.timestamp == "14:32"
        assert video.views == 85405
        assert video.like_count == 1496
        assert video.category == "Music"
        assert video.channel == Channel(id=CHANNEL_E, title="Watch Channel", handle="@watchhandle")
        assert video.thumbnails[0].url == "https://i.ytimg.com/vi/watch000001/maxresdefault.jpg"
        assert video.captions[0].language_code == "en"
        assert video.captions[1].is_auto_generated is True
        assert video.is_family_safe is True
        assert video.is_unlisted is False
        assert video.is_embeddable is True
        assert video.available_countries == ["US", "LK"]
        assert video.description == "Watch description"
        assert video.published_at == datetime(2024, 1, 15, tzinfo=timezone.utc)
        assert video.published_text is not None and video.published_text.endswith("ago")
        oembed = [r for r in gets_to(fake, "www.youtube.com") if r.url.path == "/oembed"]
        assert oembed == []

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
        assert [link.title for link in channel.links] == ["Facebook", "Instagram", "TikTok"]
        assert channel.links[0].url == "https://www.facebook.com/LofiGirl"
        assert len(gets_to(fake, "www.youtube.com")) == 1

        # Cached handle resolution: only the channel brows (home + About) are repeated.
        fake.requests.clear()
        again = await yt.channel("@LofiGirl")
        assert again.id == CHANNEL_D
        assert [endpoint_of(r) for r in fake.requests] == ["browse", "browse"]
        assert [link.title for link in again.links] == ["Facebook", "Instagram", "TikTok"]

        # Handle page 404 -> channel search fallback only accepts a matching handle.
        fake.requests.clear()
        channel = await yt.channel("@ChannelC")
        assert channel.id == CHANNEL_C
        assert [r.method for r in fake.requests] == ["GET", "POST", "POST"]
        assert body_of(posts_to(fake, "search")[0])["params"] == encode_search_params(type="channel")

        # Unrelated handles and nonsense plain names raise NotFoundError.
        fake.requests.clear()
        with pytest.raises(NotFoundError):
            await yt.channel("@this-handle-does-not-exist-xyz-123")
        assert [r.method for r in fake.requests] == ["GET", "POST"]

        fake.requests.clear()
        with pytest.raises(NotFoundError):
            await yt.channel("this-channel-should-not-exist-xyz-123")
        assert [r.method for r in fake.requests] == ["POST"]

        # Plain name and /c/ path also go through search.
        fake.requests.clear()
        assert (await yt.channel("Channel C")).id == CHANNEL_C
        assert gets_to(fake, "www.youtube.com") == []

        fake.requests.clear()
        assert (await yt.channel("https://www.youtube.com/c/SomeName")).id == CHANNEL_C
        assert str(gets_to(fake, "www.youtube.com")[0].url) == "https://www.youtube.com/c/SomeName"
        assert posts_to(fake, "search") == []

        # Not found: empty search results / empty browse payload.
        fake.channel_search_response = {"contents": {}}
        with pytest.raises(NotFoundError):
            await yt.channel("@Nobody")
        fake.channel_search_response = SEARCH_CHANNELS
        fake.channel_browses[CHANNEL_C] = {}
        with pytest.raises(NotFoundError):
            await yt.channel("@ChannelC")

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
        # The trimmed leftover video stays reachable via next_page() without a request.
        assert playlist.has_more is True
        assert playlist.continuation is None
        assert len(posts_to(fake, "browse")) == 2
        fake.requests.clear()
        leftover = await playlist.next_page()
        assert [v.id for v in leftover] == ["plvideo0005"]
        assert [v.index for v in leftover.videos] == [4]
        assert leftover.has_more is False
        assert await leftover.next_page() is None
        assert fake.requests == []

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
        fake.requests.clear()
        second = await playlist.next_page()
        assert [v.id for v in second] == ["plvideo0002"]
        assert [v.index for v in second.videos] == [1]
        assert second.has_more is True
        assert second.continuation == "PLAYLIST_PAGE_2"
        assert fake.requests == []
        third = await second.next_page()
        assert [v.id for v in third] == ["plvideo0003", "plvideo0004", "plvideo0005"]
        assert [v.index for v in third.videos] == [2, 3, 4]
        assert third.has_more is False
        assert await third.next_page() is None
        [continuation_browse] = posts_to(fake, "browse")
        assert body_of(continuation_browse)["continuation"] == "PLAYLIST_PAGE_2"

        with pytest.raises(NotFoundError):
            await yt.playlist("PLemptyplaylist1")
        with pytest.raises(InvalidInputError):
            await yt.playlist("not a playlist")
        with pytest.raises(InvalidInputError):
            await yt.playlist("PLtestplaylist001", limit=-1)

    run(main())


@pytest.mark.parametrize("status", [400, 404])
def test_async_playlist_http_400_or_404_becomes_not_found(fake, make_async, status):
    async def main():
        yt = make_async()
        fake.fail_next_with.append(httpx.Response(status, text="invalid playlist"))
        with pytest.raises(NotFoundError) as excinfo:
            await yt.playlist("PL-tOJVPJtQepKeT9W0fdomqiyqc4NGze")
        message = str(excinfo.value).lower()
        assert "not found" in message
        assert "complete" in message
        assert len(fake.requests) == 1

    run(main())


# --------------------------------------------------------------------------- transport errors


def test_async_comment_counts(fake, make_async):
    async def main():
        fake.comment_counts = {
            "vid00000001": "1.2K",
            "cvid0000001": "6",
            "cvid0000002": "3",
            "plvideo0001": "11",
            "plvideo0002": "22",
            "dQw4w9WgXcQ": "2.4M",
        }
        yt = make_async(comment_counts=True)
        assert yt.comment_counts is True
        results = await yt.search("x")
        assert results.videos[0].comment_count == 1200
        assert results.videos[1].comment_count is None

        page = await yt.channel_videos(CHANNEL_D)
        assert [v.comment_count for v in page] == [6, 3]

        playlist = await yt.playlist("PLtestplaylist001", limit=1)
        assert [v.id for v in playlist.videos] == ["plvideo0001"]
        assert [v.comment_count for v in playlist.videos] == [11]

        video = await yt.video("dQw4w9WgXcQ")
        assert video.comment_count == 2_400_000

        # Disabled -> no extra /next requests.
        fake.requests.clear()
        plain = make_async()
        assert plain.comment_counts is False
        assert (await plain.search("x")).videos[0].comment_count is None
        assert posts_to(fake, "next") == []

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
