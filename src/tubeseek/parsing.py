"""Parsers that turn raw YouTube (Innertube) JSON into tubeseek models.

Everything in this module is pure (no I/O), which keeps the sync and async clients thin and
makes the parsers easy to unit test.

YouTube changes its internal renderer names every now and then, so most parsers walk the whole
JSON tree looking for the renderer keys they understand rather than relying on a fixed path
(``contents.twoColumnSearchResultsRenderer...``).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .models import Channel, Playlist, Thumbnail, Video
from .utils import (
    humanize_time_ago,
    parse_count,
    parse_duration,
    parse_iso_datetime,
    parse_relative_date,
)

# Renderer keys that carry a single search result.
_ITEM_RENDERERS = (
    "videoRenderer",
    "compactVideoRenderer",
    "channelRenderer",
    "playlistRenderer",
    "lockupViewModel",
    "shortsLockupViewModel",
    "reelItemRenderer",
)

_DURATION_TEXT_RE = re.compile(r"^\d{1,3}(?::\d{2}){1,2}$")
_COUNT_ONLY_RE = re.compile(r"^\d[\d.,]*\s*(?:[kmb]|thousand|million|billion)?$", re.IGNORECASE)


# --------------------------------------------------------------------------- generic tree helpers


def walk(obj: Any) -> Iterator[dict]:
    """Yield every dict inside ``obj`` (depth-first, document order)."""
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk(value)


def find_first(obj: Any, key: str) -> Optional[dict]:
    for node in walk(obj):
        value = node.get(key)
        if isinstance(value, dict):
            return value
    return None


def find_all(obj: Any, key: str) -> List[dict]:
    found = []
    for node in walk(obj):
        value = node.get(key)
        if isinstance(value, dict):
            found.append(value)
    return found


def text_of(obj: Any) -> Optional[str]:
    """Extract plain text from a YouTube text object (``simpleText``, ``runs`` or ``content``)."""
    if obj is None:
        return None
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        if isinstance(obj.get("simpleText"), str):
            return obj["simpleText"]
        if isinstance(obj.get("content"), str):
            return obj["content"]
        runs = obj.get("runs")
        if isinstance(runs, list):
            joined = "".join(run.get("text", "") for run in runs if isinstance(run, dict))
            return joined or None
    return None


def _thumbnails_from(obj: Any) -> List[Thumbnail]:
    """Find the first list of ``{url, width, height}`` images anywhere inside ``obj``."""
    if not obj:
        return []
    for node in walk(obj):
        for key in ("thumbnails", "sources"):
            entries = node.get(key)
            if not isinstance(entries, list) or not entries:
                continue
            if all(isinstance(entry, dict) and entry.get("url") for entry in entries):
                return [
                    Thumbnail(
                        url=entry["url"],
                        width=entry.get("width"),
                        height=entry.get("height"),
                    )
                    for entry in entries
                ]
    return []


def _token_within(node: Any) -> Optional[str]:
    """Find the first non-empty ``continuationCommand.token`` inside ``node``."""
    for inner in walk(node):
        command = inner.get("continuationCommand")
        if isinstance(command, dict):
            token = command.get("token")
            if isinstance(token, str) and token:
                return token
    return None


def find_continuation(data: Any, *, scope: Any = None) -> Optional[str]:
    """Return the token of the first "load more" continuation item found in ``scope``.

    Only *continuation items* (``continuationItemRenderer`` / ``continuationItemViewModel``) count —
    responses also contain continuation tokens for filter chips, sort menus and engagement
    panels, and using those as pagination tokens would fetch the wrong thing. ``scope`` lets the
    caller restrict the search to the part of the response that holds the main list (for example
    ``secondaryResults`` for watch-next responses).
    """
    root = scope
    if root is None:
        if isinstance(data, dict) and isinstance(data.get("contents"), dict):
            root = data["contents"]
        else:
            root = data
    for node in walk(root):
        for key in ("continuationItemRenderer", "continuationItemViewModel"):
            item = node.get(key)
            if isinstance(item, dict):
                token = _token_within(item)
                if token:
                    return token
    return None


def _estimated_results(data: Any) -> Optional[int]:
    value = data.get("estimatedResults") if isinstance(data, dict) else None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- renderer parsers


def _channel_from_command(title: str, command: Optional[dict]) -> Optional[Channel]:
    """Build a Channel from an Innertube command that points at a channel."""
    if not isinstance(command, dict):
        return None
    browse = command.get("browseEndpoint")
    if not isinstance(browse, dict):
        return None
    browse_id = browse.get("browseId") or ""
    canonical = browse.get("canonicalBaseUrl") or ""
    handle = canonical[1:] if canonical.startswith("/@") else None
    if not (browse_id.startswith("UC") or handle):
        return None
    return Channel(
        id=browse_id if browse_id.startswith("UC") else None,
        title=title or "",
        handle=handle,
    )


def parse_video_renderer(renderer: dict) -> Optional[Video]:
    video_id = renderer.get("videoId")
    if not video_id:
        return None

    title = text_of(renderer.get("title")) or ""

    channel: Optional[Channel] = None
    byline = renderer.get("ownerText") or renderer.get("longBylineText") or renderer.get("shortBylineText")
    if isinstance(byline, dict):
        runs = byline.get("runs") or []
        if runs and isinstance(runs[0], dict):
            name = runs[0].get("text") or ""
            channel = _channel_from_command(name, runs[0].get("navigationEndpoint")) or (
                Channel(title=name) if name else None
            )

    views_text = text_of(renderer.get("viewCountText")) or text_of(renderer.get("shortViewCountText"))
    published_text = text_of(renderer.get("publishedTimeText"))
    length_text = text_of(renderer.get("lengthText"))

    badges: List[str] = []
    live_from_badge = False
    for badge in renderer.get("badges") or []:
        meta = badge.get("metadataBadgeRenderer") if isinstance(badge, dict) else None
        if not isinstance(meta, dict):
            continue
        label = meta.get("label")
        if label:
            badges.append(label)
        icon_type = ((meta.get("icon") or {}).get("iconType") or "").upper()
        style = (meta.get("style") or "").upper()
        if "LIVE" in icon_type or "LIVE_NOW" in style:
            live_from_badge = True

    is_live = live_from_badge or (bool(views_text) and "watching" in views_text.lower())
    is_upcoming = any(label.strip().lower() == "upcoming" for label in badges)

    description = None
    snippets = renderer.get("detailedMetadataSnippets")
    if isinstance(snippets, list) and snippets and isinstance(snippets[0], dict):
        description = text_of(snippets[0].get("snippetText"))
    if not description:
        description = text_of(renderer.get("descriptionSnippet"))

    return Video(
        id=video_id,
        title=title,
        channel=channel,
        thumbnails=_thumbnails_from(renderer.get("thumbnail")),
        duration=None if is_live else parse_duration(length_text),
        views=parse_count(views_text),
        views_text=views_text,
        published_text=published_text,
        published_at=parse_relative_date(published_text),
        description=description,
        is_live=is_live,
        is_upcoming=is_upcoming,
        badges=badges,
        raw=renderer,
    )


def _classify_count_text(text: str, channel: Channel) -> None:
    """Fill subscriber / video-count / handle fields from a channel metadata string."""
    stripped = text.strip()
    if stripped.startswith("@"):
        channel.handle = stripped
        return
    lowered = stripped.lower()
    if "subscriber" in lowered:
        channel.subscribers_text = stripped
        channel.subscribers = parse_count(stripped)
    elif "video" in lowered:
        channel.video_count_text = stripped
        channel.video_count = parse_count(stripped)
    elif channel.subscribers_text is None:
        channel.subscribers_text = stripped
        channel.subscribers = parse_count(stripped)


def parse_channel_renderer(renderer: dict) -> Optional[Channel]:
    channel_id = renderer.get("channelId")
    if not channel_id:
        return None

    channel = Channel(
        id=channel_id,
        title=text_of(renderer.get("title")) or "",
        thumbnails=_thumbnails_from(renderer.get("thumbnail")),
        description=text_of(renderer.get("descriptionSnippet")),
        raw=renderer,
    )
    # The current web UI puts the handle in ``subscriberCountText`` and the subscriber count in
    # ``videoCountText``; older responses did the opposite. Classify by content, not by key.
    for key in ("videoCountText", "subscriberCountText"):
        text = text_of(renderer.get(key))
        if text:
            _classify_count_text(text, channel)

    if not channel.handle:
        browse = (renderer.get("navigationEndpoint") or {}).get("browseEndpoint") or {}
        canonical = browse.get("canonicalBaseUrl") or ""
        if canonical.startswith("/@"):
            channel.handle = canonical[1:]

    for badge in renderer.get("ownerBadges") or []:
        meta = badge.get("metadataBadgeRenderer") if isinstance(badge, dict) else None
        if not isinstance(meta, dict):
            continue
        icon = ((meta.get("icon") or {}).get("iconType") or "").upper()
        style = (meta.get("style") or "").upper()
        if "CHECK" in icon or "VERIFIED" in style:
            channel.verified = True
            break

    return channel


def parse_playlist_renderer(renderer: dict) -> Optional[Playlist]:
    """Parse the classic ``playlistRenderer`` (still used in some surfaces)."""
    playlist_id = renderer.get("playlistId")
    if not playlist_id:
        return None

    channel = None
    byline = renderer.get("shortBylineText") or renderer.get("longBylineText")
    if isinstance(byline, dict):
        runs = byline.get("runs") or []
        if runs and isinstance(runs[0], dict):
            name = runs[0].get("text") or ""
            channel = _channel_from_command(name, runs[0].get("navigationEndpoint")) or (
                Channel(title=name) if name else None
            )

    count_text = text_of(renderer.get("videoCountText")) or (
        f"{renderer['videoCount']} videos" if renderer.get("videoCount") else None
    )
    # ``playlistRenderer.thumbnails`` is a bare list of images, unlike most renderers.
    thumbnails_field = renderer.get("thumbnails")
    thumbnails: List[Thumbnail] = []
    if isinstance(thumbnails_field, list):
        thumbnails = [
            Thumbnail(url=entry["url"], width=entry.get("width"), height=entry.get("height"))
            for entry in thumbnails_field
            if isinstance(entry, dict) and entry.get("url")
        ]
    elif thumbnails_field is not None:
        thumbnails = _thumbnails_from(thumbnails_field)
    thumbnails = thumbnails or _thumbnails_from(renderer.get("thumbnail"))

    return Playlist(
        id=playlist_id,
        title=text_of(renderer.get("title")) or "",
        channel=channel,
        thumbnails=thumbnails,
        video_count=parse_count(count_text),
        video_count_text=count_text,
        raw=renderer,
    )


def _lockup_rows_and_channel(metadata: dict) -> Tuple[List[List[str]], Optional[Channel]]:
    rows: List[List[str]] = []
    channel: Optional[Channel] = None
    content_meta = (metadata.get("metadata") or {}).get("contentMetadataViewModel") or {}
    for row in content_meta.get("metadataRows") or []:
        if not isinstance(row, dict):
            continue
        parts: List[str] = []
        for part in row.get("metadataParts") or []:
            if not isinstance(part, dict):
                continue
            text = part.get("text") or {}
            content = text.get("content")
            if content:
                parts.append(content)
            if channel is None and content:
                for command_run in text.get("commandRuns") or []:
                    command = ((command_run.get("onTap") or {}).get("innertubeCommand")) or {}
                    candidate = _channel_from_command(content, command)
                    if candidate is not None:
                        channel = candidate
                        break
        if parts:
            rows.append(parts)
    return rows, channel


def _lockup_badge_texts(content_image: Any) -> List[str]:
    texts = []
    for badge in find_all(content_image, "thumbnailBadgeViewModel"):
        text = badge.get("text")
        if text:
            texts.append(text)
    return texts


def parse_lockup(lockup: dict) -> Optional[Any]:
    """Parse a ``lockupViewModel`` — the current web UI's card for both videos and playlists."""
    content_id = lockup.get("contentId")
    if not content_id:
        return None

    content_type = (lockup.get("contentType") or "").upper()
    metadata = (lockup.get("metadata") or {}).get("lockupMetadataViewModel") or {}
    title = (metadata.get("title") or {}).get("content") or ""
    rows, channel = _lockup_rows_and_channel(metadata)
    thumbnails = _thumbnails_from(lockup.get("contentImage"))
    badge_texts = _lockup_badge_texts(lockup.get("contentImage"))

    is_playlist = "PLAYLIST" in content_type
    if not content_type:
        is_playlist = content_id.startswith(("PL", "RD", "UU", "LL", "OL", "FL", "EC"))

    if is_playlist:
        count_text = next((text for text in badge_texts if "video" in text.lower()), None)
        if channel is None and rows:
            for candidate in rows[0]:
                low = candidate.lower()
                if low not in ("playlist", "view full playlist"):
                    channel = Channel(title=candidate)
                    break
        return Playlist(
            id=content_id,
            title=title,
            channel=channel,
            thumbnails=thumbnails,
            video_count=parse_count(count_text) if count_text else None,
            video_count_text=count_text,
            raw=lockup,
        )

    views_text: Optional[str] = None
    published_text: Optional[str] = None
    for row in rows:
        for part in row:
            low = part.lower()
            if "view" in low or "watching" in low:
                if views_text is None:
                    views_text = part
            elif "ago" in low or low.startswith(("streamed", "premiered")):
                if published_text is None:
                    published_text = part
            elif views_text is None and _COUNT_ONLY_RE.match(part.strip()):
                # Related / compact cards show the view count as a bare "31K" next to "7h ago".
                views_text = part.strip()

    if channel is None and rows:
        first = rows[0][0] if rows[0] else None
        if first and not any(key in first.lower() for key in ("view", "watching", "ago")):
            channel = Channel(title=first)

    duration = None
    for text in badge_texts:
        if _DURATION_TEXT_RE.match(text.strip()):
            duration = parse_duration(text)
            break

    return Video(
        id=content_id,
        title=title,
        channel=channel,
        thumbnails=thumbnails,
        duration=duration,
        views=parse_count(views_text) if views_text else None,
        views_text=views_text,
        published_text=published_text,
        published_at=parse_relative_date(published_text),
        raw=lockup,
    )


