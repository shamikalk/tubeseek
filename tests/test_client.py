#This file generate  by AI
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
    WATCH_INITIAL_DATA_ONLY_HTML,
    WATCH_PAGE_HTML,
)

from tubeseek import (
    Channel,
    HTTPError,
    InvalidInputError,
    NetworkError,
    NotFoundError,
    Page,
    Playlist,
    RateLimitError,
    SearchResults,
    TubeSeek,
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


@pytest.fixture
def make_client(fake, make_sync_client):
    def factory(*, http_client=None, **kwargs):
        kwargs.setdefault("retry_backoff", 0)
        # Keep legacy request-count tests focused on their own calls; comment-count tests opt in.
        kwargs.setdefault("comment_counts", False)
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


def test_configuration_and_lifecycle(fake, make_client):
    with make_client() as yt:
        assert yt.language == "en"
        assert yt.region == "US"
        assert yt.timeout == 10.0
        assert yt.max_retries == 3
        assert not hasattr(yt, "api_key")
        assert not hasattr(yt, "backend")

    yt = make_client(language="si", region="LK")
    assert yt.language == "si"
    assert yt.region == "LK"
    yt.close()
    yt.close()  # idempotent


def test_invalid_configuration():
    with pytest.raises(InvalidInputError):
        TubeSeek(max_retries=-1)
    # The Data API key/backend options are intentionally gone: everything is keyless.
    with pytest.raises(TypeError):
        TubeSeek(api_key="KEY")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        TubeSeek(backend="dataapi")  # type: ignore[call-arg]
    with pytest.raises(AttributeError):
        TubeSeek().trending  # type: ignore[attr-defined]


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
    oembed = [r for r in gets_to(fake, "www.youtube.com") if r.url.path == "/oembed"]
    assert len(oembed) == 1
    assert oembed[0].url.path == "/oembed"


def test_video_falls_back_to_oembed(fake, make_client):
    yt = make_client()
    video = yt.video("oembed00001")
    assert video.id == "oembed00001"
    assert video.title == "oEmbed Title"
    assert video.channel == Channel(title="oEmbed Author")
    assert video.thumbnail_url == "https://i.ytimg.com/vi/oembed00001/hqdefault.jpg"

    [oembed] = [r for r in gets_to(fake, "www.youtube.com") if r.url.path == "/oembed"]
    assert oembed.url.params["format"] == "json"
    assert oembed.url.params["url"] == "https://www.youtube.com/watch?v=oembed00001"


def test_video_falls_back_to_watch_page(fake, make_client):
    fake.watch_pages["oembed00001"] = WATCH_PAGE_HTML
    yt = make_client()
    video = yt.video("oembed00001")

    assert video.id == "watch000001"
    assert video.title == "Watch Video"
    assert video.seconds == 872
    assert video.timestamp == "14:32"
    assert video.views == 85405
    assert video.likes == 1496
    assert video.genre == "music"
    assert video.channel == Channel(id=CHANNEL_E, title="Watch Channel", handle="@watchhandle")
    assert video.channel_id == CHANNEL_E
    assert video.image == "https://i.ytimg.com/vi/watch000001/maxresdefault.jpg"
    assert video.ago is not None and video.ago.endswith("ago")
    assert video.published_at == datetime(2024, 1, 15, tzinfo=timezone.utc)
    assert video.description == "Watch description"
    assert video.keywords == ["lofi", "beats"]
    assert video.category == "Music"
    assert video.is_family_safe is True
    assert video.is_unlisted is False
    assert video.is_embeddable is True
    assert video.available_countries == ["US", "LK"]
    assert [c.language_code for c in video.captions] == ["en", "si"]
    assert video.captions[0].name == "English"
    assert video.captions[0].is_auto_generated is False
    assert video.captions[1].is_auto_generated is True

    watch = [r for r in gets_to(fake, "www.youtube.com") if r.url.path == "/watch"]
    assert len(watch) == 1
    assert watch[0].headers["user-agent"] == WATCH_PAGE_USER_AGENT
    assert watch[0].url.params["v"] == "oembed00001"
    assert watch[0].url.params["hl"] == "en"
    assert watch[0].url.params["gl"] == "US"
    assert [r for r in gets_to(fake, "www.youtube.com") if r.url.path == "/oembed"] == []


def test_video_watch_page_merges_initial_data_without_player_blob(fake, make_client):
    fake.watch_pages["oembed00001"] = WATCH_INITIAL_DATA_ONLY_HTML
    yt = make_client()
    video = yt.video("oembed00001")

    assert video.id == "oembed00001"
    assert video.title == "Initial Data Video"
    assert video.views == 3200
    assert video.views_text == "3.2K views"
    assert video.channel == Channel(id=CHANNEL_D, title="Data Owner", handle="@dataowner")
    assert video.description == "Description from initial data only"
    assert video.published_at == datetime(2023, 3, 3, tzinfo=timezone.utc)
    assert video.published_text == "3 years ago"
    assert video.duration is None
    assert video.thumbnails == []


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
    browses = posts_to(fake, "browse")
    assert len(browses) == 2  # home page + About/Info panel (links)
    assert body_of(browses[0])["browseId"] == CHANNEL_D
    assert "params" not in body_of(browses[0])
    assert body_of(browses[1])["continuation"] == "CHANNEL_ABOUT_D"

    assert [link.title for link in channel.links] == ["Facebook", "Instagram", "TikTok"]
    assert [link.url for link in channel.links] == [
        "https://www.facebook.com/LofiGirl",
        "https://www.instagram.com/lofigirl/",
        "https://www.tiktok.com/@lofigirl",
    ]
    assert [link.display_url for link in channel.links] == [
        "facebook.com/LofiGirl",
        "instagram.com/lofigirl",
        "tiktok.com/@lofigirl",
    ]
    assert channel.links[0].favicon_url == "https://encrypted-tbn0.gstatic.com/favicon?size=64"
    assert channel.to_dict()["links"][0] == {
        "title": "Facebook",
        "url": "https://www.facebook.com/LofiGirl",
        "display_url": "facebook.com/LofiGirl",
        "favicon_url": "https://encrypted-tbn0.gstatic.com/favicon?size=64",
    }


def test_channel_by_handle_uses_canonical_page_and_caches(fake, make_client):
    yt = make_client()
    channel = yt.channel("@LofiGirl")
    assert channel.id == CHANNEL_D
    assert channel.title == "Lofi Girl"

    page_requests = [r for r in fake.requests if r.method == "GET"]
    assert len(page_requests) == 1
    assert str(page_requests[0].url) == "https://www.youtube.com/@LofiGirl"

    # Resolving the same handle again is served from cache (only the channel browses are new).
    fake.requests.clear()
    again = yt.channel("@LofiGirl")
    assert again.id == CHANNEL_D
    assert [endpoint_of(r) for r in fake.requests] == ["browse", "browse"]
    assert body_of(fake.requests[0])["browseId"] == CHANNEL_D
    assert body_of(fake.requests[1])["continuation"] == "CHANNEL_ABOUT_D"
    assert [link.title for link in again.links] == ["Facebook", "Instagram", "TikTok"]


def test_channel_by_url_handle_and_channel_url(fake, make_client):
    yt = make_client()
    assert yt.channel("https://www.youtube.com/@LofiGirl/videos").id == CHANNEL_D
    fake.requests.clear()
    assert yt.channel(f"https://www.youtube.com/channel/{CHANNEL_D}").id == CHANNEL_D
    assert gets_to(fake, "www.youtube.com") == []


def test_channel_handle_falls_back_to_channel_search(fake, make_client):
    yt = make_client()
    # Handle page 404 -> search (type=channel) -> browse only when the handle matches.
    channel = yt.channel("@ChannelC")
    assert channel.id == CHANNEL_C
    assert channel.title == "Channel C"
    assert [r.method for r in fake.requests] == ["GET", "POST", "POST"]
    search_post = posts_to(fake, "search")[0]
    payload = body_of(search_post)
    assert payload["query"] == "ChannelC"
    assert payload["params"] == encode_search_params(type="channel")


def test_channel_by_name_and_custom_path(fake, make_client):
    yt = make_client()
    channel = yt.channel("Channel C")
    assert channel.id == CHANNEL_C
    assert gets_to(fake, "www.youtube.com") == []
    assert body_of(posts_to(fake, "search")[0])["query"] == "Channel C"

    fake.requests.clear()
    channel = yt.channel("https://www.youtube.com/c/SomeName")
    assert channel.id == CHANNEL_C
    page_requests = gets_to(fake, "www.youtube.com")
    assert [str(r.url) for r in page_requests] == ["https://www.youtube.com/c/SomeName"]
    # The custom path resolved canonically; no channel search was needed.
    assert posts_to(fake, "search") == []
    assert body_of(posts_to(fake, "browse")[0])["browseId"] == CHANNEL_C


def test_channel_invalid_handles_and_names_raise_not_found(fake, make_client):
    yt = make_client()
    with pytest.raises(NotFoundError):
        yt.channel("@this-handle-does-not-exist-xyz-123")
    # GET handle page -> channel search -> no matching handle -> no browse.
    assert [r.method for r in fake.requests] == ["GET", "POST"]

    fake.requests.clear()
    with pytest.raises(NotFoundError):
        yt.channel("this-channel-should-not-exist-xyz-123")
    assert [r.method for r in fake.requests] == ["POST"]
    assert body_of(fake.requests[0])["params"] == encode_search_params(type="channel")

    # A /c/ path that 404s can still resolve through search if a result matches exactly.
    fake.requests.clear()
    channel = yt.channel("https://www.youtube.com/c/ChannelC")
    assert channel.id == CHANNEL_C
    assert [r.method for r in fake.requests] == ["GET", "POST", "POST"]

    fake.requests.clear()
    with pytest.raises(NotFoundError):
        yt.channel("https://www.youtube.com/c/NoSuchChannelName")
    assert [r.method for r in fake.requests] == ["GET", "POST"]


def test_channel_not_found(fake, make_client):
    yt = make_client()

    fake.channel_search_response = {"contents": {}}
    with pytest.raises(NotFoundError):
        yt.channel("@Nobody")

    fake.requests.clear()
    fake.channel_search_response = SEARCH_CHANNELS
    fake.channel_browses[CHANNEL_C] = {}  # browse response without any channel data
    with pytest.raises(NotFoundError):
        yt.channel("@ChannelC")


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
    # The trimmed fifth video from the second fetched page is kept, not skipped.
    assert playlist.has_more is True
    assert playlist.continuation is None
    assert len(posts_to(fake, "browse")) == 2
    fake.requests.clear()
    leftover = playlist.next_page()
    assert [v.id for v in leftover] == ["plvideo0005"]
    assert [v.index for v in leftover.videos] == [4]
    assert leftover.has_more is False
    assert leftover.next_page() is None
    assert fake.requests == []  # served from the retained trimmed video, no network call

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
    # next_page() first returns the leftover from the already-fetched page (no request) ...
    fake.requests.clear()
    second = playlist.next_page()
    assert [v.id for v in second] == ["plvideo0002"]
    assert [v.index for v in second.videos] == [1]
    assert second.has_more is True
    assert second.continuation == "PLAYLIST_PAGE_2"
    assert fake.requests == []
    # ... then fetches the continuation page.
    third = second.next_page()
    assert [v.id for v in third] == ["plvideo0003", "plvideo0004", "plvideo0005"]
    assert [v.index for v in third.videos] == [2, 3, 4]
    assert third.has_more is False
    assert third.next_page() is None
    [continuation_browse] = posts_to(fake, "browse")
    assert body_of(continuation_browse)["continuation"] == "PLAYLIST_PAGE_2"

    fake.requests.clear()
    playlist = yt.playlist("PLtestplaylist001", limit=2)
    assert len(playlist.videos) == 2
    assert playlist.has_more is True
    assert len(posts_to(fake, "browse")) == 1
    # The whole first page was returned, so the next page is the continuation page.
    following = playlist.next_page()
    assert [v.id for v in following] == ["plvideo0003", "plvideo0004", "plvideo0005"]
    assert [v.index for v in following.videos] == [2, 3, 4]
    assert following.has_more is False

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


@pytest.mark.parametrize("status", [400, 404])
def test_playlist_http_400_or_404_becomes_not_found(fake, make_client, status):
    yt = make_client(max_retries=3)
    fake.fail_next_with.append(httpx.Response(status, text="invalid playlist"))
    with pytest.raises(NotFoundError) as excinfo:
        yt.playlist("PL-tOJVPJtQepKeT9W0fdomqiyqc4NGze")
    message = str(excinfo.value).lower()
    assert "not found" in message
    assert "complete" in message
    assert len(fake.requests) == 1  # 400/404 is not retried


# --------------------------------------------------------------------------- transport / errors


# --------------------------------------------------------------------------- comment counts


def test_comment_counts_enabled_by_default(fake, make_sync_client):
    yt = TubeSeek(http_client=make_sync_client())
    assert yt.comment_counts is True


def test_search_fetches_comment_counts_for_videos(fake, make_client):
    fake.comment_counts = {"vid00000001": "1.2K", "live0000001": "37", "short000001": "5"}
    yt = make_client(comment_counts=True)
    results = yt.search("x")

    assert results.videos[0].comment_count == 1200
    assert results.videos[1].comment_count == 37
    assert results.videos[2].comment_count is None
    assert results.shorts[0].comment_count == 5
    assert results.shorts[1].comment_count is None
    next_posts = posts_to(fake, "next")
    assert {body_of(r)["videoId"] for r in next_posts} == {
        "vid00000001",
        "live0000001",
        "upcom000001",
        "lockvid0001",
        "short000001",
        "reel0000001",
    }
    assert len(next_posts) == 6
    assert results.videos[0].to_dict()["comment_count"] == 1200

    # Disabled -> no extra /next requests at all.
    fake.requests.clear()
    plain = make_client()
    plain_results = plain.search("x")
    assert plain_results.videos[0].comment_count is None
    assert posts_to(fake, "next") == []


def test_search_limit_only_fetches_comment_counts_for_returned_videos(fake, make_client):
    fake.comment_counts = {"vid00000001": "6", "lockvid0001": "3"}
    yt = make_client(comment_counts=True)
    results = yt.search("x", limit=1)

    assert [v.id for v in results.videos] == ["vid00000001"]
    assert results.videos[0].comment_count == 6
    assert [body_of(r)["videoId"] for r in posts_to(fake, "next")] == ["vid00000001"]


def test_channel_videos_and_playlist_comment_counts(fake, make_client):
    fake.comment_counts = {
        "cvid0000001": "6",
        "cvid0000002": "3",
        "plvideo0001": "11",
        "plvideo0002": "22",
    }
    yt = make_client(comment_counts=True)

    page = yt.channel_videos(CHANNEL_D)
    assert [v.comment_count for v in page] == [6, 3]

    fake.requests.clear()
    playlist = yt.playlist("PLtestplaylist001", limit=1)
    assert [v.id for v in playlist.videos] == ["plvideo0001"]
    assert [v.comment_count for v in playlist.videos] == [11]
    # Only the returned video is enriched, even though the playlist page has more videos.
    assert [body_of(r)["videoId"] for r in posts_to(fake, "next")] == ["plvideo0001"]

    fake.requests.clear()
    full = yt.playlist("PLtestplaylist001")
    assert [v.comment_count for v in full.videos] == [11, 22]
    assert {body_of(r)["videoId"] for r in posts_to(fake, "next")} == {
        "plvideo0001",
        "plvideo0002",
    }


def test_video_fetches_comment_count(fake, make_client):
    fake.comment_counts = {"dQw4w9WgXcQ": "2.4M"}
    yt = make_client(comment_counts=True)
    video = yt.video("dQw4w9WgXcQ")
    assert video.comment_count == 2_400_000
    assert video.to_dict()["comment_count"] == 2_400_000
    assert [body_of(r)["videoId"] for r in posts_to(fake, "next")] == ["dQw4w9WgXcQ"]

    fake.requests.clear()
    plain = make_client()
    assert plain.video("dQw4w9WgXcQ").comment_count is None
    assert posts_to(fake, "next") == []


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
