#This file generate  by AI
import json
from datetime import datetime, timedelta, timezone

import pytest
from conftest import (
    CHANNEL_A,
    CHANNEL_ABOUT_D,
    CHANNEL_B,
    CHANNEL_BROWSE_A,
    CHANNEL_BROWSE_C,
    CHANNEL_BROWSE_D,
    CHANNEL_C,
    CHANNEL_D,
    CHANNEL_E,
    CHANNEL_PLAYLISTS_PAGE_1,
    CHANNEL_SHORTS_PAGE_1,
    CHANNEL_VIDEOS_PAGE_1,
    PLAYLIST_PAGE_1,
    PLAYLIST_PAGE_2,
    PLAYER_LIVE,
    PLAYER_OK,
    PLAYER_UNAVAILABLE,
    RELATED_PAGE_1,
    SEARCH_PAGE_1,
    SEARCH_PAGE_2,
    VIDEO_RENDERER,
    WATCH_INITIAL_DATA,
    WATCH_INITIAL_DATA_ONLY,
    WATCH_INITIAL_DATA_ONLY_HTML,
    WATCH_PAGE_HTML,
    WATCH_PLAYER_RESPONSE,
    channel_command,
    make_channel_renderer,
    make_lockup_playlist,
    make_lockup_video,
    make_playlist_renderer,
    make_shorts_lockup,
    make_video_renderer,
    runs_text,
    text,
)

from tubeseek.models import Caption, Channel, Playlist, Thumbnail, Video
from tubeseek.parsing import (
    extract_json_assignment,
    find_all,
    find_continuation,
    find_first,
    parse_channel_about_token,
    parse_channel_browse,
    parse_channel_items,
    parse_comment_count,
    parse_channel_links,
    parse_channel_renderer,
    parse_lockup,
    parse_oembed,
    parse_playlist_browse,
    parse_playlist_renderer,
    parse_player,
    parse_reel_item,
    parse_related_response,
    parse_search_response,
    parse_shorts_lockup,
    parse_suggestions,
    parse_video_renderer,
    parse_watch_initial_data,
    parse_watch_page,
    text_of,
    walk,
)


def items_of(data):
    return parse_search_response(data)[0]


# --------------------------------------------------------------------------- generic helpers


def test_walk_find_first_find_all():
    data = {"a": {"target": {"n": 1}, "children": [{"target": {"n": 2}}, "text"]}, "target": "not-a-dict"}
    dicts = list(walk(data))
    assert data in dicts
    assert "text" not in dicts

    # find_first ignores non-dict values for the key.
    assert find_first({"target": 5, "x": {"target": {"ok": True}}}, "target") == {"ok": True}
    assert find_first({"x": 1}, "missing") is None
    assert find_first([{"target": {"n": 1}}, {"target": {"n": 2}}], "target") == {"n": 1}
    assert find_all(data, "target") == [{"n": 1}, {"n": 2}]


def test_text_of():
    assert text_of(None) is None
    assert text_of("plain") == "plain"
    assert text_of({"simpleText": "hello"}) == "hello"
    assert text_of({"content": "content text"}) == "content text"
    assert text_of({"runs": [{"text": "a"}, {"text": "b"}, {"other": 1}]}) == "ab"
    assert text_of({"runs": []}) is None
    assert text_of({"runs": [{"text": ""}]}) is None
    assert text_of({"simpleText": 5}) is None
    assert text_of({}) is None


def test_thumbnails_are_found_under_thumbnails_or_sources():
    video = parse_video_renderer(VIDEO_RENDERER["videoRenderer"])
    assert [(t.url, t.width, t.height) for t in video.thumbnails] == [
        ("https://i.ytimg.com/vi/vid00000001/default.jpg", 120, 90),
        ("https://i.ytimg.com/vi/vid00000001/hq.jpg", 480, 360),
    ]

    # Invalid entries and empty lists are skipped; the first valid list wins.
    renderer = {
        "videoId": "vid00000001",
        "title": text("T"),
        "thumbnail": {
            "thumbnails": [{"width": 10}, "junk"],
            "image": {"sources": [{"url": "https://example.com/ok.jpg", "width": 10, "height": 20}]},
        },
    }
    video = parse_video_renderer(renderer)
    assert [t.url for t in video.thumbnails] == ["https://example.com/ok.jpg"]


def test_find_continuation_only_uses_continuation_items():
    # Default scope is data["contents"], so a continuation item in the header is ignored.
    assert find_continuation(SEARCH_PAGE_1) == "SEARCH_PAGE_2"

    # Chips and old-style continuation data are not continuation items.
    data = {
        "contents": {
            "chip": {"continuationCommand": {"token": "CHIP"}},
            "continuations": [{"nextContinuationData": {"continuation": "OLD"}}],
            "sidebar": {"continuationItemRenderer": {"a": {"continuationCommand": {"token": "SIDEBAR"}}}},
        }
    }
    assert find_continuation(data) == "SIDEBAR"
    assert find_continuation(data, scope=data["contents"]["chip"]) is None

    # Explicit scope is honoured.
    nested = {"first": {"continuationItemRenderer": {"continuationCommand": {"token": "FIRST"}}}}
    nested["second"] = {"continuationItemViewModel": {"x": {"continuationCommand": {"token": "SECOND"}}}}
    assert find_continuation(nested) == "FIRST"
    assert find_continuation(nested, scope=nested["second"]) == "SECOND"

    # continuationItemViewModel with the newer nested continuationCommand.innertubeCommand layout.
    modern = {
        "contents": {
            "continuationItemViewModel": {
                "continuationCommand": {"innertubeCommand": {"continuationCommand": {"token": "MODERN"}}}
            }
        }
    }
    assert find_continuation(modern) == "MODERN"
    assert find_continuation({"contents": {}}) is None
    assert find_continuation([]) is None


# --------------------------------------------------------------------------- renderers


def test_parse_video_renderer_full():
    renderer = VIDEO_RENDERER["videoRenderer"]
    video = parse_video_renderer(renderer)

    assert isinstance(video, Video)
    assert video.id == "vid00000001"
    assert video.title == "Video One"
    assert video.channel == Channel(id=CHANNEL_A, title="Channel A", handle="@ChannelA")
    assert video.duration == 754
    assert video.views == 1_200_000
    assert video.views_text == "1.2M views"
    assert video.published_text == "2 days ago"
    assert isinstance(video.published_at, datetime)
    assert abs(datetime.now(timezone.utc) - timedelta(days=2) - video.published_at) < timedelta(minutes=5)
    assert video.description == "A description snippet"
    assert video.is_live is False
    assert video.is_upcoming is False
    assert video.is_short is False
    assert video.badges == []
    assert video.thumbnail_url == "https://i.ytimg.com/vi/vid00000001/hq.jpg"
    assert video.raw is renderer


