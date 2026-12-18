#This file generate  by AI
import json
from datetime import datetime, timezone

from tubeseek.models import Caption, Channel, ChannelLink, Page, Playlist, SearchResults, Thumbnail, Video, _to_jsonable


def make_video(video_id="vid00000001", **kwargs):
    return Video(id=video_id, title="Video", **kwargs)


# --------------------------------------------------------------------------- Thumbnail / Channel / Video


def test_thumbnail_to_dict():
    thumb = Thumbnail(url="https://example.com/a.jpg", width=320, height=180)
    assert thumb.to_dict() == {"url": "https://example.com/a.jpg", "width": 320, "height": 180}
    # None fields are retained by default so exported schemas stay stable.
    assert Thumbnail(url="x").to_dict() == {"url": "x", "width": None, "height": None}
    assert Thumbnail(url="x").to_dict(exclude_none=True) == {"url": "x"}


def test_channel_urls_and_thumbnail():
    channel = Channel(
        id="UC" + "a" * 22,
        title="Channel",
        handle="@Channel",
        thumbnails=[
            Thumbnail(url="small", width=88, height=88),
            Thumbnail(url="large", width=800, height=800),
        ],
    )
    base = "UC" + "a" * 22
    assert channel.url == f"https://www.youtube.com/channel/{base}"
    assert channel.handle_url == "https://www.youtube.com/@Channel"
    assert channel.thumbnail.url == "large"
    assert channel.thumbnail_url == "large"

    assert Channel(handle="@OnlyHandle", title="x").url == "https://www.youtube.com/@OnlyHandle"
    assert Channel(title="x").url is None
    assert Channel(title="x").thumbnail is None
    assert Channel(title="x").thumbnail_url is None
    assert Channel(handle="@OnlyHandle", title="x").thumbnail_url is None


def test_video_urls_and_properties():
    channel = Channel(id="UC1", title="My Channel")
    video = make_video(
        "dQw4w9WgXcQ",
        channel=channel,
        duration=754,
        views=1234,
        published_text="2 days ago",
        published_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        raw={"unused": True},
    )
    assert video.url == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert video.short_url == "https://youtu.be/dQw4w9WgXcQ"
    assert video.embed_url == "https://www.youtube.com/embed/dQw4w9WgXcQ"
    assert video.shorts_url == "https://www.youtube.com/shorts/dQw4w9WgXcQ"
    assert video.channel_id == "UC1"
    assert video.channel_title == "My Channel"
    assert video.duration_text == "12:34"
    assert video.thumbnail_url == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"

    assert make_video().channel_id is None
    assert make_video().channel_title is None
    assert make_video().duration_text is None


def test_video_thumbnail_prefers_largest_named_thumbnail():
    video = make_video(
        thumbnails=[
            Thumbnail(url="small", width=120, height=90),
            Thumbnail(url="big", width=1280, height=720),
            Thumbnail(url="no-dims"),
        ]
    )
    assert video.thumbnail_url == "big"


def test_playlist_urls_and_thumbnail():
    playlist = Playlist(
        id="PLabcdefghijklmnop",
        title="Playlist",
        channel=Channel(id="UC1", title="Owner"),
        thumbnails=[Thumbnail(url="t", width=480, height=360)],
    )
    assert playlist.url == "https://www.youtube.com/playlist?list=PLabcdefghijklmnop"
    assert playlist.channel_id == "UC1"
    assert playlist.channel_title == "Owner"
    assert playlist.thumbnail_url == "t"
    assert Playlist(id="x").thumbnail_url is None
    assert Playlist(id="x").channel_id is None
    assert Playlist(id="x").channel_title is None


# --------------------------------------------------------------------------- to_dict


