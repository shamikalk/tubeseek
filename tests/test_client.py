import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import (
    CHANNEL_A,
    CHANNEL_C,
    CHANNEL_D,
    CHANNEL_E,
    CHANNEL_K,
    SEARCH_CHANNELS,
)

from tubeseek import (
    BackendNotSupportedError,
    Channel,
    ConfigurationError,
    HTTPError,
    InvalidAPIKeyError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    Page,
    Playlist,
    QuotaExceededError,
    RateLimitError,
    SearchResults,
    TubeSeek,
    Video,
    VideoUnavailableError,
)
from tubeseek._dataapi import APIError
from tubeseek.client import CHANNEL_TAB_PARAMS, INNERTUBE_BASE, SUGGEST_URL
from tubeseek.filters import encode_search_params


@pytest.fixture
def make_client(fake, make_sync_client):
    def factory(*, http_client=None, **kwargs):
        kwargs.setdefault("retry_backoff", 0)
        http = http_client or make_sync_client()
        return TubeSeek(http_client=http, **kwargs)

    return factory


def body_of(request: httpx.Request) -> dict:
    return json.loads(request.content.decode("utf-8"))


def endpoint_of(request: httpx.Request) -> str:
    return request.url.path.rsplit("/", 1)[-1]


def posts_to(fake, endpoint: str):
    return [r for r in fake.requests if r.method == "POST" and endpoint_of(r) == endpoint]


def gets_to(fake, host: str):
    return [r for r in fake.requests if r.method == "GET" and r.url.host == host]


# --------------------------------------------------------------------------- construction / lifecycle


def test_backend_selection_and_configuration(fake, make_client):
    with make_client() as yt:
        assert yt.backend == "innertube"
        assert yt._api is None
        assert yt.language == "en"
        assert yt.region == "US"

    yt = make_client(api_key="KEY")
    assert yt.backend == "dataapi"
    assert yt._api is not None
    yt.close()
    yt.close()  # idempotent

    yt = make_client(api_key="KEY", backend="innertube")
    assert yt.backend == "innertube"
    assert yt._api is None

    yt = make_client(backend="innertube", language="si", region="LK")
    assert yt.backend == "innertube"
    assert yt.language == "si"
    assert yt.region == "LK"


def test_invalid_configuration():
    with pytest.raises(ConfigurationError):
        TubeSeek(backend="dataapi")
    with pytest.raises(InvalidInputError):
        TubeSeek(backend="bogus")
    with pytest.raises(InvalidInputError):
        TubeSeek(max_retries=-1)


def test_user_supplied_http_client_is_not_closed(fake, make_sync_client):
    http = make_sync_client()
    yt = TubeSeek(http_client=http)
    yt.close()
    # Still usable after close() because the caller owns the client.
    assert not http.is_closed


# --------------------------------------------------------------------------- search (Innertube)


def test_search_sends_correct_request_and_builds_results(fake, make_client):
    yt = make_client(language="si", region="LK")
    results = yt.search("  lofi hip hop  ")

    assert isinstance(results, SearchResults)
    assert isinstance(results, Page)
    assert len(results) == 8
    assert results.estimated == 123456
    assert results.has_more is True
    assert results.continuation == "SEARCH_PAGE_2"

    assert [v.id for v in results.videos] == [
        "vid00000001",
        "live0000001",
        "upcom000001",
        "lockvid0001",
    ]
    assert [v.id for v in results.shorts] == ["short000001", "reel0000001"]
    assert [c.id for c in results.channels] == [CHANNEL_C]
    assert [p.id for p in results.playlists] == ["PLabcdefghijklmnop"]

    [request] = fake.requests
    assert request.method == "POST"
    assert str(request.url).startswith(f"{INNERTUBE_BASE}/search?prettyPrint=false")
    payload = body_of(request)
    assert payload["query"] == "lofi hip hop"
    assert "params" not in payload
    assert "continuation" not in payload
    context = payload["context"]["client"]
    assert context["clientName"] == "WEB"
    assert context["clientVersion"] == "2.20240726.00.00"
    assert context["hl"] == "si"
    assert context["gl"] == "LK"
    assert context["originalUrl"] == "https://www.youtube.com/"


@pytest.mark.parametrize("query", ["", "   ", None, 123])
def test_search_rejects_invalid_queries(make_client, query):
    yt = make_client()
    with pytest.raises(InvalidInputError):
        yt.search(query)


def test_search_rejects_negative_limit_and_supports_zero(make_client, fake):
    yt = make_client()
    with pytest.raises(InvalidInputError):
        yt.search("x", limit=-1)
    results = yt.search("x", limit=0)
    assert list(results) == []
    assert results.has_more is True
    assert len(fake.requests) == 1


def test_search_filters_are_encoded_in_params(fake, make_client):
    yt = make_client()
    yt.search(
        "python",
        type="video",
        sort="views",
        date="week",
        duration="short",
        features=["hd", "cc"],
    )
    payload = body_of(fake.requests[-1])
    expected = encode_search_params(
        type="video", sort="views", date="week", duration="short", features=["hd", "cc"]
    )
    assert payload["params"] == expected
    assert payload["query"] == "python"

    # No filter combination -> no params at all.
    yt.search("python")
    assert "params" not in body_of(fake.requests[-1])