def test_parse_video_renderer_live_and_upcoming():
    items = items_of(SEARCH_PAGE_1)
    live = next(v for v in items if isinstance(v, Video) and v.id == "live0000001")
    assert live.is_live is True
    assert live.is_upcoming is False
    assert live.duration is None
    assert live.views == 1234
    assert live.views_text == "1,234 watching now"
    assert live.badges == ["LIVE"]
    assert live.channel == Channel(id=CHANNEL_A, title="Channel A", handle="@ChannelA")
    assert "Streamed" in live.published_text

    upcoming = next(v for v in items if isinstance(v, Video) and v.id == "upcom000001")
    assert upcoming.is_upcoming is True
    assert upcoming.is_live is False
    assert upcoming.badges == ["Upcoming"]


def test_parse_video_renderer_badge_variants():
    renderer = {
        "videoId": "vid00000001",
        "title": text("T"),
        "viewCountText": text("100 views"),
        "badges": [
            {"metadataBadgeRenderer": {"label": "Live now", "style": "BADGE_STYLE_TYPE_LIVE_NOW"}},
            {"metadataBadgeRenderer": {"icon": {"iconType": "CHECK_CIRCLE_FILLED"}}},
        ],
    }
    video = parse_video_renderer(renderer)
    assert video.is_live is True  # detected from the LIVE_NOW style
    assert video.badges == ["Live now"]


def test_parse_video_renderer_minimal_and_fallbacks():
    assert parse_video_renderer({"title": text("No id")}) is None

    renderer = {
        "videoId": "vid00000001",
        "title": runs_text("Runs ", "title"),
        "shortViewCountText": text("50 views"),
        "descriptionSnippet": runs_text("Snippet"),
        "ownerText": {"runs": [{"text": "Plain Channel"}]},
    }
    video = parse_video_renderer(renderer)
    assert video.title == "Runs title"
    assert video.views_text == "50 views"
    assert video.views == 50
    assert video.description == "Snippet"
    assert video.channel == Channel(title="Plain Channel")
    assert video.duration is None
    assert video.thumbnails == []
    assert video.published_at is None
    assert video.published_text is None
    assert video.raw is renderer

    no_channel = parse_video_renderer({"videoId": "vid00000001", "title": text("T"), "ownerText": {}})
    assert no_channel.channel is None
    assert no_channel.description is None


def test_parse_channel_renderer_full():
    renderer = make_channel_renderer()["channelRenderer"]
    channel = parse_channel_renderer(renderer)
    assert channel.id == CHANNEL_C
    assert channel.title == "Channel C"
    assert channel.handle == "@ChannelC"
    assert channel.subscribers == 1_200_000
    assert channel.subscribers_text == "1.2M subscribers"
    assert channel.video_count is None
    assert channel.verified is True
    assert channel.description == "Channel description"
    assert channel.thumbnail_url == f"https://yt3.ggpht.com/{CHANNEL_C}=s176"
    assert channel.raw is renderer


def test_parse_channel_renderer_classifies_metadata_by_content_not_key():
    # Old layout: subscriberCountText holds subscribers and videoCountText holds the video count.
    renderer = {
        "channelId": CHANNEL_C,
        "title": text("Channel"),
        "subscriberCountText": text("1.5M subscribers"),
        "videoCountText": text("345 videos"),
        "navigationEndpoint": {"browseEndpoint": {"canonicalBaseUrl": "/@FromNav"}},
    }
    channel = parse_channel_renderer(renderer)
    assert channel.subscribers == 1_500_000
    assert channel.subscribers_text == "1.5M subscribers"
    assert channel.video_count == 345
    assert channel.video_count_text == "345 videos"
    assert channel.handle == "@FromNav"
    assert channel.verified is False

    # Handle in subscriberCountText, subscribers in videoCountText (current layout), no nav handle.
    renderer = {
        "channelId": CHANNEL_C,
        "title": text("Channel"),
        "subscriberCountText": text("@CurrentHandle"),
        "videoCountText": text("15.8M subscribers"),
    }
    channel = parse_channel_renderer(renderer)
    assert channel.handle == "@CurrentHandle"
    assert channel.subscribers == 15_800_000
    assert channel.video_count is None


def test_parse_channel_renderer_misc():
    assert parse_channel_renderer({"title": text("No id")}) is None

    renderer = {
        "channelId": CHANNEL_C,
        "title": text("Channel"),
        "subscriberCountText": text("12K"),  # no keyword -> treated as subscribers
        "ownerBadges": [
            {"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_VERIFIED"}},
        ],
    }
    channel = parse_channel_renderer(renderer)
    assert channel.subscribers == 12_000
    assert channel.verified is True

    no_handle_renderer = {
        "channelId": CHANNEL_C,
        "title": text("Channel"),
        "navigationEndpoint": {"browseEndpoint": {"canonicalBaseUrl": "/channel/UC123"}},
    }
    assert parse_channel_renderer(no_handle_renderer).handle is None


def test_parse_playlist_renderer():
    renderer = make_playlist_renderer()["playlistRenderer"]
    playlist = parse_playlist_renderer(renderer)
    assert isinstance(playlist, Playlist)
    assert playlist.id == "PLclassic000001"
    assert playlist.title == "Classic Playlist"
    assert playlist.channel == Channel(id=CHANNEL_A, title="Classic Channel", handle="@Classic")
    assert playlist.video_count == 42
    assert playlist.video_count_text == "42 videos"
    assert [t.url for t in playlist.thumbnails] == ["https://i.ytimg.com/vi/PLclassic000001/hq.jpg"]
    assert playlist.raw is renderer

    assert parse_playlist_renderer({"title": text("No id")}) is None

    # Fallback to integer ``videoCount`` and plain-thumbnail fallback.
    minimal = parse_playlist_renderer(
        {
            "playlistId": "PLminimal000001",
            "title": text("Minimal"),
            "videoCount": 7,
            "thumbnail": {"thumbnails": [{"url": "https://example.com/pl.jpg", "width": 1, "height": 2}]},
        }
    )
    assert minimal.video_count == 7
    assert minimal.video_count_text == "7 videos"
    assert minimal.channel is None
    assert [t.url for t in minimal.thumbnails] == ["https://example.com/pl.jpg"]