def parse_shorts_lockup(renderer: dict) -> Optional[Video]:
    """Parse a ``shortsLockupViewModel``."""
    video_id = None
    reel = (((renderer.get("onTap") or {}).get("innertubeCommand") or {}).get("reelWatchEndpoint")) or {}
    if isinstance(reel, dict):
        video_id = reel.get("videoId")
    if not video_id:
        entity_id = renderer.get("entityId") or ""
        prefix = "shorts-shelf-item-"
        if entity_id.startswith(prefix):
            video_id = entity_id[len(prefix):]
    if not video_id:
        return None

    overlay = renderer.get("overlayMetadata") or {}
    title = ((overlay.get("primaryText") or {}).get("content")) or ""

    meta_segments: List[str] = []
    second_row = overlay.get("secondRow") or {}
    for part in second_row.get("metadataParts") or []:
        if isinstance(part, dict):
            text = ((part.get("text") or {}).get("content")) or ""
            meta_segments.extend(segment.strip() for segment in text.split("·") if segment.strip())

    views_text = None
    published_text = None
    for segment in meta_segments:
        lowered = segment.lower()
        if views_text is None and "view" in lowered:
            views_text = segment
        elif published_text is None and "ago" in lowered:
            published_text = segment

    thumbnails = _thumbnails_from(renderer.get("thumbnailViewModel")) or _thumbnails_from(
        reel.get("thumbnail")
    )

    return Video(
        id=video_id,
        title=title,
        thumbnails=thumbnails,
        views=parse_count(views_text) if views_text else None,
        views_text=views_text,
        published_text=published_text,
        published_at=parse_relative_date(published_text),
        is_short=True,
        raw=renderer,
    )