def test_to_dict_excludes_raw_private_and_callable_fields():
    channel = Channel(
        id="UC1",
        title="Channel",
        handle="@Channel",
        subscribers=100,
        subscribers_text=None,  # None values are omitted
        raw={"secret": "raw payload"},
    )
    video = make_video(
        "vid00000001",
        channel=channel,
        published_at=datetime(2024, 1, 15, 12, 30, tzinfo=timezone.utc),
        raw={"secret": "raw payload"},
    )

    data = video.to_dict()
    assert "raw" not in data
    assert data["id"] == "vid00000001"
    assert data["published_at"] == "2024-01-15T12:30:00+00:00"
    # Computed convenience properties and None fields are part of the exported schema.
    assert data["like_count"] is None
    assert data["comment_count"] is None
    assert data["description"] is None
    assert data["url"] == "https://www.youtube.com/watch?v=vid00000001"
    assert data["video_id"] == "vid00000001"
    assert data["channel_id"] == "UC1"
    assert data["channel_title"] == "Channel"
    assert data["channel_url"] == "https://www.youtube.com/channel/UC1"
    assert data["thumbnail_url"] == "https://i.ytimg.com/vi/vid00000001/hqdefault.jpg"
    assert data["duration_text"] is None
    channel_payload = data["channel"]
    assert channel_payload["id"] == "UC1"
    assert channel_payload["title"] == "Channel"
    assert channel_payload["handle"] == "@Channel"
    assert channel_payload["thumbnails"] == []
    assert channel_payload["subscribers"] == 100
    assert channel_payload["subscribers_text"] is None
    assert channel_payload["description"] is None
    assert channel_payload["verified"] is False
    assert channel_payload["links"] == []
    assert channel_payload["name"] == "Channel"
    assert channel_payload["url"] == "https://www.youtube.com/channel/UC1"
    assert channel_payload["handle_url"] == "https://www.youtube.com/@Channel"
    assert channel_payload["thumbnail"] is None
    assert channel_payload["thumbnail_url"] is None

    # Fully JSON serialisable.
    json.dumps(data)

    # exclude_none=True restores the old compact output (computed None fields too).
    compact = video.to_dict(exclude_none=True)
    assert "comment_count" not in compact
    assert "like_count" not in compact
    assert "duration_text" not in compact
    assert "url" in compact
    assert "subscribers_text" not in compact["channel"]
    assert "description" not in compact["channel"]
    assert "thumbnail" not in compact["channel"]

    channel_data = channel.to_dict()
    assert "raw" not in channel_data
    assert channel_data["subscribers_text"] is None
    assert channel_data["links"] == []
    assert channel_data["name"] == "Channel"


def test_channel_links_to_dict():
    channel = Channel(
        id="UC1",
        title="SGM Tunes",
        handle="@SGMTunes",
        links=[
            ChannelLink(
                title="Facebook",
                url="https://www.facebook.com/SGMTunesFB",
                display_url="facebook.com/SGMTunesFB",
                favicon_url="https://encrypted-tbn0.gstatic.com/favicon?size=64",
            ),
            ChannelLink(title="TikTok", url="https://www.tiktok.com/@sgmtunes"),
        ],
    )
    data = channel.to_dict()
    assert data["links"] == [
        {
            "title": "Facebook",
            "url": "https://www.facebook.com/SGMTunesFB",
            "display_url": "facebook.com/SGMTunesFB",
            "favicon_url": "https://encrypted-tbn0.gstatic.com/favicon?size=64",
        },
        {
            "title": "TikTok",
            "url": "https://www.tiktok.com/@sgmtunes",
            "display_url": None,
            "favicon_url": None,
        },
    ]
    json.dumps(data)
    assert channel.links[0].to_dict()["title"] == "Facebook"
    assert channel.links[0].display_url == "facebook.com/SGMTunesFB"
    assert channel.links[1].to_dict(exclude_none=True) == {
        "title": "TikTok",
        "url": "https://www.tiktok.com/@sgmtunes",
    }