def test_search_variants_use_the_right_type(fake, make_client):
    yt = make_client()

    yt.search_videos("q", sort="popularity", date="month", duration="long", features="4k")
    assert body_of(fake.requests[-1])["params"] == encode_search_params(
        type="video", sort="popularity", date="month", duration="long", features=["4k"]
    )

    yt.search_channels("q")
    assert body_of(fake.requests[-1])["params"] == encode_search_params(type="channel")

    yt.search_playlists("q")
    assert body_of(fake.requests[-1])["params"] == encode_search_params(type="playlist")


def test_search_invalid_filters_raise_before_any_request(fake, make_client):
    yt = make_client()
    with pytest.raises(InvalidInputError):
        yt.search("x", sort="upload_date")
    with pytest.raises(InvalidInputError):
        yt.search("x", type="nope")
    with pytest.raises(InvalidInputError):
        yt.search("x", date="yesterday")
    with pytest.raises(InvalidInputError):
        yt.search("x", duration="epic")
    with pytest.raises(InvalidInputError):
        yt.search("x", features=["8k"])
    assert fake.requests == []


def test_search_include_shorts_false(fake, make_client):
    yt = make_client()
    results = yt.search("x", include_shorts=False)
    assert len(results) == 6
    assert results.shorts == []
    assert [v.id for v in results.videos] == [
        "vid00000001",
        "live0000001",
        "upcom000001",
        "lockvid0001",
    ]

    # Shorts stay filtered across pages as well.
    results = yt.search("x", include_shorts=False, limit=20)
    assert results.shorts == []
    assert [v.id for v in results.videos][-3:] == ["vid00000011", "vid00000012", "vid00000021"]


def test_search_manual_pagination(fake, make_client):
    yt = make_client()
    page1 = yt.search("x")
    assert page1.estimated == 123456
    assert page1.has_more is True

    page2 = page1.next_page()
    assert [v.id for v in page2.videos] == ["vid00000011", "vid00000012"]
    assert page2.estimated is None
    assert page2.has_more is True

    page3 = page2.next_page()
    assert [v.id for v in page3.videos] == ["vid00000021"]
    assert page3.has_more is False
    assert page3.next_page() is None

    search_posts = posts_to(fake, "search")
    assert len(search_posts) == 3
    assert body_of(search_posts[1]) == {
        "context": body_of(search_posts[1])["context"],
        "continuation": "SEARCH_PAGE_2",
    }
    assert body_of(search_posts[2])["continuation"] == "SEARCH_PAGE_3"


def test_search_limit_paginates_and_trims(fake, make_client):
    yt = make_client()

    results = yt.search("x", limit=9)
    assert len(results) == 9
    assert [v.id for v in results.videos][-1] == "vid00000011"
    assert results.continuation == "SEARCH_PAGE_3"
    assert results.has_more is True
    assert len(posts_to(fake, "search")) == 2

    # Continuing from a trimmed page fetches the next untouched page.
    last = results.next_page()
    assert [v.id for v in last.videos] == ["vid00000021"]
    assert last.has_more is False

    fake.requests.clear()
    results = yt.search("x", limit=11)
    assert len(results) == 11
    assert results.continuation is None
    assert results.has_more is False
    assert len(posts_to(fake, "search")) == 3

    fake.requests.clear()
    results = yt.search("x", limit=100)
    assert len(results) == 11
    assert results.has_more is False
    assert len(posts_to(fake, "search")) == 3


def test_search_limit_within_first_page_does_not_paginate(fake, make_client):
    yt = make_client()
    results = yt.search("x", limit=3)
    assert len(results) == 3
    assert results.continuation == "SEARCH_PAGE_2"
    assert results.has_more is True
    assert len(fake.requests) == 1


# --------------------------------------------------------------------------- suggest


def test_suggest(fake, make_client):
    yt = make_client()
    assert yt.suggest("  lofi ") == ["lofi hip hop", "lofi girl", "lofi beats"]

    [request] = fake.requests
    assert str(request.url).startswith(SUGGEST_URL)
    assert dict(request.url.params) == {
        "client": "youtube",
        "ds": "yt",
        "hl": "en",
        "gl": "US",
        "q": "lofi",
    }


def test_suggest_overrides_language_and_region(fake, make_client):
    yt = make_client()
    yt.suggest("kottu", language="si", region="LK")
    params = dict(fake.requests[-1].url.params)
    assert params["hl"] == "si"
    assert params["gl"] == "LK"
    assert params["q"] == "kottu"


def test_suggest_rejects_empty_query(fake, make_client):
    yt = make_client()
    with pytest.raises(InvalidInputError):
        yt.suggest("   ")
    assert fake.requests == []


# --------------------------------------------------------------------------- video


def test_video_by_url(fake, make_client):
    yt = make_client()
    video = yt.video("https://youtu.be/dQw4w9WgXcQ")

    assert isinstance(video, Video)
    assert video.id == "dQw4w9WgXcQ"
    assert video.title == "Player Video"
    assert video.duration == 212
    assert video.views == 1_500_000_000
    assert video.like_count == 15_000_000
    assert video.keywords == ["music", "pop"]
    assert video.description == "Description here"
    assert video.published_at == datetime(2009, 10, 25, tzinfo=timezone.utc)
    assert video.channel == Channel(id=CHANNEL_E, title="Player Channel")

    [request] = posts_to(fake, "player")
    payload = body_of(request)
    assert payload["videoId"] == "dQw4w9WgXcQ"
    assert payload["contentCheckOk"] is True
    assert payload["racyCheckOk"] is True
    assert "context" in payload