def parse_reel_item(renderer: dict) -> Optional[Video]:
    """Parse the older ``reelItemRenderer`` (Shorts in some surfaces)."""
    video_id = renderer.get("videoId")
    if not video_id:
        return None
    return Video(
        id=video_id,
        title=text_of(renderer.get("headline")) or "",
        thumbnails=_thumbnails_from(renderer.get("thumbnail")),
        views=parse_count(text_of(renderer.get("viewCountText"))),
        views_text=text_of(renderer.get("viewCountText")),
        is_short=True,
        raw=renderer,
    )


# --------------------------------------------------------------------------- page parsers


def parse_items(data: Any, *, kinds: Optional[Tuple[str, ...]] = None) -> List[Any]:
    """Collect every result item (Video / Channel / Playlist) found anywhere in ``data``."""
    items: List[Any] = []
    seen = set()

    def add(item: Optional[Any]) -> None:
        if item is None:
            return
        key = (type(item).__name__, getattr(item, "id", None))
        if key in seen:
            return
        seen.add(key)
        items.append(item)

    for node in walk(data):
        for key in _ITEM_RENDERERS:
            if key not in node:
                continue
            renderer = node[key]
            if not isinstance(renderer, dict):
                continue
            if key in ("videoRenderer", "compactVideoRenderer"):
                if kinds is None or "video" in kinds:
                    add(parse_video_renderer(renderer))
            elif key == "channelRenderer":
                if kinds is None or "channel" in kinds:
                    add(parse_channel_renderer(renderer))
            elif key == "playlistRenderer":
                if kinds is None or "playlist" in kinds:
                    add(parse_playlist_renderer(renderer))
            elif key == "lockupViewModel":
                item = parse_lockup(renderer)
                if isinstance(item, Video):
                    if kinds is None or "video" in kinds:
                        add(item)
                elif isinstance(item, Playlist):
                    if kinds is None or "playlist" in kinds:
                        add(item)
            elif key == "shortsLockupViewModel":
                if kinds is None or "short" in kinds:
                    add(parse_shorts_lockup(renderer))
            elif key == "reelItemRenderer":
                if kinds is None or "short" in kinds:
                    add(parse_reel_item(renderer))
    return items


