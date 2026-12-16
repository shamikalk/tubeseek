"""Shared fixtures: realistic fake YouTube responses served through an ``httpx.MockTransport``.

Nothing here touches the network. Every request made by the clients is recorded so tests can
assert on the payloads that were actually sent.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

import httpx
import pytest

from tubeseek.client import CHANNEL_TAB_PARAMS
from tubeseek.filters import encode_search_params

# --------------------------------------------------------------------------- ids

CHANNEL_A = "UC" + "a" * 22
CHANNEL_B = "UC" + "b" * 22
CHANNEL_C = "UC" + "c" * 22
CHANNEL_D = "UC" + "d" * 22
CHANNEL_K = "UC" + "k" * 22
CHANNEL_E = "UC" + "e" * 22


# --------------------------------------------------------------------------- builders


def text(content: str) -> dict:
    return {"simpleText": content}


def runs_text(*parts: str) -> dict:
    return {"runs": [{"text": part} for part in parts]}


def channel_command(channel_id: str, handle: str) -> dict:
    canonical = handle if handle.startswith("/") else f"/{handle}"
    return {"browseEndpoint": {"browseId": channel_id, "canonicalBaseUrl": canonical}}


def make_video_renderer(
    video_id: str = "vid00000001",
    title: str = "Video One",
    *,
    channel_name: str = "Channel A",
    channel_id: str = CHANNEL_A,
    handle: str = "@ChannelA",
    views: str = "1.2M views",
    published: str = "2 days ago",
    length: str = "12:34",
    description: str = "A description snippet",
    badges: List[dict] = None,
) -> dict:
    renderer: Dict[str, Any] = {
        "videoId": video_id,
        "title": runs_text(title),
        "ownerText": {
            "runs": [
                {
                    "text": channel_name,
                    "navigationEndpoint": channel_command(channel_id, handle),
                }
            ]
        },
        "thumbnail": {
            "thumbnails": [
                {
                    "url": f"https://i.ytimg.com/vi/{video_id}/default.jpg",
                    "width": 120,
                    "height": 90,
                },
                {
                    "url": f"https://i.ytimg.com/vi/{video_id}/hq.jpg",
                    "width": 480,
                    "height": 360,
                },
            ]
        },
        "viewCountText": text(views),
        "publishedTimeText": text(published),
        "lengthText": text(length),
    }
    if description is not None:
        renderer["detailedMetadataSnippets"] = [{"snippetText": runs_text(description)}]
    if badges:
        renderer["badges"] = [{"metadataBadgeRenderer": badge} for badge in badges]
    return {"videoRenderer": renderer}


def make_lockup_video(
    video_id: str,
    title: str,
    *,
    channel_name: str = "Channel B",
    channel_id: str = CHANNEL_B,
    handle: str = "@ChannelB",
    views: str = "1.5K views",
    published: str = "7h ago",
    duration: str = "4:20",
) -> dict:
    overlays = (
        [
            {
                "thumbnailOverlayBadgeViewModel": {
                    "thumbnailBadges": [{"thumbnailBadgeViewModel": {"text": duration}}]
                }
            }
        ]
        if duration
        else []
    )
    return {
        "lockupViewModel": {
            "contentId": video_id,
            "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
            "metadata": {
                "lockupMetadataViewModel": {
                    "title": {"content": title},
                    "metadata": {
                        "contentMetadataViewModel": {
                            "metadataRows": [
                                {
                                    "metadataParts": [
                                        {
                                            "text": {
                                                "content": channel_name,
                                                "commandRuns": [
                                                    {
                                                        "onTap": {
                                                            "innertubeCommand": channel_command(
                                                                channel_id, handle
                                                            )
                                                        }
                                                    }
                                                ],
                                            }
                                        },
                                        {"text": {"content": views}},
                                        {"text": {"content": published}},
                                    ]
                                }
                            ]
                        }
                    },
                }
            },
            "contentImage": {
                "thumbnailViewModel": {
                    "image": {
                        "sources": [
                            {
                                "url": f"https://i.ytimg.com/vi/{video_id}/hq.jpg",
                                "width": 640,
                                "height": 360,
                            }
                        ]
                    },
                    "overlays": overlays,
                }
            },
        }
    }


def make_lockup_playlist(
    playlist_id: str,
    title: str,
    *,
    channel_name: str = "Channel B",
    channel_id: str = CHANNEL_B,
    handle: str = "@ChannelB",
    count: str = "25 videos",
) -> dict:
    return {
        "lockupViewModel": {
            "contentId": playlist_id,
            "contentType": "LOCKUP_CONTENT_TYPE_PLAYLIST",
            "metadata": {
                "lockupMetadataViewModel": {
                    "title": {"content": title},
                    "metadata": {
                        "contentMetadataViewModel": {
                            "metadataRows": [
                                {
                                    "metadataParts": [
                                        {
                                            "text": {
                                                "content": channel_name,
                                                "commandRuns": [
                                                    {
                                                        "onTap": {
                                                            "innertubeCommand": channel_command(
                                                                channel_id, handle
                                                            )
                                                        }
                                                    }
                                                ],
                                            }
                                        },
                                        {"text": {"content": "View full playlist"}},
                                    ]
                                }
                            ]
                        }
                    },
                }
            },
            "contentImage": {
                "thumbnailViewModel": {
                    "image": {
                        "sources": [
                            {
                                "url": f"https://i.ytimg.com/vi/{playlist_id}/hq.jpg",
                                "width": 640,
                                "height": 360,
                            }
                        ]
                    },
                    "overlays": [
                        {
                            "thumbnailOverlayBadgeViewModel": {
                                "thumbnailBadges": [
                                    {"thumbnailBadgeViewModel": {"text": count}}
                                ]
                            }
                        }
                    ],
                }
            },
        }
    }


def make_shorts_lockup(
    video_id: str = "short000001",
    title: str = "Funny short",
    *,
    meta: str = "31K views · 4d ago",
    with_on_tap: bool = True,
) -> dict:
    renderer: Dict[str, Any] = {
        "entityId": f"shorts-shelf-item-{video_id}",
        "overlayMetadata": {
            "primaryText": {"content": title},
            "secondRow": {"metadataParts": [{"text": {"content": meta}}]},
        },
        "thumbnailViewModel": {
            "image": {
                "sources": [
                    {
                        "url": f"https://i.ytimg.com/vi/{video_id}/frame.jpg",
                        "width": 360,
                        "height": 640,
                    }
                ]
            }
        },
    }
    if with_on_tap:
        renderer["onTap"] = {"innertubeCommand": {"reelWatchEndpoint": {"videoId": video_id}}}
    return {"shortsLockupViewModel": renderer}


def make_channel_renderer(
    channel_id: str = CHANNEL_C,
    title: str = "Channel C",
    *,
    handle: str = "@ChannelC",
    subscribers: str = "1.2M subscribers",
    verified: bool = True,
    description: str = "Channel description",
) -> dict:
    renderer: Dict[str, Any] = {
        "channelId": channel_id,
        "title": text(title),
        "thumbnail": {
            "thumbnails": [
                {"url": f"https://yt3.ggpht.com/{channel_id}=s176", "width": 176, "height": 176}
            ]
        },
        "descriptionSnippet": runs_text(description),
        "subscriberCountText": text(handle),
        "videoCountText": text(subscribers),
    }
    if verified:
        renderer["ownerBadges"] = [
            {
                "metadataBadgeRenderer": {
                    "icon": {"iconType": "CHECK_CIRCLE_FILLED"},
                    "style": "BADGE_STYLE_TYPE_VERIFIED",
                }
            }
        ]
    return {"channelRenderer": renderer}


def make_playlist_renderer(
    playlist_id: str = "PLclassic000001",
    title: str = "Classic Playlist",
    *,
    channel_name: str = "Classic Channel",
    channel_id: str = CHANNEL_A,
    handle: str = "@Classic",
    count: str = "42 videos",
) -> dict:
    return {
        "playlistRenderer": {
            "playlistId": playlist_id,
            "title": runs_text(title),
            "shortBylineText": {
                "runs": [
                    {
                        "text": channel_name,
                        "navigationEndpoint": channel_command(channel_id, handle),
                    }
                ]
            },
            "videoCountText": text(count),
            "thumbnails": [
                {
                    "url": f"https://i.ytimg.com/vi/{playlist_id}/hq.jpg",
                    "width": 480,
                    "height": 360,
                }
            ],
        }
    }


def continuation_item(token: str) -> dict:
    return {
        "continuationItemRenderer": {
            "trigger": "CONTINUATION_TRIGGER_ON_ITEM_SHOWN",
            "continuationEndpoint": {
                "clickTrackingParams": "abc",
                "continuationCommand": {
                    "token": token,
                    "request": "CONTINUATION_REQUEST_TYPE_SEARCH",
                },
            },
        }
    }


def continuation_vm(token: str) -> dict:
    return {
        "continuationItemViewModel": {
            "continuationCommand": {
                "innertubeCommand": {
                    "clickTrackingParams": "abc",
                    "continuationCommand": {
                        "token": token,
                        "request": "CONTINUATION_REQUEST_TYPE_BROWSE",
                    },
                }
            }
        }
    }


# --------------------------------------------------------------------------- Innertube fixtures

VIDEO_RENDERER = make_video_renderer()

# ``search(type="channel")`` only returns channels on real YouTube.
SEARCH_CHANNELS = {
    "contents": {
        "twoColumnSearchResultsRenderer": {
            "primaryContents": {
                "sectionListRenderer": {
                    "contents": [
                        {
                            "itemSectionRenderer": {
                                "contents": [
                                    make_channel_renderer(),
                                    make_channel_renderer(
                                        "UC" + "m" * 22,
                                        "Second Channel",
                                        handle="@Second",
                                        subscribers="5K subscribers",
                                        verified=False,
                                    ),
                                ]
                            }
                        }
                    ]
                }
            }
        }
    }
}

SEARCH_PAGE_1 = {
    "estimatedResults": "123456",
    # Decoy continuation outside ``contents`` — must never be picked up.
    "header": {"continuationItemRenderer": {"continuationCommand": {"token": "OUTER_DECOY"}}},
    "contents": {
        "twoColumnSearchResultsRenderer": {
            "primaryContents": {
                "sectionListRenderer": {
                    "contents": [
                        {
                            "itemSectionRenderer": {
                                "contents": [
                                    {
                                        "chipCloudChipRenderer": {
                                            "navigationEndpoint": {
                                                "continuationCommand": {"token": "CHIP_DECOY"}
                                            }
                                        }
                                    }
                                ]
                            }
                        },
                        {
                            "itemSectionRenderer": {
                                "contents": [
                                    VIDEO_RENDERER,
                                    make_video_renderer(
                                        "live0000001",
                                        "Live News",
                                        views="1,234 watching now",
                                        published="Streamed 2 hours ago",
                                        length="1:00:00",
                                        description=None,
                                        badges=[{"label": "LIVE", "icon": {"iconType": "LIVE"}}],
                                    ),
                                    make_video_renderer(
                                        "upcom000001",
                                        "Upcoming Stream",
                                        views="0 waiting",
                                        published="Scheduled for 2 days ago",
                                        length="1:00:00",
                                        badges=[{"label": "Upcoming"}],
                                    ),
                                    make_channel_renderer(),
                                    make_lockup_video("lockvid0001", "Lockup Video"),
                                    make_lockup_playlist("PLabcdefghijklmnop", "Playlist Lockup"),
                                    make_shorts_lockup(),
                                    {
                                        "reelItemRenderer": {
                                            "videoId": "reel0000001",
                                            "headline": text("Reel Short"),
                                            "thumbnail": {
                                                "thumbnails": [
                                                    {
                                                        "url": "https://i.ytimg.com/vi/reel0000001/hq.jpg",
                                                        "width": 360,
                                                        "height": 640,
                                                    }
                                                ]
                                            },
                                            "viewCountText": text("1K views"),
                                        }
                                    },
                                ]
                            }
                        },
                    ],
                    # Old-style continuation data — must be ignored.
                    "continuations": [{"nextContinuationData": {"continuation": "OLD_STYLE_DECOY"}}],
                }
            }
        }
    },
}
SEARCH_PAGE_1["contents"]["twoColumnSearchResultsRenderer"]["primaryContents"][
    "sectionListRenderer"
]["contents"][1]["itemSectionRenderer"]["contents"].append(continuation_item("SEARCH_PAGE_2"))

SEARCH_PAGE_2 = {
    "contents": {
        "twoColumnSearchResultsRenderer": {
            "primaryContents": {
                "sectionListRenderer": {
                    "contents": [
                        {
                            "itemSectionRenderer": {
                                "contents": [
                                    make_video_renderer("vid00000011", "Page Two Video A"),
                                    make_video_renderer("vid00000012", "Page Two Video B"),
                                    continuation_item("SEARCH_PAGE_3"),
                                ]
                            }
                        }
                    ]
                }
            }
        }
    }
}

SEARCH_PAGE_3 = {
    "contents": {
        "twoColumnSearchResultsRenderer": {
            "primaryContents": {
                "sectionListRenderer": {
                    "contents": [
                        {
                            "itemSectionRenderer": {
                                "contents": [make_video_renderer("vid00000021", "Last Page Video")]
                            }
                        }
                    ]
                }
            }
        }
    }
}

RELATED_PAGE_1 = {
    # Decoy continuation that is NOT inside ``secondaryResults``.
    "topbar": {"continuationItemRenderer": {"continuationCommand": {"token": "OUTER_RELATED_DECOY"}}},
    "contents": {
        "twoColumnWatchNextResults": {
            "results": {
                "results": {
                    "contents": [{"videoPrimaryInfoRenderer": {"title": runs_text("Watching")}}],
                    "continuations": [
                        {"continuationItemRenderer": {"continuationCommand": {"token": "PRIMARY_DECOY"}}}
                    ],
                }
            },
            "secondaryResults": {
                "secondaryResults": {
                    "results": [
                        make_lockup_video(
                            "relvid00001",
                            "Related Video One",
                            views="31K",
                            published="7h ago",
                            duration="3:05",
                        ),
                        make_lockup_video(
                            "relvid00002",
                            "Related Video Two",
                            views="2M views",
                            published="1 year ago",
                            duration="10:00",
                        ),
                        make_shorts_lockup("relshort001", "Related Short", meta="5K views · 2d ago"),
                        continuation_vm("RELATED_PAGE_2"),
                    ],
                    "continuations": [{"nextContinuationData": {"continuation": "OLD_RELATED_DECOY"}}],
                }
            },
        }
    },
}

RELATED_PAGE_2 = {
    "contents": {
        "twoColumnWatchNextResults": {
            "secondaryResults": {
                "secondaryResults": {
                    "results": [
                        make_lockup_video("relvid00021", "Related Page Two", views="8K views")
                    ]
                }
            }
        }
    }
}

CHANNEL_BROWSE_D = {
    "metadata": {
        "channelMetadataRenderer": {
            "title": "Lofi Girl",
            "description": "  Calming beats to relax/study to.  ",
            "externalId": CHANNEL_D,
            "vanityChannelUrl": "http://www.youtube.com/@LofiGirl",
            "avatar": {
                "thumbnails": [
                    {"url": "https://yt3.ggpht.com/avatar=s88", "width": 88, "height": 88}
                ]
            },
        }
    },
    "header": {
        "pageHeaderRenderer": {
            "content": {
                "pageHeaderViewModel": {
                    "title": {
                        "dynamicTextViewModel": {
                            "text": {
                                "content": "Lofi Girl",
                                "attachmentRuns": [
                                    {
                                        "element": {
                                            "clientResource": {"imageName": "AUDIO_BADGE"}
                                        }
                                    }
                                ],
                            }
                        }
                    },
                    "description": {
                        "descriptionPreviewViewModel": {
                            "description": {"content": "Header description"}
                        }
                    },
                    "image": {
                        "sources": [
                            {"url": "https://yt3.ggpht.com/banner=s160", "width": 160, "height": 160}
                        ]
                    },
                    "metadata": {
                        "contentMetadataViewModel": {
                            "metadataRows": [
                                {
                                    "metadataParts": [
                                        {"text": {"content": "@LofiGirl"}},
                                        {"text": {"content": "15.8M subscribers"}},
                                        {"text": {"content": "1,234 videos"}},
                                    ]
                                }
                            ]
                        }
                    },
                }
            }
        }
    },
}

CHANNEL_BROWSE_C = {
    "metadata": {"channelMetadataRenderer": {"title": "Channel C", "externalId": CHANNEL_C}},
    "header": {
        "pageHeaderRenderer": {
            "content": {
                "pageHeaderViewModel": {
                    "title": {
                        "dynamicTextViewModel": {
                            "text": {
                                "content": "Channel C",
                                "attachmentRuns": [
                                    {
                                        "element": {
                                            "clientResource": {"imageName": "CHECK_CIRCLE_FILLED"}
                                        }
                                    }
                                ],
                            }
                        }
                    }
                }
            }
        }
    },
}

CHANNEL_BROWSE_A = {
    "metadata": {"channelMetadataRenderer": {"title": "Channel A", "externalId": CHANNEL_A}},
    "header": {},
}

CHANNEL_VIDEOS_PAGE_1 = {
    "contents": {
        "twoColumnBrowseResultsRenderer": {
            "tabs": [
                {
                    "tabRenderer": {
                        "content": {
                            "richGridRenderer": {
                                "contents": [
                                    {
                                        "richItemRenderer": {
                                            "content": make_lockup_video(
                                                "cvid0000001", "Channel Video One"
                                            )
                                        }
                                    },
                                    {
                                        "richItemRenderer": {
                                            "content": make_lockup_video(
                                                "cvid0000002", "Channel Video Two"
                                            )
                                        }
                                    },
                                    continuation_item("CHVIDEOS_P2"),
                                ]
                            }
                        }
                    }
                }
            ]
        }
    }
}

CHANNEL_VIDEOS_PAGE_2 = {
    "onResponseReceivedActions": [
        {
            "appendContinuationItemsAction": {
                "continuationItems": [make_lockup_video("cvid0000003", "Channel Video Three")]
            }
        }
    ]
}

CHANNEL_SHORTS_PAGE_1 = {
    "contents": {
        "richItemRenderer": make_shorts_lockup("chshort0001", "Channel Short One"),
        "continuation": continuation_item("CHSHORTS_P2"),
    }
}

CHANNEL_SHORTS_PAGE_2 = {
    "onResponseReceivedActions": [
        {
            "appendContinuationItemsAction": {
                "continuationItems": [make_shorts_lockup("chshort0002", "Channel Short Two")]
            }
        }
    ]
}

CHANNEL_PLAYLISTS_PAGE_1 = {
    "contents": {
        "gridRenderer": {
            "items": [
                make_lockup_playlist("PLchannelPl0001", "Channel Playlist One"),
                make_lockup_playlist("PLchannelPl0002", "Channel Playlist Two"),
                continuation_item("CHPLAYLISTS_P2"),
            ]
        }
    }
}

CHANNEL_PLAYLISTS_PAGE_2 = {
    "onResponseReceivedActions": [
        {
            "appendContinuationItemsAction": {
                "continuationItems": [make_lockup_playlist("PLchannelPl0003", "Channel Playlist Three")]
            }
        }
    ]
}

PLAYLIST_PAGE_1 = {
    "metadata": {"playlistMetadataRenderer": {"title": "Meta Title"}},
    "sidebar": {
        "playlistSidebarRenderer": {
            "items": [
                {
                    "playlistSidebarPrimaryInfoRenderer": {
                        "title": runs_text("Playlist Title"),
                        "thumbnailRenderer": {
                            "playlistVideoThumbnailRenderer": {
                                "thumbnail": {
                                    "thumbnails": [
                                        {
                                            "url": "https://i.ytimg.com/vi/plthumb/hq.jpg",
                                            "width": 480,
                                            "height": 360,
                                        }
                                    ]
                                }
                            }
                        },
                        "stats": [
                            runs_text("25 videos"),
                            text("1,234 views"),
                            text("Updated 2 days ago"),
                        ],
                        "description": text("Playlist description"),
                    }
                }
            ]
        }
    },
    "owner": {
        "videoOwnerRenderer": {
            "title": runs_text("Owner Channel"),
            "navigationEndpoint": channel_command(CHANNEL_B, "/@Owner"),
            "thumbnail": {
                "thumbnails": [{"url": "https://yt3.ggpht.com/owner=s48", "width": 48, "height": 48}]
            },
        }
    },
    "contents": {
        "twoColumnBrowseResultsRenderer": {
            "tabs": [
                {
                    "tabRenderer": {
                        "content": {
                            "sectionListRenderer": {
                                "contents": [
                                    {
                                        "itemSectionRenderer": {
                                            "contents": [
                                                make_lockup_video(
                                                    "plvideo0001", "Playlist Video One", published="1"
                                                ),
                                                make_lockup_video(
                                                    "plvideo0002", "Playlist Video Two", published="2"
                                                ),
                                                continuation_vm("PLAYLIST_PAGE_2"),
                                            ]
                                        }
                                    }
                                ]
                            }
                        }
                    }
                }
            ]
        }
    },
}

PLAYLIST_PAGE_2 = {
    "onResponseReceivedActions": [
        {
            "appendContinuationItemsAction": {
                "continuationItems": [
                    make_lockup_video("plvideo0003", "Playlist Video Three"),
                    make_lockup_video("plvideo0004", "Playlist Video Four"),
                    make_lockup_video("plvideo0005", "Playlist Video Five"),
                ]
            }
        }
    ]
}

PLAYER_OK = {
    "playabilityStatus": {"status": "OK"},
    "videoDetails": {
        "videoId": "dQw4w9WgXcQ",
        "title": "Player Video",
        "channelId": CHANNEL_E,
        "author": "Player Channel",
        "lengthSeconds": "212",
        "viewCount": "1500000000",
        "shortDescription": "Description here",
        "keywords": ["music", "pop"],
        "isLiveContent": False,
        "thumbnail": {
            "thumbnails": [
                {
                    "url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                    "width": 480,
                    "height": 360,
                }
            ]
        },
    },
    "microformat": {
        "playerMicroformatRenderer": {
            "title": text("Player Video"),
            "externalChannelId": CHANNEL_E,
            "ownerChannelName": "Player Channel",
            "lengthSeconds": "212",
            "viewCount": "1500000000",
            "likeCount": "15000000",
            "publishDate": "2009-10-25T00:00:00Z",
            "uploadDate": "2009-10-25T00:00:00Z",
            "category": "Music",
            "thumbnail": {
                "thumbnails": [
                    {
                        "url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
                        "width": 1280,
                        "height": 720,
                    }
                ]
            },
            "description": text("Micro description"),
        }
    },
}

PLAYER_LIVE = {
    "playabilityStatus": {"status": "OK"},
    "videoDetails": {
        "videoId": "live0000001",
        "title": "Live Stream",
        "channelId": CHANNEL_E,
        "author": "Live Channel",
        "lengthSeconds": "0",
        "viewCount": "5000",
        "isLiveContent": True,
    },
    "microformat": {
        "playerMicroformatRenderer": {
            "liveBroadcastDetails": {"isLiveNow": True, "startTimestamp": "2026-01-01T00:00:00Z"}
        }
    },
}

PLAYER_UNAVAILABLE = {"playabilityStatus": {"status": "ERROR", "reason": "Video unavailable"}}

SUGGEST_JSONP = (
    'window.google.ac.h(["lofi", [["lofi hip hop", 0], ["lofi girl", 0], ["lofi beats", 0]], {}])'
)

# --------------------------------------------------------------------------- Data API fixtures

_DATA_THUMBS = {
    "default": {"url": "https://i.ytimg.com/vi/dapivid0001/default.jpg", "width": 120, "height": 90},
    "high": {"url": "https://i.ytimg.com/vi/dapivid0001/hq.jpg", "width": 480, "height": 360},
}


def _data_video_resource(video_id: str, title: str, *, views: str = "12345", duration: str = "PT1H2M3S") -> dict:
    return {
        "kind": "youtube#video",
        "id": video_id,
        "snippet": {
            "title": title,
            "channelId": CHANNEL_A,
            "channelTitle": "Channel A",
            "publishedAt": "2024-01-15T12:30:00Z",
            "description": "full desc",
            "tags": ["alpha", "beta"],
            "liveBroadcastContent": "none",
            "thumbnails": _DATA_THUMBS,
        },
        "contentDetails": {"duration": duration},
        "statistics": {"viewCount": views, "likeCount": "678"},
    }


DATA_VIDEOS = {
    "dapivid0001": _data_video_resource("dapivid0001", "Data Video One"),
    "dapivid0002": _data_video_resource("dapivid0002", "Data Video Two", views="999", duration="PT4M"),
    "dapivid0003": _data_video_resource("dapivid0003", "Data Video Three", views="1", duration="PT1M"),
    "trendvid001": _data_video_resource("trendvid001", "Trending One", views="1000", duration="PT3M"),
    "trendvid002": _data_video_resource("trendvid002", "Trending Two", views="2000", duration="PT5M"),
    "trendvid003": _data_video_resource("trendvid003", "Trending Three", views="3000", duration="PT7M"),
}


def _data_search_item(kind: str, identifier: str, title: str) -> dict:
    snippet: Dict[str, Any] = {
        "title": title,
        "channelId": CHANNEL_A,
        "channelTitle": "Channel A",
        "publishedAt": "2024-01-15T12:30:00Z",
        "description": f"{title} description",
        "thumbnails": _DATA_THUMBS,
        "liveBroadcastContent": "none",
    }
    key = {"video": "videoId", "channel": "channelId", "playlist": "playlistId"}[kind]
    return {"kind": "youtube#searchResult", "id": {"kind": f"youtube#{kind}", key: identifier}, "snippet": snippet}


DATA_SEARCH_PAGE_1 = {
    "kind": "youtube#searchListResponse",
    "nextPageToken": "DATA_PAGE_2",
    "pageInfo": {"totalResults": 100, "resultsPerPage": 50},
    "items": [
        _data_search_item("video", "dapivid0001", "Data Video One"),
        _data_search_item("channel", CHANNEL_C, "Data Channel"),
        _data_search_item("playlist", "PLdataplaylist01", "Data Playlist"),
    ],
}

DATA_SEARCH_PAGE_2 = {
    "kind": "youtube#searchListResponse",
    "pageInfo": {"totalResults": 100, "resultsPerPage": 50},
    "items": [_data_search_item("video", "dapivid0002", "Data Video Two")],
}

DATA_CHANNEL_D = {
    "items": [
        {
            "kind": "youtube#channel",
            "id": CHANNEL_D,
            "snippet": {
                "title": "Lofi Girl",
                "description": "Calming beats",
                "customUrl": "@LofiGirl",
                "thumbnails": {
                    "default": {"url": "https://yt3.ggpht.com/d=s88", "width": 88, "height": 88},
                    "high": {"url": "https://yt3.ggpht.com/d=s800", "width": 800, "height": 800},
                },
            },
            "statistics": {
                "viewCount": "9999999999",
                "subscriberCount": "15800000",
                "hiddenSubscriberCount": False,
                "videoCount": "1234",
            },
            "contentDetails": {"relatedPlaylists": {"uploads": "UU" + "d" * 22}},
            "brandingSettings": {"channel": {"title": "Lofi Girl"}},
        }
    ]
}

DATA_CHANNEL_K = {
    "items": [
        {
            "kind": "youtube#channel",
            "id": CHANNEL_K,
            "snippet": {
                "title": "Custom Channel",
                "description": "Found via search",
                "thumbnails": {},
            },
            "statistics": {"subscriberCount": "10", "videoCount": "2"},
        }
    ]
}

DATA_CHANNEL_SEARCH = {
    "items": [
        _data_search_item("channel", CHANNEL_K, "Custom Channel"),
    ]
}

DATA_PLAYLIST = {
    "items": [
        {
            "kind": "youtube#playlist",
            "id": "PLdataplaylist01",
            "snippet": {
                "title": "Data Playlist",
                "channelId": CHANNEL_A,
                "channelTitle": "Channel A",
                "description": "pl desc",
                "publishedAt": "2024-02-01T00:00:00Z",
                "thumbnails": _DATA_THUMBS,
            },
            "contentDetails": {"itemCount": 3},
        }
    ]
}


def _playlist_item_resource(video_id: str, title: str, position: int) -> dict:
    return {
        "kind": "youtube#playlistItem",
        "snippet": {
            "title": title,
            "channelId": CHANNEL_A,
            "videoOwnerChannelId": CHANNEL_A,
            "videoOwnerChannelTitle": "Channel A",
            "publishedAt": "2024-03-01T00:00:00Z",
            "position": position,
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
            "thumbnails": _DATA_THUMBS,
        },
        "contentDetails": {"videoId": video_id, "videoPublishedAt": "2024-01-15T12:30:00Z"},
    }


DATA_PLAYLIST_ITEMS_PAGE_1 = {
    "nextPageToken": "DATA_PL_PAGE_2",
    "items": [
        _playlist_item_resource("dapivid0001", "Data Video One", 0),
        _playlist_item_resource("dapivid0002", "Data Video Two", 1),
    ],
}

DATA_PLAYLIST_ITEMS_PAGE_2 = {
    "items": [_playlist_item_resource("dapivid0003", "Data Video Three", 2)],
}

DATA_TRENDING_PAGE_1 = {
    "nextPageToken": "TREND_PAGE_2",
    "items": [DATA_VIDEOS["trendvid001"], DATA_VIDEOS["trendvid002"]],
}

DATA_TRENDING_PAGE_2 = {"items": [DATA_VIDEOS["trendvid003"]]}

_ERROR_API_KEY_DETAILS_ONLY = {
    "error": {
        "code": 400,
        "message": "API key not valid. Please pass a valid API key.",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "API_KEY_INVALID",
                "domain": "googleapis.com",
            }
        ],
    }
}

_ERROR_QUOTA = {
    "error": {
        "code": 403,
        "message": "The request cannot be completed because you have exceeded your quota.",
        "errors": [{"message": "quota", "domain": "youtube.quota", "reason": "quotaExceeded"}],
    }
}

_ERROR_RATE = {
    "error": {
        "code": 403,
        "message": "Rate limit exceeded",
        "errors": [{"message": "rate", "domain": "youtube", "reason": "rateLimitExceeded"}],
    }
}


def json_response(payload: Any, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload)


class FakeYouTube:
    """Routes fake HTTP requests to the fixtures above and records every request."""

    def __init__(self) -> None:
        self.requests: List[httpx.Request] = []
        self.player_ok = PLAYER_OK
        self.fail_next_with: List[Any] = []
        self.oembed_status = 200
        self.handle_ok = {"@LofiGirl"}  # GET /@handle pages that resolve to CHANNEL_D

        # Innertube continuation responses keyed by token.
        self.search_continuations = {
            "SEARCH_PAGE_2": SEARCH_PAGE_2,
            "SEARCH_PAGE_3": SEARCH_PAGE_3,
        }
        self.browse_continuations: Dict[str, dict] = {
            "CHVIDEOS_P2": CHANNEL_VIDEOS_PAGE_2,
            "CHSHORTS_P2": CHANNEL_SHORTS_PAGE_2,
            "CHPLAYLISTS_P2": CHANNEL_PLAYLISTS_PAGE_2,
            "PLAYLIST_PAGE_2": PLAYLIST_PAGE_2,
        }
        self.next_continuations = {"RELATED_PAGE_2": RELATED_PAGE_2}
        self.channel_browses: Dict[str, dict] = {
            CHANNEL_D: CHANNEL_BROWSE_D,
            CHANNEL_C: CHANNEL_BROWSE_C,
            CHANNEL_A: CHANNEL_BROWSE_A,
        }
        self.channel_tabs = {
            CHANNEL_TAB_PARAMS["videos"]: CHANNEL_VIDEOS_PAGE_1,
            CHANNEL_TAB_PARAMS["shorts"]: CHANNEL_SHORTS_PAGE_1,
            CHANNEL_TAB_PARAMS["playlists"]: CHANNEL_PLAYLISTS_PAGE_1,
        }
        self.playlist_browses = {"VLPLtestplaylist001": PLAYLIST_PAGE_1}
        self.search_response = SEARCH_PAGE_1
        self.channel_search_response = SEARCH_CHANNELS

    # ------------------------------------------------------------------ transport

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_next_with:
            outcome = self.fail_next_with.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        host = request.url.host
        path = request.url.path

        if host == "www.googleapis.com":
            return self._data_api(request)
        if host == "suggestqueries-clients6.youtube.com":
            return httpx.Response(200, text=SUGGEST_JSONP)
        if host == "www.youtube.com" and path.startswith("/youtubei/v1/"):
            return self._innertube(request, path.rsplit("/", 1)[-1])
        if host == "www.youtube.com" and path == "/oembed":
            if self.oembed_status == 200:
                return json_response(
                    {
                        "title": "oEmbed Title",
                        "author_name": "oEmbed Author",
                        "thumbnail_url": "https://i.ytimg.com/vi/oembed00001/hqdefault.jpg",
                    }
                )
            return httpx.Response(self.oembed_status, text="not found")
        if host == "www.youtube.com" and path.startswith("/@"):
            if path.lstrip("/") in self.handle_ok:
                return httpx.Response(
                    200,
                    text=(
                        '<html><head><link rel="canonical" '
                        f'href="https://www.youtube.com/channel/{CHANNEL_D}"></head></html>'
                    ),
                )
            return httpx.Response(404, text="not found")
        return httpx.Response(404, text=f"unhandled request: {request.method} {request.url}")

    # ------------------------------------------------------------------ Innertube

    def _body(self, request: httpx.Request) -> dict:
        return json.loads(request.content.decode("utf-8")) if request.content else {}

    def _innertube(self, request: httpx.Request, endpoint: str) -> httpx.Response:
        body = self._body(request)
        if endpoint == "search":
            if "continuation" in body:
                return json_response(self.search_continuations[body["continuation"]])
            if body.get("params") == encode_search_params(type="channel"):
                return json_response(self.channel_search_response)
            return json_response(self.search_response)
        if endpoint == "player":
            video_id = body.get("videoId")
            if video_id == "live0000001":
                return json_response(PLAYER_LIVE)
            if video_id in ("gone0000001", "oembed00001"):
                return json_response(PLAYER_UNAVAILABLE)
            return json_response(self.player_ok)
        if endpoint == "next":
            if "continuation" in body:
                return json_response(self.next_continuations[body["continuation"]])
            return json_response(RELATED_PAGE_1)
        if endpoint == "browse":
            if "continuation" in body:
                token = body["continuation"]
                if token in self.browse_continuations:
                    return json_response(self.browse_continuations[token])
                return httpx.Response(400, text="bad continuation")
            browse_id = body.get("browseId")
            params = body.get("params")
            if params in self.channel_tabs:
                return json_response(self.channel_tabs[params])
            if browse_id in self.channel_browses:
                return json_response(self.channel_browses[browse_id])
            if browse_id in self.playlist_browses:
                return json_response(self.playlist_browses[browse_id])
            if browse_id == "VLPLemptyplaylist1":
                return json_response({})
            return httpx.Response(404, text="unknown browseId")
        return httpx.Response(404, text=f"unknown endpoint {endpoint}")

    # ------------------------------------------------------------------ Data API

    def _data_api(self, request: httpx.Request) -> httpx.Response:
        key = request.url.params.get("key")
        if key == "BADKEY":
            return json_response(_ERROR_API_KEY_DETAILS_ONLY, 400)
        if key == "QUOTAKEY":
            return json_response(_ERROR_QUOTA, 403)
        if key == "RATEKEY":
            return json_response(_ERROR_RATE, 403)
        if key == "SERVERKEY":
            return httpx.Response(500, text="server error")

        endpoint = request.url.path.rsplit("/", 1)[-1]
        params = request.url.params

        if endpoint == "search":
            if params.get("type") == "channel" and params.get("q") in (
                "Lofi Girl",
                "customname",
                "OldUser",
            ):
                return json_response(DATA_CHANNEL_SEARCH)
            if params.get("pageToken") == "DATA_PAGE_2":
                return json_response(DATA_SEARCH_PAGE_2)
            return json_response(DATA_SEARCH_PAGE_1)

        if endpoint == "videos":
            if params.get("chart") == "mostPopular":
                if params.get("pageToken") == "TREND_PAGE_2":
                    return json_response(DATA_TRENDING_PAGE_2)
                return json_response(DATA_TRENDING_PAGE_1)
            ids = (params.get("id") or "").split(",")
            return json_response({"items": [DATA_VIDEOS[i] for i in ids if i in DATA_VIDEOS]})

        if endpoint == "channels":
            if params.get("id") == CHANNEL_K or params.get("forHandle") == "CustomHandle":
                return json_response(DATA_CHANNEL_K)
            if params.get("id") == CHANNEL_D or params.get("forHandle") == "LofiGirl":
                return json_response(DATA_CHANNEL_D)
            return json_response({"items": []})

        if endpoint == "playlists":
            if params.get("id") == "PLdataplaylist01":
                return json_response(DATA_PLAYLIST)
            return json_response({"items": []})

        if endpoint == "playlistItems":
            if params.get("pageToken") == "DATA_PL_PAGE_2":
                return json_response(DATA_PLAYLIST_ITEMS_PAGE_2)
            return json_response(DATA_PLAYLIST_ITEMS_PAGE_1)

        return httpx.Response(404, text=f"unknown Data API endpoint {endpoint}")


@pytest.fixture
def fake() -> FakeYouTube:
    return FakeYouTube()


@pytest.fixture
def make_sync_client(fake):
    """Return a factory that builds a sync ``httpx.Client`` wired to the fake transport."""

    def factory() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(fake.handler))

    return factory