def test_parse_lockup_video():
    lockup = make_lockup_video("lockvid0001", "Lockup Video")["lockupViewModel"]
    video = parse_lockup(lockup)
    assert isinstance(video, Video)
    assert video.id == "lockvid0001"
    assert video.title == "Lockup Video"
    assert video.channel == Channel(id=CHANNEL_B, title="Channel B", handle="@ChannelB")
    assert video.duration == 260
    assert video.views == 1500
    assert video.views_text == "1.5K views"
    assert video.published_text == "7h ago"
    assert isinstance(video.published_at, datetime)
    assert video.is_short is False
    assert video.thumbnail_url == "https://i.ytimg.com/vi/lockvid0001/hq.jpg"
    assert video.raw is lockup


def test_parse_lockup_bare_count_and_bare_channel_rows():
    # Related videos show the views as a bare "31K" followed by "7h ago".
    lockup = make_lockup_video("relvid00001", "Related", views="31K", published="7h ago")["lockupViewModel"]
    video = parse_lockup(lockup)
    assert video.views_text == "31K"
    assert video.views == 31_000
    assert video.published_text == "7h ago"

    # No command runs: the first plain row value becomes the channel, no duration badge -> None.
    bare = {
        "contentId": "barevid0001",
        "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
        "metadata": {
            "lockupMetadataViewModel": {
                "title": {"content": "Bare Video"},
                "metadata": {
                    "contentMetadataViewModel": {
                        "metadataRows": [
                            {"metadataParts": [{"text": {"content": "Bare Channel"}}]},
                            {"metadataParts": [{"text": {"content": "Watching now"}}, {"text": {"content": "2d ago"}}]},
                        ]
                    }
                },
            }
        },
    }
    video = parse_lockup(bare)
    assert video.channel == Channel(title="Bare Channel")
    assert video.views_text == "Watching now"
    assert video.duration is None
    assert video.thumbnails == []


def test_parse_lockup_playlist():
    lockup = make_lockup_playlist("PLabcdefghijklmnop", "Playlist Lockup")["lockupViewModel"]
    playlist = parse_lockup(lockup)
    assert isinstance(playlist, Playlist)
    assert playlist.id == "PLabcdefghijklmnop"
    assert playlist.title == "Playlist Lockup"
    assert playlist.channel == Channel(id=CHANNEL_B, title="Channel B", handle="@ChannelB")
    assert playlist.video_count == 25
    assert playlist.video_count_text == "25 videos"
    assert playlist.thumbnail_url == "https://i.ytimg.com/vi/PLabcdefghijklmnop/hq.jpg"
    assert playlist.raw is lockup

    # Missing contentType: inferred from the content id prefix.
    no_type = {
        "contentId": "PLinferred000001",
        "metadata": {
            "lockupMetadataViewModel": {
                "title": {"content": "Inferred Playlist"},
                "metadata": {
                    "contentMetadataViewModel": {
                        "metadataRows": [
                            {
                                "metadataParts": [
                                    {"text": {"content": "Playlist"}},
                                    {"text": {"content": "Some Channel"}},
                                ]
                            }
                        ]
                    }
                },
            }
        },
        "contentImage": {
            "thumbnailViewModel": {
                "overlays": [
                    {
                        "thumbnailOverlayBadgeViewModel": {
                            "thumbnailBadges": [{"thumbnailBadgeViewModel": {"text": "10 videos"}}]
                        }
                    }
                ]
            }
        },
    }
    playlist = parse_lockup(no_type)
    assert isinstance(playlist, Playlist)
    assert playlist.channel == Channel(title="Some Channel")
    assert playlist.video_count == 10
    assert playlist.thumbnails == []


def test_parse_lockup_returns_none_without_content_id():
    assert parse_lockup({"contentType": "LOCKUP_CONTENT_TYPE_VIDEO"}) is None


def test_parse_shorts_lockup():
    renderer = make_shorts_lockup()["shortsLockupViewModel"]
    video = parse_shorts_lockup(renderer)
    assert isinstance(video, Video)
    assert video.id == "short000001"
    assert video.title == "Funny short"
    assert video.is_short is True
    assert video.views_text == "31K views"
    assert video.views == 31_000
    assert video.published_text == "4d ago"
    assert isinstance(video.published_at, datetime)
    assert video.channel is None
    assert video.thumbnail_url == "https://i.ytimg.com/vi/short000001/frame.jpg"
    assert video.raw is renderer

    # Falls back to entityId when there is no onTap endpoint.
    no_tap = make_shorts_lockup("short000002", "Another", with_on_tap=False, meta="5K views")[
        "shortsLockupViewModel"
    ]
    video = parse_shorts_lockup(no_tap)
    assert video.id == "short000002"
    assert video.views_text == "5K views"
    assert video.published_text is None
    assert video.views == 5000

    assert parse_shorts_lockup({"entityId": "shorts-shelf-item-"}) is None
    assert parse_shorts_lockup({"entityId": "something-else"}) is None


def test_parse_reel_item():
    renderer = {
        "videoId": "reel0000001",
        "headline": text("Reel Short"),
        "thumbnail": {"thumbnails": [{"url": "https://example.com/reel.jpg", "width": 360, "height": 640}]},
        "viewCountText": text("1K views"),
    }
    video = parse_reel_item(renderer)
    assert video.id == "reel0000001"
    assert video.title == "Reel Short"
    assert video.is_short is True
    assert video.views == 1000
    assert video.views_text == "1K views"
    assert video.thumbnail_url == "https://example.com/reel.jpg"
    assert parse_reel_item({"headline": text("No id")}) is None


# --------------------------------------------------------------------------- page parsers


def test_parse_search_response():
    items, token, estimated = parse_search_response(SEARCH_PAGE_1)
    assert token == "SEARCH_PAGE_2"
    assert estimated == 123456
    assert len(items) == 8

    videos = [item for item in items if isinstance(item, Video) and not item.is_short]
    shorts = [item for item in items if isinstance(item, Video) and item.is_short]
    channels = [item for item in items if isinstance(item, Channel)]
    playlists = [item for item in items if isinstance(item, Playlist)]

    assert [v.id for v in videos] == ["vid00000001", "live0000001", "upcom000001", "lockvid0001"]
    assert [v.id for v in shorts] == ["short000001", "reel0000001"]
    assert [c.id for c in channels] == [CHANNEL_C]
    assert [p.id for p in playlists] == ["PLabcdefghijklmnop"]