def parse_search_response(data: Any) -> Tuple[List[Any], Optional[str], Optional[int]]:
    """Parse a ``/search`` response into ``(items, continuation_token, estimated_results)``."""
    return parse_items(data), find_continuation(data), _estimated_results(data)


def parse_related_response(data: Any) -> Tuple[List[Video], Optional[str]]:
    """Parse a ``/next`` (watch-next / related videos) response."""
    videos = [item for item in parse_items(data, kinds=("video", "short")) if isinstance(item, Video)]
    # The related list lives under ``secondaryResults``; other panels in the response have their
    # own continuation tokens that must not be used for pagination.
    secondary = find_first(data, "secondaryResults")
    scope = secondary if secondary is not None else None
    return videos, find_continuation(data, scope=scope)


def parse_channel_browse(data: Any, channel_id: Optional[str] = None) -> Channel:
    """Parse the channel home page (``/browse`` with ``browseId=UC...``)."""
    meta = ((data.get("metadata") or {}).get("channelMetadataRenderer")) or {}
    header = (
        ((data.get("header") or {}).get("pageHeaderRenderer") or {})
        .get("content", {})
        .get("pageHeaderViewModel")
    ) or {}

    title = meta.get("title") or ""
    if not title:
        title = (((header.get("title") or {}).get("dynamicTextViewModel") or {}).get("text") or {}).get(
            "content"
        ) or ""

    description = meta.get("description") or None
    if not description:
        desc = ((header.get("description") or {}).get("descriptionPreviewViewModel") or {}).get("description")
        description = (desc or {}).get("content") or None

    thumbnails = _thumbnails_from(header.get("image")) or _thumbnails_from(meta)

    channel = Channel(
        id=meta.get("externalId") or channel_id,
        title=title,
        description=description.strip() if isinstance(description, str) and description.strip() else description,
        thumbnails=thumbnails,
        raw=data,
    )

    vanity = meta.get("vanityChannelUrl") or ""
    if "youtube.com/@" in vanity:
        channel.handle = "@" + vanity.split("youtube.com/@", 1)[1].split("/")[0].split("?")[0]

    content_meta = (header.get("metadata") or {}).get("contentMetadataViewModel") or {}
    for row in content_meta.get("metadataRows") or []:
        if not isinstance(row, dict):
            continue
        for part in row.get("metadataParts") or []:
            if not isinstance(part, dict):
                continue
            text = ((part.get("text") or {}).get("content")) or ""
            if text:
                _classify_count_text(text, channel)

    # The verified badge is an inline image attachment next to the channel title
    # (CHECK_CIRCLE_FILLED for verified channels, AUDIO_BADGE for official artist channels).
    title_node = ((header.get("title") or {}).get("dynamicTextViewModel") or {}).get("text") or {}
    for node in walk(title_node):
        resource = node.get("clientResource")
        if isinstance(resource, dict):
            image_name = (resource.get("imageName") or "").upper()
            if "CHECK" in image_name or "VERIFIED" in image_name or "AUDIO_BADGE" in image_name:
                channel.verified = True
                break

    return channel


