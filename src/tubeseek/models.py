"""Data models returned by tubeseek."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime
from typing import Any, Callable, Generic, Iterator, List, Optional, TypeVar, Union

from .utils import format_duration

T = TypeVar("T")


def _fields_dict(obj: Any, *, exclude_none: bool = False, exclude: tuple = ()) -> dict:
    result = {}
    for f in fields(obj):
        if f.name.startswith("_") or f.name == "raw" or f.name in exclude:
            continue
        value = getattr(obj, f.name)
        if callable(value):
            continue
        converted = _to_jsonable(value, exclude_none=exclude_none)
        if exclude_none and converted is None:
            continue
        result[f.name] = converted
    return result


def _to_jsonable(value: Any, *, exclude_none: bool = False) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        to_dict = getattr(value, "to_dict", None)
        if callable(to_dict):
            return to_dict(exclude_none=exclude_none)
        return _fields_dict(value, exclude_none=exclude_none)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        result = {}
        for k, v in value.items():
            if str(k).startswith("_") or callable(v):
                continue
            converted = _to_jsonable(v, exclude_none=exclude_none)
            if exclude_none and converted is None:
                continue
            result[k] = converted
        return result
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(v, exclude_none=exclude_none) for v in value]
    return value


def _to_dict_with_properties(
    obj: Any,
    *,
    computed: tuple = (),
    exclude: tuple = (),
    exclude_none: bool = False,
) -> dict:
    """Serialise dataclass fields plus documented read-only properties."""
    result = _fields_dict(obj, exclude_none=exclude_none, exclude=exclude)
    for name in computed:
        value = getattr(obj, name)
        if callable(value):
            continue
        converted = _to_jsonable(value, exclude_none=exclude_none)
        if exclude_none and converted is None:
            continue
        result[name] = converted
    return result


@dataclass(frozen=True)
class Thumbnail:
    """A single thumbnail image."""

    url: str
    width: Optional[int] = None
    height: Optional[int] = None

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        return _fields_dict(self, exclude_none=exclude_none)


@dataclass(frozen=True)
class Caption:
    """A caption (subtitle) track available for a video."""

    language_code: str
    name: Optional[str] = None
    kind: Optional[str] = None
    is_auto_generated: bool = False
    url: Optional[str] = None

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        return _fields_dict(self, exclude_none=exclude_none)


def _best_thumbnail(thumbnails: List[Thumbnail], fallback_url: Optional[str] = None) -> Optional[Thumbnail]:
    if thumbnails:
        return max(thumbnails, key=lambda t: (t.width or 0) * (t.height or 0) or (t.width or 0))
    if fallback_url:
        return Thumbnail(url=fallback_url)
    return None


@dataclass(frozen=True)
class ChannelLink:
    """An external link from a channel's About/Info panel (e.g. Facebook, Instagram, TikTok)."""

    title: str
    url: str
    display_url: Optional[str] = None
    favicon_url: Optional[str] = None

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        return _fields_dict(self, exclude_none=exclude_none)


@dataclass
class Channel:
    """A YouTube channel.

    When returned from :meth:`TubeSeek.channel`, most fields are populated (including
    :attr:`links` from the channel's Info/About panel). When attached to a :class:`Video` or
    :class:`Playlist` (``video.channel``), only ``id`` / ``title`` / ``handle`` /
    ``thumbnails`` are guaranteed.

    ``verified`` is ``True`` when the channel carries a verification checkmark or an official
    artist badge.
    """

    id: Optional[str] = None
    title: str = ""
    handle: Optional[str] = None
    thumbnails: List[Thumbnail] = field(default_factory=list)
    description: Optional[str] = None
    subscribers: Optional[int] = None
    subscribers_text: Optional[str] = None
    video_count: Optional[int] = None
    video_count_text: Optional[str] = None
    verified: bool = False
    links: List[ChannelLink] = field(default_factory=list)
    raw: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def name(self) -> str:
        """Alias for :attr:`title`."""
        return self.title

    @property
    def url(self) -> Optional[str]:
        """Canonical channel URL."""
        if self.id:
            return f"https://www.youtube.com/channel/{self.id}"
        if self.handle:
            return f"https://www.youtube.com/{self.handle}"
        return None

    @property
    def handle_url(self) -> Optional[str]:
        """``https://www.youtube.com/@handle`` URL, if a handle is known."""
        if self.handle:
            return f"https://www.youtube.com/{self.handle}"
        return None

    @property
    def thumbnail(self) -> Optional[Thumbnail]:
        return _best_thumbnail(self.thumbnails)

    @property
    def thumbnail_url(self) -> Optional[str]:
        thumb = self.thumbnail
        return thumb.url if thumb else None

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        return _to_dict_with_properties(
            self,
            computed=("name", "url", "handle_url", "thumbnail", "thumbnail_url"),
            exclude_none=exclude_none,
        )