def test_video_invalid_id_makes_no_request(fake, make_client):
    yt = make_client()
    with pytest.raises(InvalidInputError):
        yt.video("not a video")
    assert fake.requests == []


def test_video_unavailable_raises_video_unavailable_error(fake, make_client):
    fake.oembed_status = 404
    yt = make_client()
    with pytest.raises(VideoUnavailableError) as excinfo:
        yt.video("gone0000001")
    assert "Video unavailable" in str(excinfo.value)
    assert "gone0000001" in str(excinfo.value)
    assert len(posts_to(fake, "player")) == 1
    oembed = gets_to(fake, "www.youtube.com")
    assert len(oembed) == 1
    assert oembed[0].url.path == "/oembed"


def test_video_falls_back_to_oembed(fake, make_client):
    yt = make_client()
    video = yt.video("oembed00001")
    assert video.id == "oembed00001"
    assert video.title == "oEmbed Title"
    assert video.channel == Channel(title="oEmbed Author")
    assert video.thumbnail_url == "https://i.ytimg.com/vi/oembed00001/hqdefault.jpg"

    [oembed] = gets_to(fake, "www.youtube.com")
    assert oembed.url.params["format"] == "json"
    assert oembed.url.params["url"] == "https://www.youtube.com/watch?v=oembed00001"


def test_video_live(fake, make_client):
    yt = make_client()
    video = yt.video("live0000001")
    assert video.title == "Live Stream"
    assert video.is_live is True


# --------------------------------------------------------------------------- related


def test_related_and_pagination(fake, make_client):
    yt = make_client()
    page = yt.related("dQw4w9WgXcQ")

    assert isinstance(page, Page)
    assert [v.id for v in page] == ["relvid00001", "relvid00002"]  # shorts hidden by default
    assert page.has_more is True
    first = page[0]
    assert first.title == "Related Video One"
    assert first.views == 31_000
    assert first.views_text == "31K"
    assert first.duration == 185
    assert first.channel.id == "UC" + "b" * 22
    assert page[1].views == 2_000_000
    assert page[1].published_text == "1 year ago"

    page2 = page.next_page()
    assert [v.id for v in page2] == ["relvid00021"]
    assert page2.has_more is False
    assert page2.next_page() is None

    next_posts = posts_to(fake, "next")
    assert body_of(next_posts[0])["videoId"] == "dQw4w9WgXcQ"
    assert body_of(next_posts[1])["continuation"] == "RELATED_PAGE_2"


def test_related_include_shorts_and_limit(fake, make_client):
    yt = make_client()
    page = yt.related("dQw4w9WgXcQ", include_shorts=True)
    assert [v.id for v in page] == ["relvid00001", "relvid00002", "relshort001"]
    assert page[2].is_short is True
    assert page.has_more is True

    fake.requests.clear()
    page = yt.related("dQw4w9WgXcQ", include_shorts=True, limit=4)
    assert [v.id for v in page] == ["relvid00001", "relvid00002", "relshort001", "relvid00021"]
    assert page.has_more is False
    assert len(posts_to(fake, "next")) == 2
    # The continuation request must not re-send videoId.
    assert "videoId" not in body_of(posts_to(fake, "next")[1])

    fake.requests.clear()
    page = yt.related("dQw4w9WgXcQ", limit=1)
    assert [v.id for v in page] == ["relvid00001"]
    assert page.continuation == "RELATED_PAGE_2"
    assert page.has_more is True
    assert len(posts_to(fake, "next")) == 1


# --------------------------------------------------------------------------- channel


def test_channel_by_id(fake, make_client):
    yt = make_client()
    channel = yt.channel(CHANNEL_D)

    assert isinstance(channel, Channel)
    assert channel.id == CHANNEL_D
    assert channel.title == "Lofi Girl"
    assert channel.handle == "@LofiGirl"
    assert channel.subscribers == 15_800_000
    assert channel.video_count == 1234
    assert channel.verified is True
    assert channel.description == "Calming beats to relax/study to."
    assert channel.thumbnail_url == "https://yt3.ggpht.com/banner=s160"

    # No handle lookup page needed for a direct id.
    assert gets_to(fake, "www.youtube.com") == []
    [browse] = posts_to(fake, "browse")
    assert body_of(browse)["browseId"] == CHANNEL_D
    assert "params" not in body_of(browse)


def test_channel_by_handle_uses_canonical_page_and_caches(fake, make_client):
    yt = make_client()
    channel = yt.channel("@LofiGirl")
    assert channel.id == CHANNEL_D
    assert channel.title == "Lofi Girl"

    page_requests = [r for r in fake.requests if r.method == "GET"]
    assert len(page_requests) == 1
    assert str(page_requests[0].url) == "https://www.youtube.com/@LofiGirl"

    # Resolving the same handle again is served from cache (only the browse call is new).
    fake.requests.clear()
    again = yt.channel("@LofiGirl")
    assert again.id == CHANNEL_D
    assert [endpoint_of(r) for r in fake.requests] == ["browse"]