def parse_channel_items(data: Any, kind: str = "videos") -> Tuple[List[Any], Optional[str]]:
    """Parse a channel tab (videos / shorts / playlists / ...) and its continuation token."""
    if kind == "shorts":
        items = [item for item in parse_items(data, kinds=("short",)) if isinstance(item, Video)]
    elif kind == "playlists":
        items = [item for item in parse_items(data, kinds=("playlist",)) if isinstance(item, Playlist)]
    else:
        items = [item for item in parse_items(data, kinds=("video",)) if isinstance(item, Video)]
    return items, find_continuation(data)


def _parse_playlist_video_renderer(renderer: dict) -> Optional[Video]:
    """Parse the classic ``playlistVideoRenderer``."""
    video_id = renderer.get("videoId")
    if not video_id:
        return None

    video_info = text_of(renderer.get("videoInfo"))
    views_text = video_info if video_info and "view" in video_info.lower() else None
    published_text = video_info if video_info and "ago" in video_info.lower() else None

    channel: Optional[Channel] = None
    byline = renderer.get("shortBylineText")
    if isinstance(byline, dict):
        runs = byline.get("runs") or []
        if runs and isinstance(runs[0], dict):
            name = runs[0].get("text") or ""
            channel = _channel_from_command(name, runs[0].get("navigationEndpoint")) or (
                Channel(title=name) if name else None
            )

    return Video(
        id=video_id,
        title=text_of(renderer.get("title")) or "",
        channel=channel,
        thumbnails=_thumbnails_from(renderer.get("thumbnail")),
        duration=parse_duration(text_of(renderer.get("lengthText"))),
        views=parse_count(views_text) if views_text else None,
        views_text=views_text,
        published_text=published_text,
        published_at=parse_relative_date(published_text),
        index=renderer.get("index"),
        raw=renderer,
    )