def test_parse_search_response_handles_missing_and_bad_estimate():
    items, token, estimated = parse_search_response(SEARCH_PAGE_2)
    assert [v.id for v in items] == ["vid00000011", "vid00000012"]
    assert token == "SEARCH_PAGE_3"
    assert estimated is None
    assert parse_search_response({}) == ([], None, None)
    assert parse_search_response({"estimatedResults": "not-a-number"}) == ([], None, None)


def test_parse_items_filters_by_kind_and_deduplicates():
    from tubeseek.parsing import parse_items

    page = {
        "a": make_lockup_video("lockvid0001", "Lockup Video"),
        "b": {"compactVideoRenderer": make_video_renderer("compact0001", "Compact")["videoRenderer"]},
        "c": make_shorts_lockup("short000001"),
        "d": VIDEO_RENDERER,
        "e": VIDEO_RENDERER,  # duplicate of d
        "f": make_channel_renderer(),
        "g": make_playlist_renderer(),
        "h": make_lockup_playlist("PLabcdefghijklmnop", "Playlist"),
    }
    all_items = parse_items(page)
    assert [getattr(item, "id") for item in all_items] == [
        "lockvid0001",
        "compact0001",
        "short000001",
        "vid00000001",
        CHANNEL_C,
        "PLclassic000001",
        "PLabcdefghijklmnop",
    ]
    assert [v.id for v in parse_items(page, kinds=("video",))] == [
        "lockvid0001",
        "compact0001",
        "vid00000001",
    ]
    assert [v.id for v in parse_items(page, kinds=("short",))] == ["short000001"]
    assert [c.id for c in parse_items(page, kinds=("channel",))] == [CHANNEL_C]
    assert [p.id for p in parse_items(page, kinds=("playlist",))] == [
        "PLclassic000001",
        "PLabcdefghijklmnop",
    ]
    assert parse_items(page, kinds=()) == []
    # Non-dict renderer values are skipped.
    assert parse_items({"videoRenderer": "nope", "channelRenderer": None}) == []


def test_parse_related_response_uses_secondary_results_only():
    videos, token = parse_related_response(RELATED_PAGE_1)
    assert [v.id for v in videos] == ["relvid00001", "relvid00002", "relshort001"]
    assert [v.is_short for v in videos] == [False, False, True]
    assert token == "RELATED_PAGE_2"  # not OUTER_RELATED_DECOY / PRIMARY_DECOY

    assert parse_related_response({}) == ([], None)


def test_parse_channel_browse():
    channel = parse_channel_browse(CHANNEL_BROWSE_D, CHANNEL_D)
    assert channel.id == CHANNEL_D
    assert channel.title == "Lofi Girl"
    assert channel.handle == "@LofiGirl"
    assert channel.description == "Calming beats to relax/study to."
    assert channel.subscribers == 15_800_000
    assert channel.subscribers_text == "15.8M subscribers"
    assert channel.video_count == 1234
    assert channel.video_count_text == "1,234 videos"
    assert channel.verified is True  # AUDIO_BADGE (official artist)
    assert channel.thumbnail_url == "https://yt3.ggpht.com/banner=s160"
    assert channel.raw is CHANNEL_BROWSE_D

    check = parse_channel_browse(CHANNEL_BROWSE_C, CHANNEL_C)
    assert check.verified is True  # CHECK_CIRCLE_FILLED
    assert check.subscribers is None
    assert check.description is None

    plain = parse_channel_browse(CHANNEL_BROWSE_A, CHANNEL_A)
    assert plain.verified is False
    assert plain.title == "Channel A"
    assert plain.thumbnails == []


def test_parse_channel_browse_fallbacks():
    data = {
        "header": {
            "pageHeaderRenderer": {
                "content": {
                    "pageHeaderViewModel": {
                        "title": {"dynamicTextViewModel": {"text": {"content": "Header Title"}}},
                        "description": {
                            "descriptionPreviewViewModel": {
                                "description": {"content": "Header description"}
                            }
                        },
                    }
                }
            }
        }
    }
    channel = parse_channel_browse(data, CHANNEL_A)
    assert channel.id == CHANNEL_A  # fallback to the requested channel id
    assert channel.title == "Header Title"
    assert channel.description == "Header description"
    assert channel.handle is None
    assert channel.verified is False

    empty = parse_channel_browse({}, None)
    assert empty.id is None
    assert empty.title == ""


def test_parse_channel_about_token_and_links():
    assert parse_channel_about_token(CHANNEL_BROWSE_D) == "CHANNEL_ABOUT_D"
    assert parse_channel_about_token(CHANNEL_BROWSE_A) is None

    links = parse_channel_links(CHANNEL_ABOUT_D)
    assert [link.title for link in links] == ["Facebook", "Instagram", "TikTok"]
    assert [link.display_url for link in links] == [
        "facebook.com/LofiGirl",
        "instagram.com/lofigirl",
        "tiktok.com/@lofigirl",
    ]
    assert [link.url for link in links] == [
        "https://www.facebook.com/LofiGirl",
        "https://www.instagram.com/lofigirl/",
        "https://www.tiktok.com/@lofigirl",
    ]
    assert links[0].favicon_url == "https://encrypted-tbn0.gstatic.com/favicon?size=64"
    assert links[0].to_dict() == {
        "title": "Facebook",
        "url": "https://www.facebook.com/LofiGirl",
        "display_url": "facebook.com/LofiGirl",
        "favicon_url": "https://encrypted-tbn0.gstatic.com/favicon?size=64",
    }