@dataclass
class Video:
    """A YouTube video (or Short)."""

    id: str
    title: str
    channel: Optional[Channel] = None
    thumbnails: List[Thumbnail] = field(default_factory=list)
    duration: Optional[int] = None
    views: Optional[int] = None
    views_text: Optional[str] = None
    published_text: Optional[str] = None
    published_at: Optional[datetime] = None
    description: Optional[str] = None
    is_live: bool = False
    is_upcoming: bool = False
    is_short: bool = False
    badges: List[str] = field(default_factory=list)
    keywords: List[str] = field(default_factory=list)
    category: Optional[str] = None
    like_count: Optional[int] = None
    comment_count: Optional[int] = None
    playlist_id: Optional[str] = None
    index: Optional[int] = None
    is_live_content: bool = False
    is_family_safe: Optional[bool] = None
    is_unlisted: Optional[bool] = None
    is_embeddable: Optional[bool] = None
    available_countries: List[str] = field(default_factory=list)
    captions: List[Caption] = field(default_factory=list)
    raw: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        """Watch URL: ``https://www.youtube.com/watch?v=ID``."""
        return f"https://www.youtube.com/watch?v={self.id}"

    @property
    def short_url(self) -> str:
        """Short URL: ``https://youtu.be/ID``."""
        return f"https://youtu.be/{self.id}"

    @property
    def embed_url(self) -> str:
        """Embed URL: ``https://www.youtube.com/embed/ID``."""
        return f"https://www.youtube.com/embed/{self.id}"

    @property
    def shorts_url(self) -> str:
        """Shorts URL: ``https://www.youtube.com/shorts/ID``."""
        return f"https://www.youtube.com/shorts/{self.id}"

    @property
    def video_id(self) -> str:
        """Alias for :attr:`id`."""
        return self.id

    @property
    def seconds(self) -> Optional[int]:
        """Alias for :attr:`duration` in seconds."""
        return self.duration

    @property
    def timestamp(self) -> Optional[str]:
        """Duration formatted as ``H:MM:SS`` / ``M:SS``."""
        return self.duration_text

    @property
    def ago(self) -> Optional[str]:
        """Relative publish time such as ``"3 years ago"``."""
        return self.published_text

    @property
    def upload_date(self) -> Optional[datetime]:
        """Alias for :attr:`published_at`."""
        return self.published_at

    @property
    def image(self) -> Optional[str]:
        """Alias for :attr:`thumbnail_url`."""
        return self.thumbnail_url

    @property
    def author(self) -> Optional[Channel]:
        """Alias for :attr:`channel`."""
        return self.channel

    @property
    def likes(self) -> Optional[int]:
        """Alias for :attr:`like_count`."""
        return self.like_count

    @property
    def genre(self) -> Optional[str]:
        """Lower-case :attr:`category`."""
        return self.category.lower() if self.category else None

    @property
    def channel_id(self) -> Optional[str]:
        return self.channel.id if self.channel else None

    @property
    def channel_title(self) -> Optional[str]:
        return self.channel.title if self.channel else None

    @property
    def channel_url(self) -> Optional[str]:
        return self.channel.url if self.channel else None

    @property
    def thumbnail(self) -> Optional[Thumbnail]:
        return _best_thumbnail(self.thumbnails, fallback_url=f"https://i.ytimg.com/vi/{self.id}/hqdefault.jpg")

    @property
    def thumbnail_url(self) -> Optional[str]:
        thumb = self.thumbnail
        return thumb.url if thumb else None

    @property
    def duration_text(self) -> Optional[str]:
        # Live/upcoming streams report length 0 while running; "0:00" is misleading.
        if self.duration is None or (
            (self.is_live or self.is_upcoming) and self.duration <= 0
        ):
            return None
        return format_duration(self.duration)

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        return _to_dict_with_properties(
            self,
            computed=(
                "url",
                "short_url",
                "embed_url",
                "shorts_url",
                "video_id",
                "seconds",
                "timestamp",
                "ago",
                "upload_date",
                "image",
                "author",
                "likes",
                "genre",
                "channel_id",
                "channel_title",
                "channel_url",
                "thumbnail",
                "thumbnail_url",
                "duration_text",
            ),
            exclude_none=exclude_none,
        )