def parse_playlist_browse(
    data: Any,
    playlist_id: str,
    *,
    start_index: int = 0,
    template: Optional[Playlist] = None,
) -> Playlist:
    """Parse a playlist page (``/browse`` with ``browseId=VL<playlist_id>``) or a continuation page."""
    if template is not None:
        playlist = Playlist(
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
            raw=data,
        )
    else:
        primary = find_first(data, "playlistSidebarPrimaryInfoRenderer") or {}
        owner = find_first(data, "videoOwnerRenderer")

        meta_title = (((data.get("metadata") or {}).get("playlistMetadataRenderer")) or {}).get("title")
        title = text_of(primary.get("title")) or meta_title or ""
        thumbnails = _thumbnails_from(primary.get("thumbnailRenderer"))

        stats = [text for text in (text_of(stat) for stat in primary.get("stats") or []) if text]
        video_count_text = next((s for s in stats if "video" in s.lower()), None)
        views_text = next((s for s in stats if "view" in s.lower()), None)
        updated_text = next((s for s in stats if "updated" in s.lower()), None)

        channel = None
        if isinstance(owner, dict):
            name = text_of(owner.get("title")) or ""
            channel = _channel_from_command(name, owner.get("navigationEndpoint")) or (
                Channel(title=name) if name else None
            )
            if channel is not None and not channel.thumbnails:
                channel.thumbnails = _thumbnails_from(owner.get("thumbnail"))

        playlist = Playlist(
            id=playlist_id,
            title=title,
            channel=channel,
            thumbnails=thumbnails,
            video_count=parse_count(video_count_text) if video_count_text else None,
            video_count_text=video_count_text,
            views=parse_count(views_text) if views_text else None,
            views_text=views_text,
            updated_text=updated_text,
            description=text_of(primary.get("description")),
            raw=data,
        )

    videos: List[Video] = []
    seen = set()
    for node in walk(data):
        lockup = node.get("lockupViewModel")
        if isinstance(lockup, dict):
            parsed = parse_lockup(lockup)
            if isinstance(parsed, Video) and parsed.id not in seen:
                seen.add(parsed.id)
                videos.append(parsed)
        renderer = node.get("playlistVideoRenderer")
        if isinstance(renderer, dict):
            parsed = _parse_playlist_video_renderer(renderer)
            if parsed is not None and parsed.id not in seen:
                seen.add(parsed.id)
                videos.append(parsed)

    for offset, video in enumerate(videos):
        video.playlist_id = playlist_id
        video.index = start_index + offset

    playlist.videos = videos
    playlist.continuation = find_continuation(data)
    playlist._next_index = start_index + len(videos)
    return playlist