def test_parse_channel_links_fallbacks_and_same_as():
    data = {
        "onResponseReceivedEndpoints": [
            {
                "appendContinuationItemsAction": {
                    "continuationItems": [
                        {
                            "aboutChannelRenderer": {
                                "metadata": {
                                    "aboutChannelViewModel": {
                                        "links": [
                                            {
                                                "channelExternalLinkViewModel": {
                                                    "title": {"content": "My Site"},
                                                    "link": {"content": "example.com/me"},
                                                }
                                            }
                                        ]
                                    }
                                }
                            }
                        }
                    ]
                }
            }
        ]
    }
    links = parse_channel_links(data)
    assert [(link.title, link.url, link.display_url, link.favicon_url) for link in links] == [
        ("My Site", "https://example.com/me", "example.com/me", None)
    ]

    # About link without a title falls back to the domain name.
    untitled = {
        "channelExternalLinkViewModel": {
            "link": {
                "content": "github.com/example",
                "commandRuns": [
                    {
                        "onTap": {
                            "innertubeCommand": {
                                "urlEndpoint": {"url": "https://github.com/example"}
                            }
                        }
                    }
                ],
            }
        }
    }
    assert parse_channel_links(untitled)[0].title == "GitHub"

    home = {
        "microformat": {
            "microformatDataRenderer": {
                "channelProfileMicroformatDetails": {
                    "profilePage": {
                        "mainEntity": {
                            "sameAs": [
                                "https://www.facebook.com/X",
                                "https://x.com/x",
                                "https://example.org/me",
                            ]
                        }
                    }
                }
            }
        }
    }
    fallback = parse_channel_links(home)
    assert [(link.title, link.url, link.display_url) for link in fallback] == [
        ("Facebook", "https://www.facebook.com/X", "www.facebook.com/X"),
        ("X (Twitter)", "https://x.com/x", "x.com/x"),
        ("example.org/me", "https://example.org/me", "example.org/me"),
    ]
    # sameAs links are deduplicated by resolved URL (www / trailing slash ignored), order kept.
    home["microformat"]["microformatDataRenderer"]["channelProfileMicroformatDetails"][
        "profilePage"
    ]["mainEntity"]["sameAs"].append("https://facebook.com/X/")
    fallback = parse_channel_links(home)
    assert [link.url for link in fallback] == [
        "https://www.facebook.com/X",
        "https://x.com/x",
        "https://example.org/me",
    ]
    assert parse_channel_links({}) == []


def test_parse_channel_links_dedupes_and_uses_prettified_title_fallback():
    def link_vm(title: str, display: str, url: str) -> dict:
        return {
            "channelExternalLinkViewModel": {
                "title": {"content": title},
                "link": {
                    "content": display,
                    "commandRuns": [
                        {
                            "onTap": {
                                "innertubeCommand": {
                                    "urlEndpoint": {"url": url}
                                }
                            }
                        }
                    ],
                },
            }
        }

    data = {
        "links": [
            link_vm(
                "music.apple.com",
                "music.apple.com/artist/123",
                "https://www.music.apple.com/artist/123",
            ),
            # Same resolved URL in a different form -> duplicate dropped (first wins).
            link_vm(
                "music.apple.com",
                "music.apple.com/artist/123/",
                "https://music.apple.com/artist/123",
            ),
            link_vm(
                "link.lofigirl.com",
                "link.lofigirl.com/shop",
                "https://link.lofigirl.com/shop",
            ),
            # Same domain, different path -> kept with a readable title including the path.
            link_vm(
                "link.lofigirl.com",
                "link.lofigirl.com/music",
                "https://link.lofigirl.com/music",
            ),
        ]
    }
    links = parse_channel_links(data)
    assert [(link.title, link.url, link.display_url) for link in links] == [
        (
            "Apple Music",
            "https://www.music.apple.com/artist/123",
            "music.apple.com/artist/123",
        ),
        ("link.lofigirl.com/shop", "https://link.lofigirl.com/shop", "link.lofigirl.com/shop"),
        ("link.lofigirl.com/music", "https://link.lofigirl.com/music", "link.lofigirl.com/music"),
    ]


def test_parse_channel_items_respects_kind():
    videos, token = parse_channel_items(CHANNEL_VIDEOS_PAGE_1, "videos")
    assert [v.id for v in videos] == ["cvid0000001", "cvid0000002"]
    assert all(isinstance(v, Video) and not v.is_short for v in videos)
    assert token == "CHVIDEOS_P2"

    shorts, token = parse_channel_items(CHANNEL_SHORTS_PAGE_1, "shorts")
    assert [v.id for v in shorts] == ["chshort0001"]
    assert shorts[0].is_short is True
    assert token == "CHSHORTS_P2"

    playlists, token = parse_channel_items(CHANNEL_PLAYLISTS_PAGE_1, "playlists")
    assert [p.id for p in playlists] == ["PLchannelPl0001", "PLchannelPl0002"]
    assert all(isinstance(p, Playlist) for p in playlists)
    assert token == "CHPLAYLISTS_P2"

    # A playlists tab contains no videos and vice versa; the default kind is "videos".
    assert parse_channel_items(CHANNEL_VIDEOS_PAGE_1, "playlists")[0] == []
    assert parse_channel_items(CHANNEL_PLAYLISTS_PAGE_1, "videos")[0] == []
    assert [v.id for v in parse_channel_items(CHANNEL_VIDEOS_PAGE_1)[0]] == [
        "cvid0000001",
        "cvid0000002",
    ]


def test_parse_playlist_browse_first_page():
    playlist = parse_playlist_browse(PLAYLIST_PAGE_1, "PLtestplaylist001")
    assert isinstance(playlist, Playlist)
    assert playlist.id == "PLtestplaylist001"
    assert playlist.title == "Playlist Title"
    assert playlist.channel.id == CHANNEL_B
    assert playlist.channel.title == "Owner Channel"
    assert playlist.channel.handle == "@Owner"
    assert playlist.channel.thumbnail_url == "https://yt3.ggpht.com/owner=s48"
    assert playlist.video_count == 25
    assert playlist.video_count_text == "25 videos"
    assert playlist.views == 1234
    assert playlist.views_text == "1,234 views"
    assert playlist.updated_text == "Updated 2 days ago"
    assert playlist.description == "Playlist description"
    assert playlist.thumbnail_url == "https://i.ytimg.com/vi/plthumb/hq.jpg"
    assert playlist.continuation == "PLAYLIST_PAGE_2"
    # The parser only records the token; the client attaches _fetch_next, which enables has_more.
    assert playlist.has_more is False
    assert playlist._next_index == 2
    assert playlist.raw is PLAYLIST_PAGE_1

    assert [v.id for v in playlist.videos] == ["plvideo0001", "plvideo0002"]
    assert [v.index for v in playlist.videos] == [0, 1]
    assert all(v.playlist_id == "PLtestplaylist001" for v in playlist.videos)
    assert len(playlist) == 2


def test_parse_playlist_browse_continuation_uses_template():
    first = parse_playlist_browse(PLAYLIST_PAGE_1, "PLtestplaylist001")
    second = parse_playlist_browse(PLAYLIST_PAGE_2, "PLtestplaylist001", start_index=2, template=first)

    assert second.id == first.id
    assert second.title == first.title
    assert second.channel is first.channel
    assert second.video_count == first.video_count
    assert second.views == first.views
    assert second.updated_text == first.updated_text
    assert second.description == first.description
    assert second.thumbnails == first.thumbnails
    assert second.thumbnails is not first.thumbnails

    assert [v.id for v in second.videos] == ["plvideo0003", "plvideo0004", "plvideo0005"]
    assert [v.index for v in second.videos] == [2, 3, 4]
    assert all(v.playlist_id == "PLtestplaylist001" for v in second.videos)
    assert second.continuation is None
    assert second._next_index == 5
    assert second.has_more is False
    assert second.raw is PLAYLIST_PAGE_2