def test_channel_by_url_handle_and_channel_url(fake, make_client):
    yt = make_client()
    assert yt.channel("https://www.youtube.com/@LofiGirl/videos").id == CHANNEL_D
    fake.requests.clear()
    assert yt.channel(f"https://www.youtube.com/channel/{CHANNEL_D}").id == CHANNEL_D
    assert gets_to(fake, "www.youtube.com") == []


def test_channel_handle_falls_back_to_channel_search(fake, make_client):
    yt = make_client()
    channel = yt.channel("@Missing")

    # Handle page 404 -> search (type=channel) -> browse the first channel result.
    assert channel.id == CHANNEL_C
    assert channel.title == "Channel C"
    assert [r.method for r in fake.requests] == ["GET", "POST", "POST"]
    search_post = posts_to(fake, "search")[0]
    payload = body_of(search_post)
    assert payload["query"] == "Missing"
    assert payload["params"] == encode_search_params(type="channel")


def test_channel_by_name_and_custom_path(fake, make_client):
    yt = make_client()
    channel = yt.channel("Some Channel Name")
    assert channel.id == CHANNEL_C
    assert gets_to(fake, "www.youtube.com") == []
    assert body_of(posts_to(fake, "search")[0])["query"] == "Some Channel Name"

    fake.requests.clear()
    channel = yt.channel("https://www.youtube.com/c/SomeName")
    assert channel.id == CHANNEL_C
    page_requests = gets_to(fake, "www.youtube.com")
    assert [str(r.url) for r in page_requests] == ["https://www.youtube.com/c/SomeName"]
    assert body_of(posts_to(fake, "search")[0])["query"] == "SomeName"


def test_channel_not_found(fake, make_client):
    yt = make_client()

    fake.channel_search_response = {"contents": {}}
    with pytest.raises(NotFoundError):
        yt.channel("@Nobody")

    fake.requests.clear()
    fake.channel_search_response = SEARCH_CHANNELS
    fake.channel_browses[CHANNEL_C] = {}  # browse response without any channel data
    with pytest.raises(NotFoundError):
        yt.channel("@Missing")


def test_channel_videos_pagination(fake, make_client):
    yt = make_client()
    page = yt.channel_videos(CHANNEL_D)

    assert isinstance(page, Page)
    assert [v.id for v in page] == ["cvid0000001", "cvid0000002"]
    assert page.has_more is True

    [browse] = posts_to(fake, "browse")
    payload = body_of(browse)
    assert payload["browseId"] == CHANNEL_D
    assert payload["params"] == CHANNEL_TAB_PARAMS["videos"] == "EgZ2aWRlb3PyBgQKAjoA"

    page2 = page.next_page()
    assert [v.id for v in page2] == ["cvid0000003"]
    assert page2.has_more is False
    assert page2.next_page() is None

    continuation_browse = posts_to(fake, "browse")[1]
    assert body_of(continuation_browse)["continuation"] == "CHVIDEOS_P2"
    assert "browseId" not in body_of(continuation_browse)


def test_channel_tabs_shorts_playlists_and_limit(fake, make_client):
    yt = make_client()

    shorts = yt.channel_shorts(CHANNEL_D)
    assert [v.id for v in shorts] == ["chshort0001"]
    assert shorts[0].is_short is True
    assert shorts.has_more is True
    assert body_of(posts_to(fake, "browse")[-1])["params"] == CHANNEL_TAB_PARAMS["shorts"]
    assert [v.id for v in shorts.next_page()] == ["chshort0002"]
    assert posts_to(fake, "browse")[-1] and body_of(posts_to(fake, "browse")[-1])[
        "continuation"
    ] == "CHSHORTS_P2"

    fake.requests.clear()
    playlists = yt.channel_playlists(CHANNEL_D)
    assert [p.id for p in playlists] == ["PLchannelPl0001", "PLchannelPl0002"]
    assert all(isinstance(p, Playlist) for p in playlists)
    assert playlists.has_more is True
    assert body_of(posts_to(fake, "browse")[0])["params"] == CHANNEL_TAB_PARAMS["playlists"]
    assert [p.id for p in playlists.next_page()] == ["PLchannelPl0003"]

    fake.requests.clear()
    page = yt.channel_videos(CHANNEL_D, limit=1)
    assert [v.id for v in page] == ["cvid0000001"]
    assert page.has_more is True
    assert len(posts_to(fake, "browse")) == 1

    fake.requests.clear()
    page = yt.channel_videos(CHANNEL_D, limit=3)
    assert [v.id for v in page] == ["cvid0000001", "cvid0000002", "cvid0000003"]
    assert page.has_more is False
    assert len(posts_to(fake, "browse")) == 2


def test_channel_tab_resolves_handle_first(fake, make_client):
    yt = make_client()
    page = yt.channel_videos("@LofiGirl", limit=1)
    assert [v.id for v in page] == ["cvid0000001"]
    assert [r.method for r in fake.requests] == ["GET", "POST"]


# --------------------------------------------------------------------------- playlist