def test_to_dict_omits_playlist_callables_and_internal_fields():
    def fetch(token, start, template):
        raise AssertionError("must not be called")

    playlist = Playlist(
        id="PLabcdefghijklmnop",
        title="Playlist",
        videos=[make_video(raw={"x": 1})],
        continuation="TOKEN",
        _fetch_next=fetch,
        _next_index=5,
        raw={"secret": 1},
    )
    data = playlist.to_dict()
    assert "raw" not in data
    assert "_fetch_next" not in data
    assert "_next_index" not in data
    # Pagination state is never leaked into exports.
    assert "continuation" not in data
    assert data["videos"][0]["title"] == "Video"
    assert "raw" not in data["videos"][0]
    assert data["description"] is None
    assert data["channel"] is None
    assert data["url"] == "https://www.youtube.com/playlist?list=PLabcdefghijklmnop"
    assert data["list_id"] == "PLabcdefghijklmnop"
    assert data["size"] == 1
    assert data["has_more"] is True
    assert data["author"] is None
    assert data["image"] is None
    assert data["thumbnail"] is None
    assert data["thumbnail_url"] is None
    compact = playlist.to_dict(exclude_none=True)
    assert "continuation" not in compact
    assert "description" not in compact
    assert "thumbnail" not in compact
    json.dumps(data)


def test_to_jsonable_handles_dicts_lists_tuples_and_skips_private_keys():
    result = _to_jsonable(
        {
            "a": 1,
            "_hidden": 2,
            "fn": lambda: None,
            "nested": {"b": [Thumbnail(url="u"), (1, 2)]},
        }
    )
    assert result == {
        "a": 1,
        "nested": {"b": [{"url": "u", "width": None, "height": None}, [1, 2]]},
    }
    assert _to_jsonable(
        {"nested": {"b": [Thumbnail(url="u"), (1, 2)]}, "none": None},
        exclude_none=True,
    ) == {"nested": {"b": [{"url": "u"}, [1, 2]]}}
    assert _to_jsonable("plain") == "plain"
    assert _to_jsonable(None) is None