@dataclass
class Playlist:
    """A YouTube playlist. ``videos`` holds the videos loaded so far (the first page by default)."""

    id: str
    title: str = ""
    channel: Optional[Channel] = None
    thumbnails: List[Thumbnail] = field(default_factory=list)
    video_count: Optional[int] = None
    video_count_text: Optional[str] = None
    views: Optional[int] = None
    views_text: Optional[str] = None
    updated_text: Optional[str] = None
    description: Optional[str] = None
    videos: List[Video] = field(default_factory=list)
    continuation: Optional[str] = field(default=None, repr=False, compare=False)
    _fetch_next: Optional[Callable[..., "Playlist"]] = field(default=None, repr=False, compare=False)
    _next_index: int = field(default=0, repr=False, compare=False)
    _pending: List[Video] = field(default_factory=list, repr=False, compare=False)
    raw: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/playlist?list={self.id}"

    @property
    def list_id(self) -> str:
        """Alias for :attr:`id`."""
        return self.id

    @property
    def author(self) -> Optional[Channel]:
        """Alias for :attr:`channel`."""
        return self.channel

    @property
    def image(self) -> Optional[str]:
        """Alias for :attr:`thumbnail_url`."""
        return self.thumbnail_url

    @property
    def size(self) -> int:
        """Total number of videos in the playlist."""
        if self.video_count is not None:
            return self.video_count
        return len(self.videos)

    @property
    def channel_id(self) -> Optional[str]:
        return self.channel.id if self.channel else None

    @property
    def channel_title(self) -> Optional[str]:
        return self.channel.title if self.channel else None

    @property
    def thumbnail(self) -> Optional[Thumbnail]:
        return _best_thumbnail(self.thumbnails)

    @property
    def thumbnail_url(self) -> Optional[str]:
        thumb = self.thumbnail
        return thumb.url if thumb else None

    @property
    def has_more(self) -> bool:
        """``True`` when another page of videos can be fetched with :meth:`next_page`."""
        return bool(self._pending or (self.continuation and self._fetch_next))

    def _clone_with(
        self,
        *,
        videos: List[Video],
        pending: List[Video],
        continuation: Optional[str],
        fetch_next: Optional[Callable[..., "Playlist"]],
        next_index: int,
    ) -> "Playlist":
        return type(self)(
            id=self.id,
            title=self.title,
            channel=self.channel,
            thumbnails=list(self.thumbnails),
            video_count=self.video_count,
            video_count_text=self.video_count_text,
            views=self.views,
            views_text=self.views_text,
            updated_text=self.updated_text,
            description=self.description,
            videos=list(videos),
            continuation=continuation,
            _fetch_next=fetch_next,
            _next_index=next_index,
            _pending=list(pending),
            raw=self.raw,
        )

    def next_page(self) -> Optional["Playlist"]:
        """Fetch the next batch of videos as a new :class:`Playlist` sharing this playlist's metadata.

        If ``limit=`` trimmed an already-fetched page, the remaining videos from that page are
        returned first (without a network request) before the following continuation page.
        """
        if not self.has_more:
            return None
        if self._pending:
            return self._clone_with(
                videos=self._pending,
                pending=[],
                continuation=self.continuation,
                fetch_next=self._fetch_next,
                next_index=self._next_index,
            )
        assert self._fetch_next is not None
        return self._fetch_next(self.continuation, self._next_index)

    def __iter__(self) -> Iterator[Video]:
        return iter(self.videos)

    def __len__(self) -> int:
        return len(self.videos)

    def __getitem__(self, index: int) -> Video:
        return self.videos[index]

    def __bool__(self) -> bool:
        return True

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        return _to_dict_with_properties(
            self,
            computed=(
                "url",
                "list_id",
                "author",
                "image",
                "size",
                "channel_id",
                "channel_title",
                "thumbnail",
                "thumbnail_url",
                "has_more",
            ),
            exclude=("continuation",),
            exclude_none=exclude_none,
        )


SearchItem = Union[Video, Channel, Playlist]


