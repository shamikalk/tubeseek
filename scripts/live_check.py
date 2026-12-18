#!/usr/bin/env python3
#This file generate  by AI
"""Live self-check for tubeseek against the real (keyless) YouTube.

Runs every public feature end-to-end through both the sync and async clients:

* helpers (id / playlist / channel parsing, counts, durations)
* suggestions
* search: groups, filters, variants, auto-pagination, manuals pagination
* videos: full metadata by id / URL, watch-page fallback, related videos
* channels: lookup by handle/id, tabs (videos, shorts, playlists)
* playlists: metadata + videos + pagination
* async client: search, video, related, channel, playlist, concurrency
* error handling and removed API-key options

Usage (from the repository root)::

    python scripts/live_check.py            # concise PASS/FAIL/SKIP output
    python scripts/live_check.py --verbose  # also show tracebacks on failures

Exit code is 0 when no check fails (skips are allowed), 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx  # noqa: E402

from tubeseek import (  # noqa: E402
    AsyncTubeSeek,
    Channel,
    InvalidInputError,
    NotFoundError,
    Page,
    Playlist,
    SearchResults,
    TubeSeek,
    Video,
    VideoUnavailableError,
    extract_playlist_id,
    extract_video_id,
    format_duration,
    parse_channel_ref,
    parse_count,
    parse_duration,
)
from tubeseek.client import WATCH_PAGE_USER_AGENT, WATCH_URL  # noqa: E402
from tubeseek.parsing import parse_watch_page  # noqa: E402

VIDEO_ID = "QHGrpDSp-1Y"
SECOND_VIDEO_ID = "dQw4w9WgXcQ"
HANDLE = "@LofiGirl"
FALLBACK_PLAYLIST_ID = "PLD4WCKZfeUfs"
TIMEOUT = 25.0


class SkipCheck(Exception):
    """Raised by a check when live YouTube does not expose the data to test."""


def require(condition: Any, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def describe_video(video: Video) -> str:
    parts = [
        f"id={video.id}",
        f"title={video.title[:48]!r}",
        f"duration={video.timestamp}",
        f"views={video.views}",
        f"channel={video.channel_title!r}",
    ]
    if video.like_count is not None:
        parts.append(f"likes={video.like_count}")
    if video.comment_count is not None:
        parts.append(f"comments={video.comment_count}")
    if video.category:
        parts.append(f"category={video.category!r}")
    if video.captions:
        parts.append(f"captions={len(video.captions)}")
    return " ".join(parts)


class LiveChecks:
    def __init__(self, verbose: bool = False) -> None:
        self.verbose = verbose
        self.results: List[Tuple[str, str, str]] = []
        self.state: Dict[str, Any] = {}
        self.yt = TubeSeek(
            language="en", region="US", timeout=TIMEOUT, max_retries=2, retry_backoff=0.5
        )

    # ------------------------------------------------------------------ harness

    def record(self, name: str, status: str, detail: str = "") -> None:
        self.results.append((name, status, detail))
        suffix = f"  ({detail})" if detail else ""
        print(f"[{status:4}] {name}{suffix}", flush=True)

    def check(self, name: str, fn: Callable[[], Optional[str]]) -> None:
        started = time.perf_counter()
        try:
            detail = fn() or ""
        except SkipCheck as exc:
            self.record(name, "SKIP", str(exc))
        except Exception as exc:  # noqa: BLE001 - intentionally report every failure
            elapsed = time.perf_counter() - started
            self.record(name, "FAIL", f"{type(exc).__name__}: {exc} [{elapsed:.1f}s]")
            if self.verbose:
                traceback.print_exc()
        else:
            elapsed = time.perf_counter() - started
            self.record(name, "PASS", f"{detail} [{elapsed:.1f}s]" if detail else f"[{elapsed:.1f}s]")

    # ------------------------------------------------------------------ checks

    def checks(self) -> List[Tuple[str, Callable[[], Optional[str]]]]:
        return [
            ("helpers: id / playlist / channel / counts / duration", self.check_helpers),
            ("suggestions", self.check_suggest),
            ("search: basic + grouped results", self.check_search_groups),
            ("search: next_page() pagination", self.check_search_next_page),
            ("search: filters, limit and include_shorts", self.check_search_filters),
            ("search: variants (videos / channels / playlists)", self.check_search_variants),
            ("video: full metadata by id", self.check_video_metadata),
            ("video: accepts URLs + second video", self.check_video_urls),
            ("video: watch-page parser (live HTML)", self.check_watch_page_parser),
            ("video: related videos + pagination", self.check_related),
            ("channel: lookup by @handle", self.check_channel),
            ("channel: tabs (videos / shorts / playlists)", self.check_channel_tabs),
            ("playlist: metadata + videos + pagination", self.check_playlist),
            ("errors: invalid input, missing video, removed API key", self.check_errors),
            ("async: search / suggest / pagination", self.check_async_search),
            ("async: video / related / channel / playlist", self.check_async_entities),
            ("async: concurrent requests with asyncio.gather", self.check_async_gather),
            ("async: error handling", self.check_async_errors),
        ]

    # ------------------------------------------------------------------ helpers

    def check_helpers(self) -> str:
        require(extract_video_id("QHGrpDSp-1Y") == "QHGrpDSp-1Y", "plain video id")
        require(
            extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10")
            == "dQw4w9WgXcQ",
            "watch URL",
        )
        require(extract_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ", "short URL")
        require(
            extract_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ",
            "shorts URL",
        )
        require(
            extract_playlist_id("https://www.youtube.com/playlist?list=PLD4WCKZfeUfs")
            == "PLD4WCKZfeUfs",
            "playlist URL",
        )
        require(extract_playlist_id("PLD4WCKZfeUfs") == "PLD4WCKZfeUfs", "playlist id")
        require(
            parse_channel_ref("@LofiGirl") == ("handle", "@LofiGirl"), "channel handle"
        )
        require(
            parse_channel_ref("https://www.youtube.com/channel/UC" + "a" * 22)
            == ("id", "UC" + "a" * 22),
            "channel URL",
        )
        require(parse_count("1.2M views") == 1_200_000, "parse_count")
        require(parse_duration("1:02:03") == 3723, "parse_duration")
        require(format_duration(3723) == "1:02:03", "format_duration")
        return "all helper round-trips ok"

    def check_suggest(self) -> Optional[str]:
        suggestions = self.yt.suggest("lofi")
        require(isinstance(suggestions, list), "suggestions must be a list")
        require(len(suggestions) > 0, "suggestions list is empty")
        require(all(isinstance(item, str) and item for item in suggestions), "non-string suggestion")
        require(
            any("lofi" in item.lower() for item in suggestions),
            "no suggestion mentions the query",
        )
        return f"{len(suggestions)} suggestions, first={suggestions[0]!r}"

    # ------------------------------------------------------------------ search

    def check_search_groups(self) -> str:
        results = self.yt.search("lofi hip hop")
        require(isinstance(results, SearchResults), "expected SearchResults")
        require(len(results) > 0, "search returned no results")
        items = list(results)
        require(results.all == items, "results.all should equal list(results)")
        require(results.accounts == results.channels, "results.accounts alias broken")
        require(results.lists == results.playlists, "results.lists alias broken")

        videos = [item for item in items if isinstance(item, Video) and not item.is_short]
        shorts = [item for item in items if isinstance(item, Video) and item.is_short]
        channels = [item for item in items if isinstance(item, Channel)]
        playlists = [item for item in items if isinstance(item, Playlist)]
        live = [v for v in videos if v.is_live or v.is_upcoming]
        require(results.videos == videos, "results.videos grouping mismatch")
        require(results.shorts == shorts, "results.shorts grouping mismatch")
        require(results.channels == channels, "results.channels grouping mismatch")
        require(results.playlists == playlists, "results.playlists grouping mismatch")
        require(results.live == live, "results.live grouping mismatch")

        for video in results.videos:
            require(bool(video.id) and len(video.id) == 11, f"bad video id {video.id!r}")
            require(bool(video.title), "video without title")
            require(video.url == f"https://www.youtube.com/watch?v={video.id}", "video.url")
            require(video.video_id == video.id, "video.video_id alias")
            if video.duration is not None:
                require(video.duration > 0, f"video {video.id} reported non-positive duration")
                require(video.seconds == video.duration, "video.seconds alias")
                require(video.timestamp == format_duration(video.duration), "video.timestamp")
            if video.is_live and video.duration == 0:
                raise AssertionError("live stream duration should be None, not 0")

        results_data = results.to_dict()
        require(
            set(results_data) == {"items", "estimated", "has_more"},
            "SearchResults.to_dict() keys mismatch",
        )
        require(len(results_data["items"]) == len(results), "SearchResults.to_dict() items mismatch")
        for channel in results.channels:
            require(bool(channel.title), "channel without title")
            require(channel.name == channel.title, "channel.name alias")
        for playlist in results.playlists:
            require(bool(playlist.title), "playlist without title")
            require(playlist.list_id == playlist.id, "playlist.list_id alias")

        self.state["search"] = results
        if results.playlists:
            self.state["playlist_id"] = results.playlists[0].id
        if results.channels:
            self.state.setdefault("channel_id", results.channels[0].id)

        return (
            f"{len(items)} items: {len(results.videos)} videos, {len(results.live)} live, "
            f"{len(results.shorts)} shorts, {len(results.channels)} channels, "
            f"{len(results.playlists)} playlists; has_more={results.has_more}"
        )

    def check_search_next_page(self) -> Optional[str]:
        results = self.state.get("search") or self.yt.search("lofi hip hop")
        if not results.has_more:
            raise SkipCheck("YouTube returned a single page without a continuation")
        second = results.next_page()
        require(second is not None, "has_more was True but next_page() returned None")
        require(isinstance(second, SearchResults), "next_page() must return SearchResults")
        require(len(second) > 0, "second page is empty")
        require(second is not results, "next_page() returned the same page")
        first_keys = {(type(item).__name__, getattr(item, "id", None)) for item in results}
        second_keys = {(type(item).__name__, getattr(item, "id", None)) for item in second}
        overlap = first_keys & second_keys
        require(len(overlap) < len(second_keys), "second page repeats the first page entirely")
        return f"{len(results)} -> {len(second)} items, has_more={second.has_more}"

    def check_search_filters(self) -> str:
        filtered = self.yt.search(
            "python tutorial",
            type="video",
            sort="views",
            date="year",
            duration="long",
            features=["hd"],
            limit=5,
        )
        require(isinstance(filtered, SearchResults), "expected SearchResults")
        require(len(filtered) > 0, "filtered search returned nothing")
        require(len(filtered) <= 5, f"limit=5 returned {len(filtered)} items")
        require(
            all(isinstance(item, Video) and not item.is_short for item in filtered.items),
            "type='video' returned non-videos",
        )
        for video in filtered.videos:
            require(video.duration is None or video.duration >= 1200, "duration='long' mismatch")
        long_count = len(filtered)

        limited = self.yt.search("lofi hip hop", limit=3)
        require(len(limited) == 3, f"limit=3 returned {len(limited)} items")

        no_shorts = self.yt.search("music shorts", include_shorts=False)
        require(all(not item.is_short for item in no_shorts if isinstance(item, Video)), "shorts leaked")

        with_shorts = self.yt.search("shorts", type="video", limit=10)
        require(isinstance(with_shorts, SearchResults), "type='video' should still return results")

        return (
            f"filtered long videos={long_count}, limit=3 ok, "
            f"include_shorts=False ok (shorts present when True: {len(with_shorts.shorts)})"
        )

    def check_search_variants(self) -> str:
        videos = self.yt.search_videos("lofi hip hop", limit=5)
        require(len(videos) > 0 and len(videos) <= 5, "search_videos count")
        require(
            all(isinstance(item, Video) and not item.is_short for item in videos.items),
            "search_videos returned non-video items",
        )

        channels = self.yt.search_channels("lofi", limit=5)
        require(len(channels) > 0 and len(channels) <= 5, "search_channels count")
        require(
            all(isinstance(item, Channel) for item in channels.items),
            "search_channels returned non-channels",
        )
        self.state.setdefault("channel_search_id", channels.channels[0].id)

        playlists = self.yt.search_playlists("lofi hip hop", limit=5)
        require(len(playlists) > 0 and len(playlists) <= 5, "search_playlists count")
        require(
            all(isinstance(item, Playlist) for item in playlists.items),
            "search_playlists returned non-playlists",
        )
        if playlists.playlists:
            self.state["playlist_id"] = playlists.playlists[0].id

        return (
            f"videos={len(videos)}, channels={len(channels)}, "
            f"playlists={len(playlists)} (ids preserved)"
        )

    # ------------------------------------------------------------------ video

    def check_video_metadata(self) -> str:
        video = self.yt.video(VIDEO_ID)
        require(isinstance(video, Video), "expected Video")
        require(video.id == VIDEO_ID, f"video id mismatch: {video.id!r}")
        require(video.video_id == VIDEO_ID, "video_id alias mismatch")
        require(isinstance(video.title, str) and len(video.title) > 0, "missing title")
        require(isinstance(video.duration, int) and video.duration > 0, "missing duration")
        require(video.seconds == video.duration, "seconds alias mismatch")
        require(video.timestamp == format_duration(video.duration), "timestamp mismatch")
        require(isinstance(video.views, int) and video.views > 0, "missing view count")
        require(video.views_text is not None, "missing views_text")
        require(video.channel is not None, "missing channel")
        require(bool(video.channel.title), "missing channel title")
        require(video.channel_title == video.channel.title, "channel_title property")
        require(video.author is video.channel, "author alias")
        require(video.url == f"https://www.youtube.com/watch?v={VIDEO_ID}", "watch url")
        require(video.short_url == f"https://youtu.be/{VIDEO_ID}", "short url")
        require(video.embed_url == f"https://www.youtube.com/embed/{VIDEO_ID}", "embed url")
        require(
            isinstance(video.image, str) and video.image.startswith("http"),
            "missing image/thumbnail URL",
        )
        require(video.thumbnail is not None, "missing thumbnail object")
        require(isinstance(video.description, str) and len(video.description) > 0, "missing description")
        require(isinstance(video.keywords, list), "keywords must be a list")
        require(isinstance(video.badges, list), "badges must be a list")
        require(isinstance(video.available_countries, list), "available_countries must be a list")
        require(isinstance(video.captions, list), "captions must be a list")
        require(video.ago == video.published_text, "ago alias mismatch")
        require(video.upload_date == video.published_at, "upload_date alias mismatch")
        require(video.likes == video.like_count, "likes alias mismatch")
        require(
            video.like_count is None or isinstance(video.like_count, int),
            "like_count must be int or None",
        )
        require(
            video.comment_count is None or isinstance(video.comment_count, int),
            "comment_count must be int or None",
        )
        if video.category:
            require(video.genre == video.category.lower(), "genre alias mismatch")
        require(
            video.published_at is not None or video.published_text is not None,
            "missing published date",
        )
        exported = video.to_dict()
        require("raw" not in exported, "Video.to_dict() leaked raw")
        require(not any(k.startswith("_") for k in exported), "Video.to_dict() leaked private keys")
        for key in (
            "url",
            "short_url",
            "embed_url",
            "shorts_url",
            "video_id",
            "seconds",
            "timestamp",
            "duration_text",
            "channel_id",
            "channel_title",
            "channel_url",
            "thumbnail_url",
            "comment_count",
            "like_count",
            "likes",
            "genre",
            "ago",
            "image",
            "author",
        ):
            require(key in exported, f"Video.to_dict() missing computed/None key {key!r}")
        require(exported["url"] == video.url, "Video.to_dict() url mismatch")
        require(exported["like_count"] == video.like_count, "Video.to_dict() like_count mismatch")
        compact = video.to_dict(exclude_none=True)
        require(all(value is not None for value in compact.values()), "exclude_none left None")
        self.state["video"] = video
        return describe_video(video)

    def check_video_urls(self) -> str:
        first = self.yt.video(f"https://youtu.be/{VIDEO_ID}")
        require(first.id == VIDEO_ID and bool(first.title), "youtu.be URL lookup failed")
        watch_url = self.yt.video(f"https://www.youtube.com/watch?v={SECOND_VIDEO_ID}&t=1s")
        require(watch_url.id == SECOND_VIDEO_ID, "watch URL lookup failed")
        require(bool(watch_url.title), "second video missing title")
        require(
            watch_url.duration is None or watch_url.duration > 0,
            "second video duration invalid",
        )
        second = self.yt.video(SECOND_VIDEO_ID)
        require(bool(second.title), "second video by id missing title")
        require(second.channel is not None and bool(second.channel.title), "second video channel")
        require(second.views is None or second.views > 0, "second video views")
        self.state["second_video"] = second
        return f"{VIDEO_ID} via youtu.be ok; {SECOND_VIDEO_ID}: {describe_video(second)}"

    def check_watch_page_parser(self) -> str:
        response = httpx.get(
            WATCH_URL,
            params={"v": VIDEO_ID, "hl": "en", "gl": "US"},
            headers={
                "User-Agent": WATCH_PAGE_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
            follow_redirects=True,
            timeout=TIMEOUT,
        )
        require(response.status_code == 200, f"watch page HTTP {response.status_code}")
        require(len(response.text) > 10_000, "watch page HTML unexpectedly small")
        video = parse_watch_page(response.text, VIDEO_ID)
        require(video is not None, "parse_watch_page returned None")
        require(video.id == VIDEO_ID, "watch page parsed wrong id")
        require(bool(video.title), "watch page parsed no title")
        require(video.channel is not None and bool(video.channel.title), "watch page no channel")
        require(
            isinstance(video.duration, int) and video.duration > 0,
            "watch page parsed no duration",
        )
        require(isinstance(video.views, int) and video.views > 0, "watch page parsed no views")
        require(bool(video.description), "watch page parsed no description")
        direct = self.state.get("video")
        if direct is not None:
            require(
                video.title == direct.title,
                "watch page title differs from video(id) title",
            )
        return (
            f"HTML={len(response.text):,} bytes -> {describe_video(video)} "
            f"(handle={video.channel.handle})"
        )

    def check_related(self) -> Optional[str]:
        page = self.yt.related(VIDEO_ID)
        require(isinstance(page, Page), "related must return a Page")
        require(len(page) > 0, "related returned no videos")
        for video in page:
            require(isinstance(video, Video), "related page contains non-video")
            require(bool(video.id) and len(video.id) == 11, f"bad related id {video.id!r}")
            require(bool(video.title), "related video missing title")
            require(video.url.endswith(video.id), "related video URL mismatch")
            require(not video.is_short, "include_shorts=False leaked a short")
        if page.has_more:
            following = page.next_page()
            require(following is not None and isinstance(following, Page), "related next_page")
            require(len(following) > 0, "related second page empty")
            return f"{len(page)} -> {len(following)} related videos"
        limited = self.yt.related(VIDEO_ID, limit=3)
        require(len(limited) <= 3, "related limit not respected")
        return f"{len(page)} related videos (single page); limit=3 ok"

    # ------------------------------------------------------------------ channel

    def check_channel(self) -> str:
        channel = self.yt.channel(HANDLE)
        require(isinstance(channel, Channel), "expected Channel")
        require(bool(channel.title), "channel missing title")
        require(bool(channel.id) and channel.id.startswith("UC"), "channel missing UC id")
        require(channel.name == channel.title, "channel.name alias")
        require(channel.handle is None or channel.handle.startswith("@"), "channel handle format")
        require(channel.url == f"https://www.youtube.com/channel/{channel.id}", "channel.url")
        require(
            channel.thumbnail_url is None or channel.thumbnail_url.startswith("http"),
            "channel thumbnail URL",
        )
        require(
            channel.subscribers is None or channel.subscribers > 0,
            "channel subscriber count invalid",
        )
        seen_urls = set()
        for link in channel.links:
            require(bool(link.title), "channel link missing title")
            require(bool(link.url), "channel link missing url")
            key = link.url.lower().replace("https://www.", "https://").replace("http://www.", "https://")
            key = key.replace("https://", "http://").rstrip("/")
            require(key not in seen_urls, f"duplicate channel link URL: {link.url}")
            seen_urls.add(key)
        channel_data = channel.to_dict()
        require("raw" not in channel_data, "Channel.to_dict() leaked raw")
        for key in ("name", "url", "handle_url", "thumbnail_url", "links", "video_count"):
            require(key in channel_data, f"Channel.to_dict() missing {key!r}")
        require(channel_data["url"] == channel.url, "Channel.to_dict() url mismatch")
        self.state["channel_id"] = channel.id

        by_id = self.yt.channel(channel.id)
        require(by_id.id == channel.id and by_id.title == channel.title, "channel(id) mismatch")
        return (
            f"id={channel.id} title={channel.title!r} "
            f"subscribers={channel.subscribers} videos={channel.video_count} links={len(channel.links)}"
        )

    def check_channel_tabs(self) -> str:
        channel_id = self.state.get("channel_id")
        if not channel_id:
            channel_id = self.yt.channel(HANDLE).id
            self.state["channel_id"] = channel_id

        videos = self.yt.channel_videos(channel_id, limit=5)
        require(isinstance(videos, Page), "channel_videos must return Page")
        require(0 < len(videos) <= 5, f"channel_videos(limit=5) returned {len(videos)}")
        require(all(isinstance(item, Video) for item in videos), "channel videos not Video")

        by_handle = self.yt.channel_videos(HANDLE, limit=3)
        require(0 < len(by_handle) <= 3, "channel_videos by handle count")

        shorts = self.yt.channel_shorts(channel_id, limit=5)
        require(isinstance(shorts, Page), "channel_shorts must return Page")
        require(len(shorts) <= 5, "channel_shorts limit not respected")
        require(all(isinstance(item, Video) for item in shorts), "channel shorts not Video")

        playlists = self.yt.channel_playlists(channel_id, limit=5)
        require(isinstance(playlists, Page), "channel_playlists must return Page")
        require(0 < len(playlists) <= 5, f"channel_playlists(limit=5) returned {len(playlists)}")
        require(all(isinstance(item, Playlist) for item in playlists), "channel playlists not Playlist")
        playlist_items = [item for item in playlists if isinstance(item, Playlist)]
        if playlist_items and not self.state.get("playlist_id"):
            self.state["playlist_id"] = playlist_items[0].id

        return (
            f"videos={len(videos)}, by_handle={len(by_handle)}, "
            f"shorts={len(shorts)}, playlists={len(playlists)}"
        )

    # ------------------------------------------------------------------ playlist

    def check_playlist(self) -> str:
        candidates: List[str] = []
        for candidate in (self.state.get("playlist_id"), FALLBACK_PLAYLIST_ID):
            if candidate and candidate not in candidates:
                candidates.append(candidate)
        if not candidates:
            raise SkipCheck("no playlist id discovered from search")

        playlist: Optional[Playlist] = None
        errors: List[str] = []
        for playlist_id in candidates:
            try:
                playlist = self.yt.playlist(playlist_id, limit=10)
                break
            except NotFoundError as exc:
                errors.append(f"{playlist_id}: {exc}")
        if playlist is None:
            raise SkipCheck("no accessible playlist found: " + "; ".join(errors))

        require(bool(playlist.id), "playlist id missing")
        require(bool(playlist.title), "playlist title missing")
        require(playlist.list_id == playlist.id, "playlist.list_id alias")
        require(playlist.url == f"https://www.youtube.com/playlist?list={playlist.id}", "playlist.url")
        require(len(playlist.videos) > 0, "playlist has no videos")
        require(len(playlist.videos) <= 10, "playlist limit=10 not respected")
        require(playlist.size >= len(playlist.videos), "playlist.size smaller than loaded videos")
        playlist_id = playlist.id
        for index, video in enumerate(playlist.videos):
            require(isinstance(video, Video), "playlist contains non-video")
            require(bool(video.id) and bool(video.title), "playlist video missing id/title")
            require(video.url.endswith(video.id), "playlist video URL mismatch")
            if video.index is not None:
                require(video.index == index, f"playlist index {video.index} != {index}")

        # Watch the next page if YouTube exposed a continuation or leftover videos.
        page_info = "single page"
        if playlist.has_more:
            following = playlist.next_page()
            require(following is not None, "has_more True but next_page() returned None")
            require(len(following.videos) > 0, "playlist next page has no videos")
            first_index = following.videos[0].index
            if first_index is not None:
                require(
                    first_index >= len(playlist.videos),
                    "playlist continuation indexes went backwards",
                )
                indexes = [v.index for v in following.videos if v.index is not None]
                require(indexes == sorted(set(indexes)), "playlist continuation indexes not increasing")
            page_info = f"next page -> {len(following.videos)} more videos (first index={first_index})"

        exported = playlist.to_dict()
        require("continuation" not in exported, "Playlist.to_dict() leaked continuation")
        for key in ("url", "list_id", "size", "has_more", "thumbnail_url", "videos"):
            require(key in exported, f"Playlist.to_dict() missing {key!r}")

        # limit=1 + next_page() must not skip the second video of the fetched page.
        trimmed = self.yt.playlist(playlist_id, limit=1)
        require(len(trimmed.videos) <= 1, "playlist limit=1 not respected")
        if trimmed.videos and trimmed.has_more:
            leftover = trimmed.next_page()
            require(leftover is not None and len(leftover.videos) > 0, "trimmed playlist next_page")
            first_seen = trimmed.videos[0].index
            next_seen = leftover.videos[0].index
            if first_seen is not None and next_seen is not None:
                require(
                    next_seen == first_seen + len(trimmed.videos),
                    f"playlist limit=1 skipped videos: {first_seen} -> {next_seen}",
                )
            page_info += f"; limit=1 next index={next_seen}"

        by_url = self.yt.playlist(f"https://www.youtube.com/playlist?list={playlist_id}", limit=3)
        require(by_url.id == playlist_id and len(by_url.videos) <= 3, "playlist URL/limit lookup failed")
        self.state["playlist_id"] = playlist_id

        return (
            f"id={playlist_id} title={playlist.title[:48]!r} size={playlist.size} "
            f"loaded={len(playlist.videos)} ({page_info}); URL lookup limit=3 ok"
        )

    # ------------------------------------------------------------------ errors

    def check_errors(self) -> str:
        def expect(exc_type: Any, fn: Callable[[], Any]) -> None:
            try:
                fn()
            except exc_type:
                return
            raise AssertionError(f"expected {exc_type} but no matching error was raised")

        expect(InvalidInputError, lambda: self.yt.video("not a video id"))
        expect(InvalidInputError, lambda: self.yt.search("   "))
        expect(InvalidInputError, lambda: self.yt.search("x", limit=-1))
        expect(InvalidInputError, lambda: self.yt.playlist("not a playlist!"))
        expect(InvalidInputError, lambda: self.yt.channel(""))
        expect(NotFoundError, lambda: self.yt.channel("@this-handle-does-not-exist-xyz-123"))
        expect(
            NotFoundError,
            lambda: self.yt.channel("this-channel-should-not-exist-xyz-123"),
        )

        missing_id = "zzzzzzzzzzz"
        try:
            self.yt.video(missing_id)
        except (VideoUnavailableError, NotFoundError):
            pass
        else:
            raise AssertionError("missing video should raise VideoUnavailableError/NotFoundError")

        expect(TypeError, lambda: TubeSeek(api_key="KEY"))
        expect(TypeError, lambda: TubeSeek(backend="dataapi"))
        require(not hasattr(self.yt, "api_key"), "TubeSeek still exposes api_key")
        require(not hasattr(self.yt, "backend"), "TubeSeek still exposes backend")
        require(not hasattr(self.yt, "trending"), "TubeSeek still exposes trending()")
        return "validation, missing video, and removed API-key options behave as expected"

    # ------------------------------------------------------------------ async

    def check_async_search(self) -> str:
        async def main() -> str:
            async with AsyncTubeSeek(
                language="en", region="US", timeout=TIMEOUT, max_retries=2, retry_backoff=0.5
            ) as yt:
                suggestions = await yt.suggest("lofi")
                require(isinstance(suggestions, list) and suggestions, "async suggest")

                limited = await yt.search("lofi hip hop", limit=5)
                require(isinstance(limited, SearchResults), "async search type")
                require(len(limited) == 5, f"async search limit=5 returned {len(limited)}")
                require(limited.accounts == limited.channels, "async groups alias accounts")
                require(limited.lists == limited.playlists, "async groups alias lists")

                page = await yt.search("lofi hip hop")
                require(len(page) > 0, "async search empty")
                collected = await page.collect(limit=15)
                require(0 < len(collected) <= 15, "async collect(limit=15)")
                if page.has_more:
                    second = await page.next_page()
                    require(second is not None, "async next_page() returned None")
                    require(len(second) > 0, "async second page empty")
                    more = f"next page {len(second)} items"
                else:
                    more = "no continuation"
                return (
                    f"suggestions={len(suggestions)}, limit=5 ok, collect(15)={len(collected)}, {more}"
                )

        return asyncio.run(main())

    def check_async_entities(self) -> str:
        async def main() -> str:
            async with AsyncTubeSeek(
                language="en", region="US", timeout=TIMEOUT, max_retries=2, retry_backoff=0.5
            ) as yt:
                video = await yt.video(VIDEO_ID)
                require(isinstance(video, Video) and video.id == VIDEO_ID, "async video id")
                require(bool(video.title), "async video title")
                require(
                    isinstance(video.duration, int) and video.duration > 0,
                    "async video duration",
                )
                require(isinstance(video.views, int) and video.views > 0, "async video views")
                require(bool(video.description), "async video description")
                require(video.channel is not None and bool(video.channel.title), "async video channel")

                related = await yt.related(VIDEO_ID, limit=3)
                require(isinstance(related, Page), "async related type")
                require(0 < len(related) <= 3, f"async related(limit=3) returned {len(related)}")
                require(all(isinstance(item, Video) for item in related), "async related items")

                channel_id = self.state.get("channel_id") or (await yt.channel(HANDLE)).id
                channel = await yt.channel(channel_id)
                require(isinstance(channel, Channel) and channel.id == channel_id, "async channel")
                require(bool(channel.title), "async channel title")

                tabs = await yt.channel_videos(channel_id, limit=3)
                require(0 < len(tabs) <= 3 and all(isinstance(v, Video) for v in tabs), "async tabs")

                playlist_id = self.state.get("playlist_id") or FALLBACK_PLAYLIST_ID
                try:
                    playlist = await yt.playlist(playlist_id, limit=5)
                except NotFoundError:
                    playlist = await yt.playlist(FALLBACK_PLAYLIST_ID, limit=5)
                require(isinstance(playlist, Playlist), "async playlist type")
                require(0 < len(playlist.videos) <= 5, "async playlist videos/limit")
                if playlist.has_more:
                    following = await playlist.next_page()
                    require(following is not None and len(following.videos) > 0, "async playlist next")

                return (
                    f"video={video.title[:40]!r} ({video.timestamp}), related={len(related)}, "
                    f"channel={channel.title!r}, channel_videos={len(tabs)}, "
                    f"playlist={playlist.title[:40]!r} ({len(playlist.videos)} loaded)"
                )

        return asyncio.run(main())

    def check_async_gather(self) -> str:
        async def main() -> str:
            async with AsyncTubeSeek(
                language="en", region="US", timeout=TIMEOUT, max_retries=2, retry_backoff=0.5
            ) as yt:
                channel_id = self.state.get("channel_id") or (await yt.channel(HANDLE)).id
                video, channel, suggestions, related = await asyncio.gather(
                    yt.video(VIDEO_ID),
                    yt.channel(channel_id),
                    yt.suggest("lofi"),
                    yt.related(VIDEO_ID, limit=3),
                )
                require(isinstance(video, Video) and video.id == VIDEO_ID, "gather video")
                require(isinstance(channel, Channel) and channel.id == channel_id, "gather channel")
                require(isinstance(suggestions, list) and suggestions, "gather suggestions")
                require(isinstance(related, Page) and len(related) > 0, "gather related")
                return (
                    f"4 concurrent requests ok: video={video.id}, channel={channel.title!r}, "
                    f"suggestions={len(suggestions)}, related={len(related)}"
                )

        return asyncio.run(main())

    def check_async_errors(self) -> str:
        async def main() -> str:
            async with AsyncTubeSeek(
                language="en", region="US", timeout=TIMEOUT, max_retries=2, retry_backoff=0.5
            ) as yt:
                for coro in (yt.video("bad"), yt.search("  "), yt.suggest("")):
                    try:
                        await coro
                    except InvalidInputError:
                        pass
                    else:
                        raise AssertionError("async invalid input should raise InvalidInputError")

                try:
                    await yt.video("zzzzzzzzzzz")
                except (VideoUnavailableError, NotFoundError):
                    pass
                else:
                    raise AssertionError("async missing video should raise VideoUnavailableError")

                try:
                    await yt.playlist("PL" + "0" * 32)
                except (NotFoundError, VideoUnavailableError):
                    pass
                else:
                    raise AssertionError("async missing playlist should raise NotFoundError")

                with pytest_raises(TypeError):
                    AsyncTubeSeek(api_key="KEY")  # type: ignore[call-arg]
                with pytest_raises(TypeError):
                    AsyncTubeSeek(backend="dataapi")  # type: ignore[call-arg]
                return "async validation, missing entities, and removed API-key options ok"

        return asyncio.run(main())

    # ------------------------------------------------------------------ runner

    def run(self) -> int:
        print(f"tubeseek live check — video={VIDEO_ID} channel={HANDLE} timeout={TIMEOUT}s")
        print("-" * 88)
        try:
            for name, fn in self.checks():
                self.check(name, fn)
        finally:
            self.yt.close()

        passed = sum(1 for _, status, _ in self.results if status == "PASS")
        failed = [r for r in self.results if r[1] == "FAIL"]
        skipped = [r for r in self.results if r[1] == "SKIP"]
        print("-" * 88)
        print(f"Summary: {passed} passed, {len(failed)} failed, {len(skipped)} skipped")
        if skipped:
            for name, _, detail in skipped:
                print(f"  SKIP: {name} — {detail}")
        if failed:
            for name, _, detail in failed:
                print(f"  FAIL: {name} — {detail}")
        return 1 if failed else 0


class pytest_raises:
    """Tiny context manager so the script stays independent of pytest."""

    def __init__(self, exc_type: Any) -> None:
        self.exc_type = exc_type

    def __enter__(self) -> "pytest_raises":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if exc_type is None:
            raise AssertionError(f"expected {self.exc_type.__name__} but nothing was raised")
        return issubclass(exc_type, self.exc_type)


def main() -> int:
    parser = argparse.ArgumentParser(description="Live self-check for tubeseek (no API key).")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="print tracebacks when a check fails",
    )
    args = parser.parse_args()
    return LiveChecks(verbose=args.verbose).run()


if __name__ == "__main__":
    raise SystemExit(main())