def test_playlist_fetch_and_pagination(fake, make_client):
    yt = make_client()
    playlist = yt.playlist("https://www.youtube.com/playlist?list=PLtestplaylist001")

    assert isinstance(playlist, Playlist)
    assert playlist.id == "PLtestplaylist001"
    assert playlist.title == "Playlist Title"
    assert playlist.channel.id == "UC" + "b" * 22
    assert playlist.channel.title == "Owner Channel"
    assert playlist.channel.handle == "@Owner"
    assert playlist.channel.thumbnail_url == "https://yt3.ggpht.com/owner=s48"
    assert playlist.video_count == 25
    assert playlist.views == 1234
    assert playlist.description == "Playlist description"
    assert [v.id for v in playlist] == ["plvideo0001", "plvideo0002"]
    assert [v.index for v in playlist.videos] == [0, 1]
    assert playlist.has_more is True
    assert list(playlist) == playlist.videos

    [browse] = posts_to(fake, "browse")
    assert body_of(browse)["browseId"] == "VLPLtestplaylist001"

    page2 = playlist.next_page()
    assert page2.id == playlist.id
    assert page2.title == playlist.title
    assert page2.channel == playlist.channel
    assert page2.video_count == 25
    assert [v.id for v in page2] == ["plvideo0003", "plvideo0004", "plvideo0005"]
    assert [v.index for v in page2.videos] == [2, 3, 4]
    assert all(v.playlist_id == "PLtestplaylist001" for v in page2.videos)
    assert page2.has_more is False
    assert page2.next_page() is None

    continuation_browse = posts_to(fake, "browse")[1]
    assert body_of(continuation_browse)["continuation"] == "PLAYLIST_PAGE_2"
    assert "browseId" not in body_of(continuation_browse)


def test_playlist_limit(fake, make_client):
    yt = make_client()

    playlist = yt.playlist("PLtestplaylist001", limit=4)
    assert [v.id for v in playlist] == [
        "plvideo0001",
        "plvideo0002",
        "plvideo0003",
        "plvideo0004",
    ]
    assert [v.index for v in playlist.videos] == [0, 1, 2, 3]
    assert playlist.has_more is False
    assert playlist.continuation is None
    assert playlist.next_page() is None
    assert len(posts_to(fake, "browse")) == 2

    fake.requests.clear()
    playlist = yt.playlist("PLtestplaylist001", limit=10)
    assert len(playlist.videos) == 5
    assert playlist.has_more is False
    assert len(posts_to(fake, "browse")) == 2

    fake.requests.clear()
    playlist = yt.playlist("PLtestplaylist001", limit=1)
    assert [v.id for v in playlist] == ["plvideo0001"]
    assert playlist.has_more is True
    assert playlist.continuation == "PLAYLIST_PAGE_2"
    assert len(posts_to(fake, "browse")) == 1
    # The trimmed playlist can still continue: next_page() fetches the following page.
    following = playlist.next_page()
    assert [v.id for v in following.videos] == ["plvideo0003", "plvideo0004", "plvideo0005"]
    assert [v.index for v in following.videos] == [2, 3, 4]

    fake.requests.clear()
    playlist = yt.playlist("PLtestplaylist001", limit=2)
    assert len(playlist.videos) == 2
    assert playlist.has_more is True
    assert len(posts_to(fake, "browse")) == 1

    with pytest.raises(InvalidInputError):
        yt.playlist("PLtestplaylist001", limit=-1)


def test_playlist_not_found_and_invalid_reference(fake, make_client):
    yt = make_client()
    with pytest.raises(NotFoundError):
        yt.playlist("PLemptyplaylist1")
    before = len(fake.requests)
    with pytest.raises(InvalidInputError):
        yt.playlist("not a playlist")
    assert len(fake.requests) == before


# --------------------------------------------------------------------------- trending / backends


def test_trending_not_supported_on_innertube(fake, make_client):
    yt = make_client()
    with pytest.raises(BackendNotSupportedError) as excinfo:
        yt.trending()
    assert "api_key" in str(excinfo.value)
    assert fake.requests == []


# --------------------------------------------------------------------------- transport / errors


def test_retries_transient_http_errors(fake, make_client):
    yt = make_client(max_retries=2)
    fake.fail_next_with.extend([httpx.Response(503, text="busy"), httpx.Response(429, text="slow")])

    results = yt.search("x")
    assert len(results) == 8
    assert len(fake.requests) == 3  # two failures + success


def test_gives_up_after_max_retries(fake, make_client):
    yt = make_client(max_retries=2)
    fake.fail_next_with.extend([httpx.Response(500, text="oops")] * 3)
    with pytest.raises(HTTPError) as excinfo:
        yt.search("x")
    assert excinfo.value.status_code == 500
    assert "search" in excinfo.value.url
    assert len(fake.requests) == 3


def test_rate_limit_error(fake, make_client):
    yt = make_client(max_retries=0)
    fake.fail_next_with.append(httpx.Response(429, text="slow down"))
    with pytest.raises(RateLimitError) as excinfo:
        yt.search("x")
    err = excinfo.value
    assert isinstance(err, HTTPError)
    assert err.status_code == 429
    assert "429" in str(err)


def test_not_found_http_error_is_not_retried(fake, make_client):
    yt = make_client(max_retries=3)
    fake.fail_next_with.append(httpx.Response(404, text="nope"))
    with pytest.raises(HTTPError) as excinfo:
        yt.search("x")
    assert excinfo.value.status_code == 404
    assert len(fake.requests) == 1