def parse_player(data: Any, video_id: str) -> Optional[Video]:
    """Parse a ``/player`` response into a fully populated :class:`Video`."""
    details = data.get("videoDetails") or {}
    if not details:
        return None

    micro = ((data.get("microformat") or {}).get("playerMicroformatRenderer")) or {}

    title = details.get("title") or text_of(micro.get("title")) or ""
    channel_id = details.get("channelId") or micro.get("externalChannelId")
    author = details.get("author") or micro.get("ownerChannelName") or ""
    channel = Channel(id=channel_id, title=author) if (channel_id or author) else None

    thumbnails = _thumbnails_from(micro.get("thumbnail")) or _thumbnails_from(details.get("thumbnail"))

    length_raw = details.get("lengthSeconds") or micro.get("lengthSeconds")
    try:
        duration = int(length_raw) if length_raw is not None else None
    except (TypeError, ValueError):
        duration = None

    views_raw = details.get("viewCount")
    if views_raw is None:
        views_raw = micro.get("viewCount")
    try:
        views = int(views_raw) if views_raw is not None else None
    except (TypeError, ValueError):
        views = None

    like_raw = micro.get("likeCount")
    try:
        like_count = int(like_raw) if like_raw is not None else None
    except (TypeError, ValueError):
        like_count = None

    published_at = parse_iso_datetime(micro.get("publishDate") or micro.get("uploadDate"))

    live_details = micro.get("liveBroadcastDetails") or {}
    is_live_now = bool(live_details.get("isLiveNow"))
    is_live_content = bool(details.get("isLiveContent"))
    is_live = is_live_now or (is_live_content and duration in (0, None) and not micro.get("uploadDate"))

    description = details.get("shortDescription")
    if description is None:
        description = text_of(micro.get("description"))

    keywords = details.get("keywords")
    keywords = list(keywords) if isinstance(keywords, list) else []

    return Video(
        id=details.get("videoId") or video_id,
        title=title,
        channel=channel,
        thumbnails=thumbnails,
        duration=duration,
        views=views,
        views_text=f"{views:,} views" if views is not None else None,
        published_text=humanize_time_ago(published_at),
        published_at=published_at,
        description=description,
        is_live=is_live,
        badges=[],
        keywords=keywords,
        category=micro.get("category"),
        like_count=like_count,
        raw=data,
    )


def parse_oembed(data: dict, video_id: str) -> Video:
    """Build a minimal :class:`Video` from an oEmbed response (fallback when ``/player`` is blocked)."""
    return Video(
        id=video_id,
        title=data.get("title") or "",
        channel=Channel(
            title=data.get("author_name") or "",
            handle=None,
        ),
        thumbnails=[Thumbnail(url=data["thumbnail_url"])] if data.get("thumbnail_url") else [],
        raw=data,
    )


def parse_suggestions(payload: str) -> List[str]:
    """Parse the JSONP response of YouTube's autocomplete endpoint into a list of suggestions."""
    text = (payload or "").strip()
    start = text.find("(")
    end = text.rfind(")")
    if start != -1 and end > start:
        text = text[start + 1 : end]
    import json

    try:
        parsed = json.loads(text)
    except ValueError:
        return []
    if not isinstance(parsed, list) or len(parsed) < 2 or not isinstance(parsed[1], list):
        return []
    suggestions: List[str] = []
    for entry in parsed[1]:
        if isinstance(entry, list) and entry and isinstance(entry[0], str):
            suggestions.append(entry[0])
        elif isinstance(entry, str):
            suggestions.append(entry)
    return suggestions