def test_parse_playlist_browse_classic_renderer_and_metadata_title():
    data = {
        "metadata": {"playlistMetadataRenderer": {"title": "Metadata Title"}},
        "contents": {
            "playlistVideoListRenderer": {
                "contents": [
                    {
                        "playlistVideoRenderer": {
                            "videoId": "classic0001",
                            "title": runs_text("Classic Video"),
                            "shortBylineText": {
                                "runs": [
                                    {
                                        "text": "Old Channel",
                                        "navigationEndpoint": channel_command(CHANNEL_A, "/@Old"),
                                    }
                                ]
                            },
                            "lengthText": text("3:21"),
                            "videoInfo": runs_text("1K views"),
                            "index": 7,
                        }
                    },
                    {
                        "playlistVideoRenderer": {
                            "videoId": "classic0002",
                            "title": text("Classic Video Two"),
                            "videoInfo": text("Streamed 2 days ago"),
                        }
                    },
                    {"playlistVideoRenderer": {"videoId": "classic0001", "title": text("Duplicate")}},
                ]
            }
        },
    }
    playlist = parse_playlist_browse(data, "PLclassiclist0001", start_index=5)
    assert playlist.title == "Metadata Title"
    assert [v.id for v in playlist.videos] == ["classic0001", "classic0002"]
    assert [v.index for v in playlist.videos] == [5, 6]
    first = playlist.videos[0]
    assert first.title == "Classic Video"
    assert first.channel == Channel(id=CHANNEL_A, title="Old Channel", handle="@Old")
    assert first.duration == 201
    assert first.views == 1000
    assert first.views_text == "1K views"
    assert first.published_text is None
    second = playlist.videos[1]
    assert second.channel is None
    assert second.published_text == "Streamed 2 days ago"
    assert isinstance(second.published_at, datetime)


def test_parse_player_full():
    video = parse_player(PLAYER_OK, "dQw4w9WgXcQ")
    assert video.id == "dQw4w9WgXcQ"
    assert video.title == "Player Video"
    assert video.channel == Channel(id=CHANNEL_E, title="Player Channel")
    assert video.duration == 212
    assert video.views == 1_500_000_000
    assert video.views_text == "1,500,000,000 views"
    assert video.published_at == datetime(2009, 10, 25, tzinfo=timezone.utc)
    assert video.published_text is not None and video.published_text.endswith("ago")
    assert video.description == "Description here"
    assert video.keywords == ["music", "pop"]
    assert video.category == "Music"
    assert video.like_count == 15_000_000
    assert video.is_live is False
    assert video.is_upcoming is False
    assert video.thumbnail_url == "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg"
    assert video.raw is PLAYER_OK

    assert parse_player(PLAYER_UNAVAILABLE, "gone0000001") is None
    assert parse_player({}, "gone0000001") is None


def test_parse_player_live_and_fallbacks():
    live = parse_player(PLAYER_LIVE, "live0000001")
    assert live.is_live is True
    # A running stream reports lengthSeconds="0"; duration/duration_text stay None, not "0:00".
    assert live.duration is None
    assert live.duration_text is None
    assert live.views == 5000
    assert live.published_at is None
    assert live.published_text is None
    assert live.description is None
    assert live.thumbnails == []
    assert live.keywords == []

    # A finished live stream (has length and an upload date) is not marked as live.
    finished = {
        "videoDetails": {
            "videoId": "stream00001",
            "title": "Finished Stream",
            "author": "Author",
            "lengthSeconds": "3600",
            "viewCount": "42",
            "isLiveContent": True,
            "keywords": "not-a-list",
        },
        "microformat": {
            "playerMicroformatRenderer": {
                "uploadDate": "2024-05-01T00:00:00Z",
                "description": text("Micro description"),
                "likeCount": "not-a-number",
                "viewCount": "bad",
            }
        },
    }
    video = parse_player(finished, "stream00001")
    assert video.id == "stream00001"
    assert video.title == "Finished Stream"
    assert video.channel == Channel(title="Author")
    assert video.is_live is False
    assert video.duration == 3600
    assert video.views == 42
    assert video.like_count is None
    assert video.description == "Micro description"
    assert video.published_at == datetime(2024, 5, 1, tzinfo=timezone.utc)
    assert video.keywords == []

    # Live content with no length and no upload date is treated as live; bad numbers become None.
    live_ish = {
        "videoDetails": {
            "videoId": "stream00002",
            "title": "Live?",
            "lengthSeconds": "bad",
            "viewCount": "bad",
            "isLiveContent": True,
        }
    }
    video = parse_player(live_ish, "stream00002")
    assert video.is_live is True
    assert video.duration is None
    assert video.views is None


def test_parse_oembed():
    data = {
        "title": "oEmbed Title",
        "author_name": "oEmbed Author",
        "thumbnail_url": "https://i.ytimg.com/vi/oembed00001/hqdefault.jpg",
    }
    video = parse_oembed(data, "oembed00001")
    assert video.id == "oembed00001"
    assert video.title == "oEmbed Title"
    assert video.channel == Channel(title="oEmbed Author")
    assert video.thumbnail_url == "https://i.ytimg.com/vi/oembed00001/hqdefault.jpg"
    assert video.raw is data

    minimal = parse_oembed({}, "oembed00001")
    assert minimal.title == ""
    assert minimal.channel == Channel(title="")
    assert minimal.thumbnails == []


def test_parse_suggestions():
    jsonp = 'window.google.ac.h(["lofi", [["lofi hip hop", 0], ["lofi girl", 0], ["lofi beats", 0]], {}])'
    assert parse_suggestions(jsonp) == ["lofi hip hop", "lofi girl", "lofi beats"]

    assert parse_suggestions('["q", [["a", 0], "b", ["c"], [], [1, "d"]]]') == ["a", "b", "c"]
    assert parse_suggestions("") == []
    assert parse_suggestions("not json at all") == []
    assert parse_suggestions('{"not": "a list"}') == []
    assert parse_suggestions('["only-one"]') == []
    assert parse_suggestions('["q", "not a list"]') == []
    assert parse_suggestions("callback([\"q\", [[\"x\", 0]]]);") == ["x"]