def test_network_errors_are_retried_then_wrapped(fake, make_client):
    yt = make_client(max_retries=1)
    fake.fail_next_with.append(httpx.ConnectError("boom"))
    assert len(yt.search("x")) == 8
    assert len(fake.requests) == 2

    fake.requests.clear()
    fake.fail_next_with.extend([httpx.ConnectError("boom"), httpx.ConnectError("boom")])
    with pytest.raises(NetworkError):
        yt.search("x")
    assert len(fake.requests) == 2


def test_non_json_response_raises_http_error(fake, make_client):
    yt = make_client()
    fake.fail_next_with.append(httpx.Response(200, text="<html>not json</html>"))
    with pytest.raises(HTTPError) as excinfo:
        yt.search("x")
    assert "non-JSON" in str(excinfo.value)
    assert excinfo.value.status_code == 200


# --------------------------------------------------------------------------- Data API backend


def test_dataapi_search_and_enrichment(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    assert yt.backend == "dataapi"

    results = yt.search("test query")
    assert [type(item).__name__ for item in results.items] == ["Video", "Channel", "Playlist"]
    assert results.estimated == 100
    assert results.continuation == "DATA_PAGE_2"
    assert results.has_more is True

    video = results.videos[0]
    assert video.id == "dapivid0001"
    assert video.title == "Data Video One"
    assert video.duration == 3723
    assert video.views == 12345
    assert video.views_text == "12,345 views"
    assert video.like_count == 678
    assert video.keywords == ["alpha", "beta"]
    assert video.description == "full desc"
    assert video.published_at == datetime(2024, 1, 15, 12, 30, tzinfo=timezone.utc)
    assert video.channel == Channel(id=CHANNEL_A, title="Channel A")

    assert results.channels[0].id == CHANNEL_C
    assert results.playlists[0].id == "PLdataplaylist01"
    assert results.playlists[0].channel == Channel(id=CHANNEL_A, title="Channel A")

    api_requests = gets_to(fake, "www.googleapis.com")
    assert len(api_requests) == 2
    search_req, videos_req = api_requests
    assert search_req.url.path == "/youtube/v3/search"
    assert dict(search_req.url.params) == {
        "key": "GOODKEY",
        "part": "snippet",
        "maxResults": "50",
        "q": "test query",
        "regionCode": "US",
        "relevanceLanguage": "en",
    }
    assert videos_req.url.path == "/youtube/v3/videos"
    assert videos_req.url.params["id"] == "dapivid0001"
    assert videos_req.url.params["part"] == "snippet,contentDetails,statistics"

    page2 = results.next_page()
    assert [v.id for v in page2.videos] == ["dapivid0002"]
    assert page2.videos[0].duration == 240
    assert page2.estimated == 100
    assert page2.has_more is False
    assert page2.next_page() is None
    assert dict(gets_to(fake, "www.googleapis.com")[2].url.params)["pageToken"] == "DATA_PAGE_2"


def test_dataapi_search_without_enrichment(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    results = yt.search("test", enrich=False)
    video = results.videos[0]
    assert video.duration is None
    assert video.views is None
    assert video.like_count is None
    assert video.keywords == []
    assert len(gets_to(fake, "www.googleapis.com")) == 1


def test_dataapi_search_filters(fake, make_client):
    yt = make_client(api_key="GOODKEY", region="LK", language="si")
    before = datetime.now(timezone.utc)
    yt.search(
        "kottu",
        type="video",
        sort="views",
        date="week",
        duration="short",
        features=["hd", "live", "4k"],
        enrich=False,
    )
    params = dict(gets_to(fake, "www.googleapis.com")[-1].url.params)
    assert params["type"] == "video"
    assert params["order"] == "viewCount"
    assert params["videoDuration"] == "short"
    assert params["eventType"] == "live"
    assert params["videoDefinition"] == "high"
    assert params["regionCode"] == "LK"
    assert params["relevanceLanguage"] == "si"
    assert params["key"] == "GOODKEY"
    published_after = datetime.strptime(params["publishedAfter"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc
    )
    assert before - timedelta(days=7, seconds=10) <= published_after <= datetime.now(
        timezone.utc
    ) - timedelta(days=7) + timedelta(seconds=10)

    # Relevance sort is the API default and must not be sent.
    fake.requests.clear()
    yt.search("kottu", enrich=False)
    params = dict(gets_to(fake, "www.googleapis.com")[-1].url.params)
    assert "order" not in params
    assert "type" not in params
    assert "videoDuration" not in params
    assert "eventType" not in params
    assert "publishedAfter" not in params

    # Features without an API equivalent are validated but not forwarded.
    fake.requests.clear()
    yt.search("kottu", features=["subtitles", "cc"], enrich=False)
    params = dict(gets_to(fake, "www.googleapis.com")[-1].url.params)
    assert "videoDefinition" not in params

    # Shorts and movies map to video searches.
    fake.requests.clear()
    yt.search("kottu", type="shorts", enrich=False)
    assert dict(gets_to(fake, "www.googleapis.com")[-1].url.params)["videoDuration"] == "short"
    yt.search("kottu", type="movie", date="today", enrich=False)
    params = dict(gets_to(fake, "www.googleapis.com")[-1].url.params)
    assert params["type"] == "video"
    assert "videoDuration" not in params
    assert "publishedAfter" in params


def test_dataapi_search_invalid_filters_raise_before_request(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    with pytest.raises(InvalidInputError):
        yt.search("x", sort="upload_date")
    with pytest.raises(InvalidInputError):
        yt.search("x", features=["8k"])
    assert fake.requests == []


def test_dataapi_search_limit(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    results = yt.search("x", limit=4)
    assert len(results) == 4
    assert [type(item).__name__ for item in results.items] == [
        "Video",
        "Channel",
        "Playlist",
        "Video",
    ]
    assert results.has_more is False
    search_calls = [r for r in gets_to(fake, "www.googleapis.com") if r.url.path.endswith("/search")]
    assert len(search_calls) == 2

    fake.requests.clear()
    results = yt.search("x", limit=2)
    assert len(results) == 2
    assert results.has_more is True
    assert results.continuation == "DATA_PAGE_2"
    search_calls = [r for r in gets_to(fake, "www.googleapis.com") if r.url.path.endswith("/search")]
    assert len(search_calls) == 1


def test_dataapi_video(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    video = yt.video("dapivid0001")
    assert video.id == "dapivid0001"
    assert video.title == "Data Video One"
    assert video.duration == 3723
    assert video.views == 12345
    assert video.like_count == 678
    assert video.keywords == ["alpha", "beta"]
    assert video.channel == Channel(id=CHANNEL_A, title="Channel A")

    params = dict(gets_to(fake, "www.googleapis.com")[-1].url.params)
    assert params["id"] == "dapivid0001"
    assert params["part"] == "snippet,contentDetails,statistics"

    with pytest.raises(NotFoundError):
        yt.video("missingvid1")
    with pytest.raises(InvalidInputError):
        yt.video("bad id")


def test_dataapi_channel_lookups(fake, make_client):
    yt = make_client(api_key="GOODKEY")

    by_handle = yt.channel("@LofiGirl")
    assert by_handle.id == CHANNEL_D
    assert by_handle.title == "Lofi Girl"
    assert by_handle.handle == "@LofiGirl"
    assert by_handle.subscribers == 15_800_000
    assert by_handle.subscribers_text == "15,800,000 subscribers"
    assert by_handle.video_count == 1234
    assert by_handle.video_count_text == "1,234 videos"
    assert by_handle.verified is False
    assert by_handle.thumbnail_url == "https://yt3.ggpht.com/d=s800"
    assert by_handle.description == "Calming beats"
    params = dict(gets_to(fake, "www.googleapis.com")[-1].url.params)
    assert params["forHandle"] == "LofiGirl"
    assert params["part"] == "snippet,statistics,contentDetails,brandingSettings"

    fake.requests.clear()
    by_id = yt.channel(CHANNEL_D)
    assert by_id.id == CHANNEL_D
    assert dict(gets_to(fake, "www.googleapis.com")[-1].url.params)["id"] == CHANNEL_D

    # Plain name -> search(type=channel) -> fetch that channel id.
    fake.requests.clear()
    by_name = yt.channel("Lofi Girl")
    assert by_name.id == CHANNEL_K
    assert by_name.title == "Custom Channel"
    paths = [r.url.path.rsplit("/", 1)[-1] for r in gets_to(fake, "www.googleapis.com")]
    assert paths == ["search", "channels"]

    # /c/names are tried as handles first, then resolved via channel search.
    fake.requests.clear()
    by_custom = yt.channel("/c/customname")
    assert by_custom.id == CHANNEL_K
    paths = [r.url.path.rsplit("/", 1)[-1] for r in gets_to(fake, "www.googleapis.com")]
    assert paths == ["channels", "search", "channels"]

    # /user/names are looked up with forUsername.
    fake.requests.clear()
    by_user = yt.channel("/user/OldUser")
    assert by_user.id == CHANNEL_K
    first = gets_to(fake, "www.googleapis.com")[0]
    assert first.url.params["forUsername"] == "OldUser"

    with pytest.raises(NotFoundError):
        yt.channel("@UnknownHandle")


def test_dataapi_playlist(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    playlist = yt.playlist("PLdataplaylist01")

    assert playlist.id == "PLdataplaylist01"
    assert playlist.title == "Data Playlist"
    assert playlist.channel == Channel(id=CHANNEL_A, title="Channel A")
    assert playlist.video_count == 3
    assert playlist.video_count_text == "3 videos"
    assert playlist.description == "pl desc"
    assert playlist.updated_text is not None and playlist.updated_text.endswith("ago")
    assert [v.id for v in playlist.videos] == ["dapivid0001", "dapivid0002"]
    assert [v.index for v in playlist.videos] == [0, 1]
    assert all(v.playlist_id == "PLdataplaylist01" for v in playlist.videos)
    assert playlist.videos[0].duration == 3723
    assert playlist.videos[0].views == 12345
    assert playlist.videos[0].channel == Channel(id=CHANNEL_A, title="Channel A")
    assert playlist.videos[1].duration == 240
    assert playlist.videos[1].views == 999
    assert playlist.has_more is True
    assert playlist.continuation == "DATA_PL_PAGE_2"

    paths = [r.url.path.rsplit("/", 1)[-1] for r in gets_to(fake, "www.googleapis.com")]
    assert paths == ["playlists", "playlistItems", "videos"]
    items_params = dict(gets_to(fake, "www.googleapis.com")[1].url.params)
    assert items_params["playlistId"] == "PLdataplaylist01"
    assert items_params["part"] == "snippet,contentDetails"
    assert items_params["maxResults"] == "50"

    page2 = playlist.next_page()
    assert [v.id for v in page2.videos] == ["dapivid0003"]
    assert [v.index for v in page2.videos] == [2]
    assert page2.videos[0].duration == 60
    assert page2.videos[0].views == 1
    assert page2.title == "Data Playlist"
    assert page2.channel == playlist.channel
    assert page2.has_more is False
    assert page2.next_page() is None

    fake.requests.clear()
    limited = yt.playlist("PLdataplaylist01", limit=3)
    assert [v.id for v in limited.videos] == ["dapivid0001", "dapivid0002", "dapivid0003"]
    assert [v.index for v in limited.videos] == [0, 1, 2]
    assert limited.has_more is False

    fake.requests.clear()
    limited = yt.playlist("PLdataplaylist01", limit=1)
    assert [v.id for v in limited.videos] == ["dapivid0001"]
    assert limited.has_more is True
    following = limited.next_page()
    assert [v.id for v in following.videos] == ["dapivid0003"]
    assert [v.index for v in following.videos] == [2]


def test_dataapi_playlist_without_enrichment(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    playlist = yt.playlist("PLdataplaylist01", enrich=False)
    assert playlist.videos[0].duration is None
    assert playlist.videos[0].views is None
    paths = [r.url.path.rsplit("/", 1)[-1] for r in gets_to(fake, "www.googleapis.com")]
    assert paths == ["playlists", "playlistItems"]
    assert yt.playlist("PLdataplaylist01", enrich=False).next_page() is not None


def test_dataapi_playlist_not_found(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    with pytest.raises(NotFoundError):
        yt.playlist("PLmissing000000001")


def test_dataapi_trending(fake, make_client):
    yt = make_client(api_key="GOODKEY")
    page = yt.trending()
    assert [v.id for v in page] == ["trendvid001", "trendvid002"]
    assert page[0].duration == 180
    assert page[0].views == 1000
    assert page.has_more is True

    params = dict(gets_to(fake, "www.googleapis.com")[0].url.params)
    assert params["chart"] == "mostPopular"
    assert params["regionCode"] == "US"
    assert params["part"] == "snippet,contentDetails,statistics"
    assert params["maxResults"] == "50"

    page2 = page.next_page()
    assert [v.id for v in page2] == ["trendvid003"]
    assert page2.has_more is False
    assert dict(gets_to(fake, "www.googleapis.com")[1].url.params)["pageToken"] == "TREND_PAGE_2"

    fake.requests.clear()
    limited = yt.trending(region="LK", limit=3)
    assert [v.id for v in limited] == ["trendvid001", "trendvid002", "trendvid003"]
    assert limited.has_more is False
    assert dict(gets_to(fake, "www.googleapis.com")[0].url.params)["regionCode"] == "LK"


def test_api_key_is_ignored_when_innertube_backend_is_forced(fake, make_client):
    yt = make_client(api_key="BADKEY", backend="innertube")
    yt.search("x")
    assert gets_to(fake, "www.googleapis.com") == []
    assert posts_to(fake, "search")


def test_dataapi_error_mapping(fake, make_client):
    yt = make_client(api_key="BADKEY")
    with pytest.raises(InvalidAPIKeyError) as excinfo:
        yt.search("x")
    err = excinfo.value
    assert isinstance(err, APIError)
    assert err.reason == "API_KEY_INVALID"
    assert err.status_code == 400
    assert "API key not valid" in str(err)

    yt = make_client(api_key="QUOTAKEY")
    with pytest.raises(QuotaExceededError) as excinfo:
        yt.video("dapivid0001")
    assert excinfo.value.reason == "quotaExceeded"
    assert excinfo.value.status_code == 403

    yt = make_client(api_key="RATEKEY")
    with pytest.raises(RateLimitError) as excinfo:
        yt.video("dapivid0001")
    assert excinfo.value.status_code == 403
    assert "googleapis.com" in excinfo.value.url

    yt = make_client(api_key="SERVERKEY", max_retries=0)
    with pytest.raises(APIError) as excinfo:
        yt.video("dapivid0001")
    assert type(excinfo.value) is APIError
    assert excinfo.value.status_code == 500
    assert excinfo.value.reason is None

    yt = make_client(api_key="SERVERKEY", max_retries=2)
    with pytest.raises(APIError):
        yt.video("dapivid0001")
    server_calls = [r for r in gets_to(fake, "www.googleapis.com") if r.url.params.get("key") == "SERVERKEY"]
    assert len(server_calls) == 4  # 1 attempt (max_retries=0) + 3 attempts (max_retries=2)


def test_dataapi_network_error(fake, make_client):
    yt = make_client(api_key="GOODKEY", max_retries=1)
    fake.fail_next_with.extend([httpx.ConnectError("down"), httpx.ConnectError("down")])
    with pytest.raises(APIError) as excinfo:
        yt.video("dapivid0001")
    assert "Could not reach the YouTube Data API" in str(excinfo.value)
    assert len(fake.requests) == 2