class Page(Generic[T]):
    """A page of results that knows how to fetch the next one.

    Behaves like a list (``len()``, indexing, iteration) over :attr:`items` and adds
    pagination helpers: :meth:`next_page`, :meth:`has_more` and :meth:`collect`.
    """

    def __init__(
        self,
        items: List[T],
        *,
        continuation: Optional[str] = None,
        estimated: Optional[int] = None,
        fetch_next: Optional[Callable[[str], "Page[T]"]] = None,
    ):
        self.items: List[T] = list(items)
        self.continuation = continuation
        self.estimated = estimated
        self._fetch_next = fetch_next

    @property
    def has_more(self) -> bool:
        """``True`` when another page can be fetched."""
        return bool(self.continuation and self._fetch_next is not None)

    def next_page(self) -> Optional["Page[T]"]:
        """Fetch and return the next page, or ``None`` when there are no more results."""
        if not self.has_more:
            return None
        assert self._fetch_next is not None
        return self._fetch_next(self.continuation)  # type: ignore[arg-type]

    def _collect_pages(self, limit: Optional[int] = None):
        items = list(self.items)
        page: Page[T] = self
        while (limit is None or len(items) < limit) and page.has_more:
            following = page.next_page()
            if following is None:
                break
            items.extend(following.items)
            page = following
        return items, page

    def collect(self, limit: Optional[int] = None) -> List[T]:
        """Return items from this page and as many following pages as needed (up to ``limit``)."""
        items, _ = self._collect_pages(limit)
        if limit is not None:
            return items[:limit]
        return items

    def _expand(self, limit: Optional[int] = None) -> None:
        """Fetch more pages into this page's ``items`` (used when ``limit=`` is passed to a method)."""
        items, last = self._collect_pages(limit)
        if limit is not None:
            items = items[:limit]
        self.items = items
        self.continuation = last.continuation
        self._fetch_next = last._fetch_next

    def __iter__(self) -> Iterator[T]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index):
        return self.items[index]

    def __bool__(self) -> bool:
        return bool(self.items)

    def __repr__(self) -> str:
        return f"{type(self).__name__}(items={len(self.items)}, has_more={self.has_more})"

    def to_dict(self, *, exclude_none: bool = False) -> dict:
        """JSON-friendly dict with ``items``, ``estimated`` and ``has_more``."""
        data: dict = {"items": _to_jsonable(self.items, exclude_none=exclude_none)}
        if not exclude_none or self.estimated is not None:
            data["estimated"] = self.estimated
        data["has_more"] = self.has_more
        return data


class SearchResults(Page[SearchItem]):
    """Results of :meth:`TubeSeek.search` — a mixed stream of videos, channels and playlists."""

    @property
    def videos(self) -> List[Video]:
        """Videos in the results (Shorts are in :attr:`shorts`; live/upcoming are included)."""
        return [item for item in self.items if isinstance(item, Video) and not item.is_short]

    @property
    def live(self) -> List[Video]:
        """Live and upcoming streams found in the results (a subset of :attr:`videos`)."""
        return [
            item
            for item in self.items
            if isinstance(item, Video) and not item.is_short and (item.is_live or item.is_upcoming)
        ]

    @property
    def shorts(self) -> List[Video]:
        """Shorts found in the results."""
        return [item for item in self.items if isinstance(item, Video) and item.is_short]

    @property
    def channels(self) -> List[Channel]:
        return [item for item in self.items if isinstance(item, Channel)]

    @property
    def accounts(self) -> List[Channel]:
        """Alias for :attr:`channels`."""
        return self.channels

    @property
    def playlists(self) -> List[Playlist]:
        return [item for item in self.items if isinstance(item, Playlist)]

    @property
    def lists(self) -> List[Playlist]:
        """Alias for :attr:`playlists`."""
        return self.playlists

    @property
    def all(self) -> List[SearchItem]:
        """Every item in the results, in YouTube's order."""
        return list(self.items)

    def next_page(self) -> Optional["SearchResults"]:
        if not self.has_more:
            return None
        assert self._fetch_next is not None
        return self._fetch_next(self.continuation)  # type: ignore[arg-type]


#async variants
#
# Pages returned by AsyncTubeSeek override next_page() (and collect()) with coroutine versions so
# that ``await page.next_page()`` works and simply returns ``None`` when there is nothing left.


class _AsyncPageMixin:
    async def next_page(self):
        """Fetch and await the next page, or return ``None`` when there are no more results."""
        if not self.has_more:
            return None
        assert self._fetch_next is not None
        return await self._fetch_next(self.continuation)  # type: ignore[misc]

    async def collect(self, limit: Optional[int] = None) -> List[Any]:
        """Await this page and as many following pages as needed (up to ``limit``)."""
        items = list(self.items)  # type: ignore[attr-defined]
        page = self
        while (limit is None or len(items) < limit) and page.has_more:
            following = await page.next_page()
            if following is None:
                break
            items.extend(following.items)
            page = following
        return items[:limit] if limit is not None else items


class AsyncPage(_AsyncPageMixin, Page[T]):
    """A :class:`Page` returned by :class:`AsyncTubeSeek`; ``await page.next_page()``."""


class AsyncSearchResults(_AsyncPageMixin, SearchResults):
    """A :class:`SearchResults` returned by :class:`AsyncTubeSeek`; ``await page.next_page()``."""


class AsyncPlaylist(Playlist):
    """A :class:`Playlist` returned by :class:`AsyncTubeSeek`; ``await playlist.next_page()``."""

    async def next_page(self) -> Optional["AsyncPlaylist"]:  # type: ignore[override]
        if not self.has_more:
            return None
        if self._pending:
            return self._clone_with(  # type: ignore[return-value]
                videos=self._pending,
                pending=[],
                continuation=self.continuation,
                fetch_next=self._fetch_next,
                next_index=self._next_index,
            )
        assert self._fetch_next is not None
        return await self._fetch_next(self.continuation, self._next_index)