# --------------------------------------------------------------------------- expanded player metadata


def test_parse_player_expanded_metadata():
    video = parse_player(WATCH_PLAYER_RESPONSE, "watch000001")
    assert video.id == "watch000001"
    assert video.channel == Channel(id=CHANNEL_E, title="Watch Channel", handle="@watchhandle")
    assert video.thumbnail_url == "https://i.ytimg.com/vi/watch000001/maxresdefault.jpg"
    assert video.duration == 872
    assert video.views == 85405
    assert video.like_count == 1496
    assert video.category == "Music"
    assert video.genre == "music"
    assert video.is_family_safe is True
    assert video.is_unlisted is False
    assert video.is_embeddable is True
    assert video.is_live_content is False
    assert video.available_countries == ["US", "LK"]
    assert video.captions == [
        Caption(
            language_code="en",
            name="English",
            kind=None,
            is_auto_generated=False,
            url="https://www.youtube.com/api/timedtext?v=watch000001&lang=en",
        ),
        Caption(
            language_code="si",
            name="Sinhala (auto-generated)",
            kind="asr",
            is_auto_generated=True,
            url="https://www.youtube.com/api/timedtext?v=watch000001&lang=si&kind=asr",
        ),
    ]


def test_parse_player_owner_handle_and_bool_parsing():
    data = {
        "videoDetails": {
            "videoId": "vid00000042",
            "title": "T",
            "author": "A",
            "shortDescription": "D",
            "lengthSeconds": "10",
            "isLiveContent": True,
        },
        "microformat": {
            "playerMicroformatRenderer": {
                "ownerProfileUrl": "http://www.youtube.com/@deepmelodyyy",
                "isFamilySafe": "yes",  # not a bool -> ignored
                "isUnlisted": True,
                "playableInEmbed": "no",
                "availableCountries": ["US", 1, None, "LK"],
                "liveBroadcastDetails": {"isLiveNow": False, "startTimestamp": "2999-01-01T00:00:00Z"},
            }
        },
        "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": "bad"}},
    }
    video = parse_player(data, "vid00000042")
    assert video.channel.handle == "@deepmelodyyy"
    assert video.is_family_safe is None
    assert video.is_unlisted is True
    assert video.is_embeddable is None
    assert video.available_countries == ["US", "LK"]
    assert video.captions == []
    assert video.is_upcoming is True
    assert video.is_live is False
    # No publish/upload date -> no published_at/text
    assert video.published_at is None
    assert video.published_text is None


def test_parse_player_upcoming_broadcast_is_not_live():
    data = {
        "videoDetails": {
            "videoId": "upcom000001",
            "title": "Premiere",
            "author": "Channel",
            "lengthSeconds": "0",
            "isLiveContent": True,
        },
        "microformat": {
            "playerMicroformatRenderer": {
                "liveBroadcastDetails": {
                    "isLiveNow": False,
                    "startTimestamp": "2999-01-01T00:00:00Z",
                }
            }
        },
    }
    video = parse_player(data, "upcom000001")
    assert video.is_upcoming is True
    assert video.is_live is False
    assert video.duration is None
    assert video.duration_text is None


def test_parse_player_nested_captions_variants_and_dedupe():
    data = {
        "videoDetails": {
            "videoId": "v",
            "title": "Title",
            "lengthSeconds": "10",
        },
        "playerResponse": {
            "captions": {
                "playerCaptionsTracklistRenderer": {
                    "captionTracks": [
                        {
                            "baseUrl": "https://www.youtube.com/api/timedtext?v=v&lang=en",
                            "name": {"simpleText": "English"},
                            "languageCode": "en",
                            "vssId": ".en",
                        },
                        # Duplicate language/kind/url is dropped.
                        {
                            "baseUrl": "https://www.youtube.com/api/timedtext?v=v&lang=en",
                            "name": {"runs": [{"text": "English"}]},
                            "languageCode": "en",
                            "vssId": ".en",
                        },
                        {
                            "url": "https://www.youtube.com/api/timedtext?v=v&lang=si&kind=asr",
                            "name": {"content": "Sinhala auto-generated"},
                            "languageCode": "si",
                            "kind": "asr",
                        },
                        {
                            "baseUrl": "https://www.youtube.com/api/timedtext?v=v&lang=fr",
                            "languageName": "French",
                            "lang": "fr",
                            "vssId": "a.fr",
                        },
                    ]
                }
            }
        }
    }
    video = parse_player(data, "v")
    assert [(c.language_code, c.name, c.kind, c.is_auto_generated, c.url) for c in video.captions] == [
        (
            "en",
            "English",
            None,
            False,
            "https://www.youtube.com/api/timedtext?v=v&lang=en",
        ),
        (
            "si",
            "Sinhala auto-generated",
            "asr",
            True,
            "https://www.youtube.com/api/timedtext?v=v&lang=si&kind=asr",
        ),
        (
            "fr",
            "French",
            None,
            True,
            "https://www.youtube.com/api/timedtext?v=v&lang=fr",
        ),
    ]


def test_parse_player_top_level_playable_in_embed_wins():
    data = {
        "videoDetails": {"videoId": "v", "title": "T"},
        "microformat": {"playerMicroformatRenderer": {"playableInEmbed": False}},
        "playableInEmbed": True,
    }
    assert parse_player(data, "v").is_embeddable is True


# --------------------------------------------------------------------------- watch page parsing


def test_extract_json_assignment_handles_strings_escapes_and_noise():
    html = (
        "<html><script>var x = 1;</script>"
        '<script>var ytInitialPlayerResponse = {"a": "brace } { \\" still string", "b": {"c": [1, 2, {}]}};'
        "var other = 2;</script></html>"
    )
    assert extract_json_assignment(html, "ytInitialPlayerResponse") == {
        "a": 'brace } { " still string',
        "b": {"c": [1, 2, {}]},
    }
    assert extract_json_assignment(html, "missing") is None
    assert extract_json_assignment("", "ytInitialPlayerResponse") is None
    # Broken JSON after a marker is skipped and a later valid assignment is used.
    html2 = 'ytInitialPlayerResponse = {"broken": ; ytInitialPlayerResponse = {"ok": true};'
    assert extract_json_assignment(html2, "ytInitialPlayerResponse") == {"ok": True}
    # A marker without any following object returns None.
    assert extract_json_assignment("ytInitialData = nothing here", "ytInitialData") is None