def test_video_to_dict_includes_all_documented_computed_fields():
    channel = Channel(id="UC1", title="Channel", handle="@Channel")
    video = make_video(
        "dQw4w9WgXcQ",
        channel=channel,
        duration=125,
        views=1000,
        published_text="2 days ago",
        published_at=datetime(2024, 1, 15, 12, 30, tzinfo=timezone.utc),
        category="Music",
        like_count=42,
        comment_count=7,
    )
    data = video.to_dict()
    assert data["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert data["short_url"] == "https://youtu.be/dQw4w9WgXcQ"
    assert data["embed_url"] == "https://www.youtube.com/embed/dQw4w9WgXcQ"
    assert data["shorts_url"] == "https://www.youtube.com/shorts/dQw4w9WgXcQ"
    assert data["video_id"] == "dQw4w9WgXcQ"
    assert data["seconds"] == 125
    assert data["timestamp"] == "2:05"
    assert data["duration_text"] == "2:05"
    assert data["ago"] == "2 days ago"
    assert data["upload_date"] == "2024-01-15T12:30:00+00:00"
    assert data["image"] == data["thumbnail_url"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    assert data["thumbnail"]["url"] == data["thumbnail_url"]
    assert data["author"] == data["channel"]
    assert data["likes"] == data["like_count"] == 42
    assert data["genre"] == "music"
    assert data["channel_id"] == "UC1"
    assert data["channel_title"] == "Channel"
    assert data["channel_url"] == "https://www.youtube.com/channel/UC1"
    assert data["comment_count"] == 7
    json.dumps(data)

    full_channel = Channel(id="UC1", title="Channel", handle="@Channel", subscribers=10)
    channel_data = full_channel.to_dict()
    assert channel_data["name"] == "Channel"
    assert channel_data["url"] == "https://www.youtube.com/channel/UC1"
    assert channel_data["handle_url"] == "https://www.youtube.com/@Channel"
    assert channel_data["thumbnail"] is None
    assert channel_data["thumbnail_url"] is None
    assert channel_data["description"] is None
    assert "description" not in full_channel.to_dict(exclude_none=True)


def test_playlist_pending_videos_are_returned_by_next_page():
    calls = []

    def fetch(token, start_index):
        calls.append((token, start_index))
        return Playlist(id="PL1", title="P", videos=[make_video("v4")])

    pending = [make_video("v3")]
    playlist = Playlist(
        id="PL1",
        title="P",
        videos=[make_video("v1"), make_video("v2")],
        continuation="NEXT",
        _fetch_next=fetch,
        _next_index=3,
        _pending=pending,
    )
    assert playlist.has_more is True
    following = playlist.next_page()
    assert [v.id for v in following] == ["v3"]
    assert calls == []
    assert following.has_more is True
    assert following.continuation == "NEXT"
    assert following._pending == []
    # After the leftover is handed out, the continuation fetch resumes at the right index.
    last = following.next_page()
    assert [v.id for v in last] == ["v4"]
    assert calls == [("NEXT", 3)]


def test_video_duration_text_for_live_streams():
    assert make_video("live", is_live=True, duration=0).duration_text is None
    assert make_video("live", is_live=True, duration=None).duration_text is None
    assert make_video("live", is_live=True, duration=3661).duration_text == "1:01:01"
    assert make_video("vod", duration=0).duration_text == "0:00"
    data = make_video("live", is_live=True, duration=0).to_dict()
    assert data["duration"] == 0
    assert data["duration_text"] is None


def test_page_and_search_results_to_dict():
    first = make_video("v1")
    channel = Channel(id="UC1", title="Channel")
    results = SearchResults(
        [first, channel],
        continuation="NEXT",
        estimated=42,
        fetch_next=lambda token: None,
    )
    data = results.to_dict()
    assert set(data) == {"items", "estimated", "has_more"}
    assert data["items"][0]["id"] == "v1"
    assert data["items"][0]["url"] == "https://www.youtube.com/watch?v=v1"
    assert data["items"][1]["title"] == "Channel"
    assert data["estimated"] == 42
    assert data["has_more"] is True
    json.dumps(data)

    empty = Page([]).to_dict()
    assert empty == {"items": [], "estimated": None, "has_more": False}
    compact = Page([]).to_dict(exclude_none=True)
    assert compact == {"items": [], "has_more": False}
    assert "continuation" not in data


# --------------------------------------------------------------------------- Page / SearchResults


def test_page_behaves_like_a_list():
    items = [make_video("a"), make_video("b"), make_video("c")]
    page = Page(items)
    assert len(page) == 3
    assert page[0].id == "a"
    assert page[-1].id == "c"
    assert list(page) == items
    assert bool(page) is True
    assert bool(Page([])) is False
    assert repr(page) == "Page(items=3, has_more=False)"
    assert page.has_more is False
    assert page.next_page() is None
    assert page.collect() == items


def test_page_pagination_and_collect():
    calls = []

    def fetch(token):
        calls.append(token)
        return pages[token]

    pages = {
        "TOKEN_1": Page([make_video("c"), make_video("d")], continuation="TOKEN_2", fetch_next=fetch),
        "TOKEN_2": Page([make_video("e"), make_video("f")], fetch_next=fetch),
    }
    first = Page([make_video("a"), make_video("b")], continuation="TOKEN_1", estimated=10, fetch_next=fetch)

    assert first.has_more is True
    assert first.estimated == 10
    second = first.next_page()
    assert [v.id for v in second] == ["c", "d"]
    assert second.has_more is True
    third = second.next_page()
    assert [v.id for v in third] == ["e", "f"]
    assert third.has_more is False
    assert third.next_page() is None

    # collect() starts from the first page again.
    assert [v.id for v in first.collect()] == ["a", "b", "c", "d", "e", "f"]
    assert [v.id for v in first.collect(limit=3)] == ["a", "b", "c"]
    assert [v.id for v in first.collect(limit=0)] == []
    assert calls == ["TOKEN_1", "TOKEN_2", "TOKEN_1", "TOKEN_2", "TOKEN_1"]


def test_page_expand_mutates_page_and_stops_when_exhausted():
    page2 = Page([make_video("c")], fetch_next=None)
    page2._fetch_next = lambda token: Page([], fetch_next=None)

    def fetch(token):
        return page2

    page = Page([make_video("a"), make_video("b")], continuation="T1", fetch_next=fetch)
    page._expand(limit=2)
    assert [v.id for v in page] == ["a", "b"]
    assert page.has_more is True

    page._expand(limit=3)
    assert [v.id for v in page] == ["a", "b", "c"]
    assert page.has_more is False

    page._expand(limit=None)  # collect everything that is still reachable
    assert [v.id for v in page] == ["a", "b", "c"]


def test_page_without_fetch_function_never_has_more():
    page = Page([make_video()], continuation="TOKEN")
    assert page.has_more is False
    assert page.next_page() is None


def test_search_results_groups_items_by_type():
    regular = make_video("regular")
    short = make_video("short", is_short=True)
    channel = Channel(id="UC1", title="Channel")
    playlist = Playlist(id="PL1", title="Playlist")
    results = SearchResults([regular, channel, short, playlist], continuation="TOKEN", fetch_next=None)

    assert results.videos == [regular]
    assert results.shorts == [short]
    assert results.channels == [channel]
    assert results.playlists == [playlist]
    assert list(results) == [regular, channel, short, playlist]
    assert results.has_more is False


def test_search_results_next_page_uses_fetch_next():
    second = SearchResults([make_video("second")], fetch_next=None)
    results = SearchResults(
        [make_video("first")],
        continuation="TOKEN",
        estimated=42,
        fetch_next=lambda token: second if token == "TOKEN" else None,
    )
    assert isinstance(results, Page)
    assert results.estimated == 42
    assert results.has_more is True
    assert results.next_page() is second
    assert second.next_page() is None


# --------------------------------------------------------------------------- Playlist pagination


def test_playlist_navigation_and_bool():
    v1, v2 = make_video("v1"), make_video("v2")
    playlist = Playlist(id="PL1", title="P", videos=[v1, v2])
    assert len(playlist) == 2
    assert playlist[0] == v1
    assert list(playlist) == [v1, v2]
    assert playlist.has_more is False
    assert playlist.next_page() is None
    # An empty playlist object is still truthy (it represents a real playlist).
    assert bool(Playlist(id="PL1")) is True


def test_playlist_next_page_calls_fetcher_with_continuation_and_index():
    calls = []

    def fetch(token, start_index):
        calls.append((token, start_index))
        return Playlist(id="PL1", title="P", videos=[make_video("v3")], _next_index=start_index + 1)

    playlist = Playlist(
        id="PL1",
        title="P",
        videos=[make_video("v1"), make_video("v2")],
        continuation="NEXT",
        _fetch_next=fetch,
        _next_index=2,
    )
    assert playlist.has_more is True
    following = playlist.next_page()
    assert calls == [("NEXT", 2)]
    assert isinstance(following, Playlist)
    assert [v.id for v in following] == ["v3"]
    assert following._next_index == 3


# --------------------------------------------------------------------------- convenience aliases


def test_video_style_aliases_and_urls():
    channel = Channel(id="UC1234567890123456789012", title="Channel", handle="@Channel")
    video = Video(
        id="abc12345678",
        title="V",
        channel=channel,
        thumbnails=[
            Thumbnail(url="small", width=120, height=90),
            Thumbnail(url="large", width=1280, height=720),
        ],
        duration=3725,
        views=1000,
        published_text="3 years ago",
        published_at=datetime(2023, 1, 1, tzinfo=timezone.utc),
        category="Music",
        like_count=42,
        comment_count=7,
    )
    assert video.video_id == "abc12345678"
    assert video.comment_count == 7
    assert video.to_dict()["comment_count"] == 7
    assert video.seconds == 3725
    assert video.timestamp == "1:02:05"
    assert video.ago == "3 years ago"
    assert video.upload_date == video.published_at
    assert video.image == "large"
    assert video.author is channel
    assert video.likes == 42
    assert video.genre == "music"
    assert video.channel_id == channel.id
    assert video.channel_title == "Channel"
    assert video.channel_url == f"https://www.youtube.com/channel/{channel.id}"
    assert video.short_url == "https://youtu.be/abc12345678"
    assert video.embed_url == "https://www.youtube.com/embed/abc12345678"
    assert video.shorts_url == "https://www.youtube.com/shorts/abc12345678"
    assert video.thumbnail.url == "large"
    assert video.thumbnail_url == "large"


def test_video_aliases_with_missing_fields():
    video = make_video()
    assert video.seconds is None
    assert video.timestamp is None
    assert video.ago is None
    assert video.upload_date is None
    assert video.author is None
    assert video.likes is None
    assert video.genre is None
    assert video.channel_id is None
    assert video.channel_url is None
    # Thumbnail URL falls back to YouTube's default hqdefault.jpg
    assert video.image == "https://i.ytimg.com/vi/vid00000001/hqdefault.jpg"


def test_caption_and_extended_video_fields_to_dict():
    caption = Caption(
        language_code="en",
        name="English",
        kind="asr",
        is_auto_generated=True,
        url="https://www.youtube.com/api/timedtext?v=v&lang=en",
    )
    assert caption.to_dict() == {
        "language_code": "en",
        "name": "English",
        "kind": "asr",
        "is_auto_generated": True,
        "url": "https://www.youtube.com/api/timedtext?v=v&lang=en",
    }
    video = Video(
        id="v",
        title="T",
        captions=[caption],
        is_family_safe=True,
        is_unlisted=False,
        is_embeddable=True,
        available_countries=["US", "LK"],
    )
    data = video.to_dict()
    assert data["captions"] == [caption.to_dict()]
    assert data["is_family_safe"] is True
    assert data["is_unlisted"] is False
    assert data["is_embeddable"] is True
    assert data["available_countries"] == ["US", "LK"]
    json.dumps(data)  # must be JSON serializable


def test_channel_name_and_playlist_aliases():
    channel = Channel(id="UC1", title="My Channel")
    assert channel.name == "My Channel"
    assert channel.thumbnail is None

    playlist = Playlist(
        id="PL1",
        title="P",
        channel=channel,
        video_count=25,
        videos=[make_video("v1"), make_video("v2")],
    )
    assert playlist.list_id == "PL1"
    assert playlist.author is channel
    assert playlist.size == 25
    assert playlist.url == "https://www.youtube.com/playlist?list=PL1"
    assert playlist.image is None
    assert Playlist(id="PL2", videos=[make_video("v1")]).size == 1


def test_search_results_live_accounts_lists_and_all():
    regular = make_video("regular")
    live = make_video("live", is_live=True)
    upcoming = make_video("upcoming", is_upcoming=True)
    short = make_video("short", is_short=True)
    channel = Channel(id="UC1", title="Channel")
    playlist = Playlist(id="PL1", title="Playlist")
    items = [regular, live, channel, short, upcoming, playlist]
    results = SearchResults(items)

    assert results.videos == [regular, live, upcoming]
    assert results.live == [live, upcoming]
    assert results.shorts == [short]
    assert results.channels == [channel]
    assert results.accounts == [channel]
    assert results.playlists == [playlist]
    assert results.lists == [playlist]
    assert results.all == items
    assert list(results) == items
    assert results.all is not results.items