def test_parse_watch_initial_data():
    video = parse_watch_initial_data(WATCH_INITIAL_DATA, "watch000001")
    assert video.id == "watch000001"
    assert video.title == "Watch Video"
    assert video.views == 85405
    assert video.views_text == "85,405 views"
    assert video.channel == Channel(id=CHANNEL_E, title="Watch Channel", handle="@watchhandle")
    assert video.description == "Watch description from initial data"
    assert video.published_at == datetime(2024, 1, 15, tzinfo=timezone.utc)
    assert video.published_text == "2 years ago"
    assert video.duration is None
    assert video.thumbnail_url == "https://yt3.ggpht.com/watchowner=s48"

    assert parse_watch_initial_data({}, "v") is None
    assert parse_watch_initial_data({"videoPrimaryInfoRenderer": {"title": runs_text("")}}, "v") is None


def test_parse_watch_page_player_and_initial_data_merged():
    video = parse_watch_page(WATCH_PAGE_HTML, "watch000001")
    assert video.title == "Watch Video"
    assert video.duration == 872
    # Player response wins where both exist.
    assert video.description == "Watch description"
    assert video.views == 85405
    assert video.channel == Channel(id=CHANNEL_E, title="Watch Channel", handle="@watchhandle")
    assert video.captions[0].language_code == "en"


def test_parse_watch_page_player_fills_missing_fields_from_initial_data():
    player = {
        "videoDetails": {"videoId": "watch000001", "title": "Watch Video", "lengthSeconds": "60"},
    }
    html = f"<script>var ytInitialPlayerResponse = {json.dumps(player)}; var ytInitialData = {json.dumps(WATCH_INITIAL_DATA)};</script>"
    video = parse_watch_page(html, "watch000001")
    assert video.duration == 60
    assert video.title == "Watch Video"
    assert video.views == 85405
    assert video.channel == Channel(id=CHANNEL_E, title="Watch Channel", handle="@watchhandle")
    assert video.description == "Watch description from initial data"
    assert video.published_at == datetime(2024, 1, 15, tzinfo=timezone.utc)
    assert video.published_text == "2 years ago"
    assert video.thumbnail_url == "https://yt3.ggpht.com/watchowner=s48"


def test_parse_comment_count_forms():
    # TV/embedded clients: commentsEntryPointRenderer
    assert (
        parse_comment_count(
            {"commentsEntryPointRenderer": {"commentCount": {"simpleText": "2.4M"}}}
        )
        == 2_400_000
    )
    # WEB/MWEB watch-next: comments engagement panel header contextualInfo
    panel = {
        "engagementPanels": [
            {
                "engagementPanelSectionListRenderer": {
                    "panelIdentifier": "engagement-panel-comments-section",
                    "header": {
                        "engagementPanelTitleHeaderRenderer": {
                            "title": {"runs": [{"text": "Comments"}]},
                            "contextualInfo": {"runs": [{"text": "1.2K"}]},
                        }
                    },
                }
            }
        ]
    }
    assert parse_comment_count(panel) == 1200
    # Other entry-point shapes
    assert (
        parse_comment_count({"commentsEntryPointHeaderRenderer": {"commentCount": runs_text("37")}})
        == 37
    )
    assert (
        parse_comment_count({"commentsHeaderRenderer": {"countText": runs_text("850 Comments")}})
        == 850
    )
    # "Comments" (no number) is not a count; "No comments" means zero.
    assert parse_comment_count({"commentsHeaderRenderer": {"countText": runs_text("Comments")}}) is None
    no_comments = {
        "engagementPanelSectionListRenderer": {
            "panelIdentifier": "engagement-panel-comments-section",
            "header": {
                "engagementPanelTitleHeaderRenderer": {
                    "title": runs_text("Comments"),
                    "contextualInfo": runs_text("No comments"),
                }
            },
        }
    }
    assert parse_comment_count(no_comments) == 0
    assert parse_comment_count({}) is None


def test_parse_watch_initial_data_comment_count():
    data = json.loads(json.dumps(WATCH_INITIAL_DATA))
    panel = {
        "engagementPanelSectionListRenderer": {
            "panelIdentifier": "engagement-panel-comments-section",
            "header": {
                "engagementPanelTitleHeaderRenderer": {
                    "title": runs_text("Comments"),
                    "contextualInfo": runs_text("2.4M"),
                }
            },
        }
    }
    data["engagementPanels"] = [panel]
    video = parse_watch_initial_data(data, "watch000001")
    assert video.comment_count == 2_400_000

    # Merged watch page: the player response has no count, initial data supplies it.
    player = {"videoDetails": {"videoId": "watch000001", "title": "Watch Video"}}
    html = (
        f"<script>var ytInitialPlayerResponse = {json.dumps(player)}; "
        f"var ytInitialData = {json.dumps(data)};</script>"
    )
    assert parse_watch_page(html, "watch000001").comment_count == 2_400_000


def test_parse_watch_page_fallbacks():
    video = parse_watch_page(WATCH_INITIAL_DATA_ONLY_HTML, "oembed00001")
    assert video.title == "Initial Data Video"
    assert video.views == 3200
    assert video.channel == Channel(id=CHANNEL_D, title="Data Owner", handle="@dataowner")
    assert video.duration is None

    assert parse_watch_page("<html>no data</html>", "v") is None
    assert parse_watch_page("", "v") is None
    # Marker present but nothing usable inside.
    assert parse_watch_page("<script>var ytInitialPlayerResponse = {};</script>", "v") is None


def test_parse_oembed_enhanced():
    data = {
        "title": "oEmbed Title",
        "author_name": "oEmbed Author",
        "author_url": "https://www.youtube.com/@oembedauthor",
        "thumbnail_url": "https://i.ytimg.com/vi/oembed00001/hqdefault.jpg",
        "thumbnail_width": 480,
        "thumbnail_height": 360,
    }
    video = parse_oembed(data, "oembed00001")
    assert video.channel == Channel(title="oEmbed Author", handle="@oembedauthor")
    assert video.thumbnails == [
        Thumbnail(url="https://i.ytimg.com/vi/oembed00001/hqdefault.jpg", width=480, height=360)
    ]

    channel_data = {
        "title": "T",
        "author_name": "A",
        "author_url": "https://www.youtube.com/channel/UC" + "e" * 22,
    }
    video = parse_oembed(channel_data, "v")
    assert video.channel == Channel(title="A", id="UC" + "e" * 22, handle=None)
