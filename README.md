<h1 align="center">tubeseek | YouTube Search for Python</h1>

<br>

<div align="center">
  <img src="https://raw.githubusercontent.com/shamikalk/tubeseek/refs/heads/main/assets/tubeseek-logo.png" width="300" height="300px" alt="tubeseek logo">
</div>

<br>

<p align="center">
  <strong>🔥 Search YouTube without an API key. 🔍</strong><br>
  Videos, channels, playlists, Shorts, suggestions and related videos — from Python.
</p>

<p align="center">
  <a href="https://pypi.org/project/tubeseek/"><img src="https://img.shields.io/badge/PyPI-tubeseek-4B8BBE?logo=pypi&style=flat" alt="PyPI Package"></a>
  <a href="https://pypi.org/project/tubeseek/"><img src="https://img.shields.io/pypi/v/tubeseek.svg?style=flat" alt="PyPI version"></a>
  <a href="https://pypi.org/project/tubeseek/"><img src="https://img.shields.io/pypi/pyversions/tubeseek.svg?style=flat" alt="Python versions"></a>
  <a href="https://github.com/shamikalk/tubeseek/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#usage">Usage</a> ·
  <a href="#api-reference">API reference</a> ·
  <a href="#models">Models</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#development">Development</a>
</p>

---

## ✨ Features

- **No API key — ever** — talks to YouTube's public web (Innertube) endpoints; there is no key, account, quota or backend switch to configure.
- **Grouped results and rich models** — search results expose `.videos`, `.live`, `.shorts`, `.playlists`/`.lists`, `.channels`/`.accounts` and `.all`; video and playlist objects carry `video_id`, `seconds`, `timestamp`, `ago`, `image`, `author`, `likes`, `genre`, `list_id`, `size` and more. Some fields are only available from detail calls — see [Listing vs detail](#listing-vs-detail).
- **Full search** — filter by type, sort order, upload date, duration and features (HD, 4K, subtitles, live, HDR and more).
- **Complete video metadata** — `video(id)` returns everything obtainable for a video: description, keywords, category, exact dates, views, likes, comment count, channel (with handle), thumbnails, caption tracks when YouTube supplies them, available countries and safety/unlisted/embeddable flags. When YouTube blocks the player endpoint, the public watch page is parsed instead, with oEmbed as a last resort. `comment_count` is also filled in for videos returned by search, channel tabs, playlists and related videos.
- **Shorts, suggestions and related videos** — everything the YouTube UI offers, available as Python objects.
- **Sync and async** — `TubeSeek` and `AsyncTubeSeek` share the same methods, arguments and models.
- **Pagination built in** — `next_page()`, `has_more`, `collect(limit=...)` or an automatic `limit=`. A `limit` that trims a playlist page keeps the unreturned videos for `next_page()` so nothing is skipped.
- **Typed and lightweight** — full type hints, ships `py.typed`, and depends only on [`httpx`](https://www.python-httpx.org/).
- **Clean errors** — a small, documented exception hierarchy instead of raw HTTP failures.

## 📦 Installation

```bash
pip install tubeseek
```

With development tools (pytest, build, twine, ruff):

```bash
pip install "tubeseek[dev]"
```

Requires **Python 3.9 or newer**.

## 🚀 Quick start

```python
from tubeseek import TubeSeek

with TubeSeek() as yt:
    results = yt.search("lofi hip hop", limit=10)

    for video in results.videos:
        print(video.title, "—", video.channel_title, "—", video.duration_text)
        print(video.url)
```

`TubeSeek` holds an `httpx.Client`, so use it as a context manager (or call `close()`) to release connections.

The client accepts the following arguments:

| Argument | Default | Description |
| --- | --- | --- |
| `language` | `"en"` | Content language (`hl`), e.g. `"en"`, `"si"`, `"ja"`. |
| `region` | `"US"` | Content region (`gl`), e.g. `"US"`, `"LK"`, `"GB"`. |
| `timeout` | `10.0` | Per-request timeout in seconds. |
| `max_retries` | `3` | Retries for transient failures (5xx, 429, network errors). |
| `retry_backoff` | `0.5` | Base delay in seconds for exponential backoff. |
| `user_agent` | Chrome UA | Override the `User-Agent` header. |
| `http_client` | `None` | Custom `httpx.Client` (or `httpx.AsyncClient`) — useful for proxies and tests. |
| `comment_counts` | `True` | Fetch `Video.comment_count` for videos. YouTube's listing responses omit comment counts, so this makes one extra `/next` request per video (in parallel). Set `False` to skip those requests. |

### Async

```python
import asyncio
from tubeseek import AsyncTubeSeek


async def main():
    async with AsyncTubeSeek() as yt:
        results = await yt.search("lofi hip hop", limit=10)
        for video in results.videos:
            print(video.title, video.url)


asyncio.run(main())
```

## 📖 Usage

### Search

```python
from tubeseek import TubeSeek

with TubeSeek(language="en", region="US") as yt:
    # First page (~20 results); call .next_page() for more.
    page = yt.search("lofi hip hop")
    print(page.has_more)
    more = page.next_page()          # SearchResults or None

    # Automatically paginate up to N mixed results.
    # NOTE: limit= counts every item in the stream (regular videos, Shorts, channels,
    # playlists). It is not a count of regular videos.
    top = yt.search("lofi hip hop", limit=50)
    for video in top.videos:         # regular videos (Shorts are in .shorts)
        print(video.title, video.views, video.published_text)

    # To count only regular videos, exclude Shorts (or use type="video"):
    top_videos = yt.search_videos("lofi hip hop", include_shorts=False, limit=50)

    # Collect everything from an existing page.
    everything = page.collect(limit=100)   # list of Video / Channel / Playlist

    # Dedicated helpers all return a SearchResults object (use .videos / .channels /
    # .playlists, or iterate it directly), not a plain list.
    videos = yt.search_videos("python tutorial", sort="popularity", limit=5)  # .videos
    channels = yt.search_channels("lofi girl", limit=3)                      # .channels
    playlists = yt.search_playlists("lofi", limit=3)                         # .playlists

    # Mixed results: iterate directly or use typed accessors.
    for item in yt.search("rust programming", limit=10):
        print(type(item).__name__, item.title)

    # Grouped results (any group may be empty depending on what YouTube returns
    # for that query; use the dedicated search helpers above to query a type explicitly).
    results = yt.search("lofi hip hop")
    results.videos      # regular videos (live/upcoming streams are included too)
    results.live        # live + upcoming streams only (also present in .videos)
    results.shorts      # Shorts
    results.playlists   # alias: results.lists
    results.channels    # alias: results.accounts; lightweight (see Listing vs detail)
    results.all         # every item, in YouTube's order
```

### Listing vs detail

YouTube returns different fields depending on which endpoint a result came from:

| Source | What you get |
| --- | --- |
| `search()`, `search_videos()`, `search_channels()`, `search_playlists()`, `related()`, `channel_videos()`, `channel_shorts()`, `channel_playlists()`, `playlist()` listings | Title, channel (when shown), duration (when shown), views/`views_text`, `published_text`/`published_at`, badges, and `comment_count` (when `comment_counts=True`). **`like_count` is `None`** because listings do not include likes. **Shorts from search/Shorts shelves may have `channel`, `channel_title`, `duration` and `duration_text` set to `None`**. Channels in search results are lightweight: `video_count` is often `None` and `links` is `[]`. |
| `video(id)` | Full metadata: `like_count`, `description`, `keywords`, `category`, exact dates, available countries, family-safe/unlisted/embeddable flags, and `captions` when YouTube supplies caption tracks. Live-stream metadata can differ from the search card (see [Videos](#videos)). |
| `channel(id_or_ref)` | Full channel details, including `video_count`, `subscribers`, `thumbnail_url` and `links` from the About/Info panel. Call `yt.channel(search_channel.id)` to expand a lightweight channel from `search_channels()` / `search().channels`. |
| `playlist(id_or_url)` | Playlist metadata and the loaded `videos` (first page, or `limit` videos). |

### Search filters

```python
yt.search(
    "python tutorial",
    type="video",          # "all", "video", "channel", "playlist", "movie", "shorts"
    sort="popularity",     # "relevance", "popularity"
    date="month",          # "hour", "today", "week", "month", "year"
    duration="long",       # "short" (<3 min), "medium" (3–20 min), "long" (>20 min)
    features=["hd", "subtitles", "4k"],   # a single string or an iterable
    include_shorts=False,  # drop Shorts from the results
    limit=25,
)
```

| Filter | Values |
| --- | --- |
| `type` | `all`, `video`, `channel`, `playlist`, `movie`, `shorts` |
| `sort` | `relevance`, `popularity` (aliases: `popular`, `views`, `view_count`, `viewcount`) |
| `date` | `hour`, `today`, `week`, `month`, `year` (aliases: `last_hour`, `this_week`, `this_month`, `this_year`); `all`/`any`/`none`/empty = no date filter |
| `duration` | `short`, `medium`, `long` (aliases: `under_3`, `under_3_minutes`, `3_20`, `3_to_20`, `over_20`, `over_20_minutes`); `all`/`any`/`none`/empty = no duration filter |
| `features` | `hd`, `4k` (alias `uhd`, `four_k`), `subtitles` (alias `cc`, `closed_captions`), `creative_commons`, `3d`, `live`, `purchased`, `360`, `location`, `hdr`, `vr180` |

> `type`, `date` and `duration` all default to no filter, so e.g. `yt.search("lofi", date="all", duration="all")` returns results from any date and any length. Empty strings and `any`/`none` are accepted too.

> **Note:** YouTube removed the upload-date sort from web search. `sort="upload_date"`, `sort="date"` and `sort="rating"` raise `InvalidInputError` with a hint to use the `date=` filter instead.

### Videos

```python
# Accepts an id or almost any YouTube URL (watch, youtu.be, /shorts/, /embed/, /live/).
video = yt.video("https://www.youtube.com/watch?v=QHGrpDSp-1Y")

print(video.title)
print(video.channel_title, video.channel_id, video.channel.handle)
print(video.duration, video.duration_text)      # e.g. 872, "14:32"
print(video.views, video.views_text)            # e.g. 85405, "85,405 views"
print(video.published_at)                       # exact datetime when available
print(video.published_text)                     # e.g. "2 years ago"
print(video.like_count, video.comment_count, video.keywords, video.category)
print(video.description)
print(video.thumbnail_url)
print(video.is_live, video.is_short, video.is_upcoming)
print(video.is_live_content, video.is_family_safe, video.is_unlisted, video.is_embeddable)
print(video.available_countries, video.captions)

# Convenience aliases
video.video_id == video.id
video.seconds == video.duration
video.timestamp == video.duration_text          # "14:32"
video.ago == video.published_text               # "2 years ago"
video.upload_date == video.published_at
video.image == video.thumbnail_url
video.author is video.channel
video.likes == video.like_count
video.genre == video.category.lower()            # "music"
```

A `Video` exposes `url`, `short_url`, `embed_url`, `shorts_url`, `duration_text`, `thumbnail`, `thumbnail_url`, `to_dict()` and more. See [Models](#models).

**Getting the data:** `video()` first asks YouTube's player endpoint. YouTube frequently answers that endpoint with a sign-in/bot check for regular browsers, so if no metadata comes back the public watch page is fetched and its `ytInitialPlayerResponse` / `ytInitialData` blobs are parsed instead. If even the watch page is unavailable, oEmbed metadata (title, author, thumbnail) is returned as a last resort; if everything fails, `VideoUnavailableError` is raised.

Each entry in `video.captions` is a `Caption` with `language_code`, `name`, `kind`, `is_auto_generated` and `url`. Captions are **best-effort**: the parser understands the usual `captionTracks` structures when YouTube includes them, but YouTube's current keyless player/watch responses often omit caption tracks entirely, so `video.captions` may legitimately be `[]`.

**Live streams:** YouTube sometimes reports a running live stream with `lengthSeconds="0"`. `video()` keeps `duration`/`duration_text` as `None` in that case instead of showing `"0:00"`. Search cards for live streams may show a "watching now" count while `video()` reports total views (so the two numbers can differ a lot), and live streams commonly have no `comment_count` (`None`). Upcoming premieres follow the same `duration=None` rule when no length is available.

`video.comment_count` is the number of comments shown by YouTube (large counts are rounded by YouTube, e.g. `"2.4M"` becomes `2400000`). YouTube's search, channel-tab and playlist listings do not include comment counts, so with the default `comment_counts=True` the library fetches each video's watch-next (`/next`) response — one extra request per video, run in parallel — and fills `comment_count` for `video()`, `search()`, `channel_videos()`, `channel_shorts()`, `playlist()` and `related()` results too. Create the client with `TubeSeek(comment_counts=False)` to skip those extra requests (`comment_count` stays `None`). Live/upcoming streams and videos with comments turned off may have no count (`None`).

### Related videos

```python
page = yt.related("QHGrpDSp-1Y", limit=10)   # Page[Video]; Shorts excluded by default
for video in page:
    print(video.title, video.channel_title, video.published_text)

page = yt.related("QHGrpDSp-1Y", include_shorts=True)
```

### Channels

`channel`, `channel_videos`, `channel_shorts` and `channel_playlists` accept:

- a channel id (`UC...`)
- a handle (`@LofiGirl`)
- a channel URL (`https://www.youtube.com/@LofiGirl`, `/channel/UC...`, `/c/Name`, `/user/Name`)
- a plain channel name (`"Lofi Girl"`) — resolved with a channel search

Resolution is validated: handles and URLs must resolve canonically or match an exact handle/title in channel search results; otherwise `channel()` raises `NotFoundError` instead of returning an unrelated channel. Plain names use a channel search with a relevance check (token/compact-name match), so nonsense names raise `NotFoundError`, while valid plain names pick the best matching result.

Search channel results from `search_channels()` or `search().channels` are lightweight (`video_count` is often `None`, `links` is `[]`). Call `yt.channel(channel.id)` for the full details and About links.

`Channel.links` comes from the channel's About/Info panel and is de-duplicated by resolved URL while keeping YouTube's order; domain-only titles are replaced with a readable brand name or the display URL (for example `music.apple.com/...` → `"Apple Music"`, `link.example.com/shop` → `"link.example.com/shop"`).

```python
channel = yt.channel("@LofiGirl")
print(channel.id, channel.title, channel.handle)
print(channel.subscribers, channel.subscribers_text)   # 15800000, "15.8M subscribers"
print(channel.video_count, channel.verified)
print(channel.description, channel.thumbnail_url)

# External links from the channel's About/Info panel ("Links" section)
for link in channel.links:
    print(link.title, link.url, link.display_url)
# ChannelLink(title='Facebook', url='https://www.facebook.com/SGMTunesFB',
#             display_url='facebook.com/SGMTunesFB', favicon_url='https://...')

print(channel.to_dict()["links"])  # JSON-friendly list of link dicts

videos = yt.channel_videos("@LofiGirl", limit=10)      # Page[Video]
shorts = yt.channel_shorts("@LofiGirl", limit=10)      # Page[Video]
playlists = yt.channel_playlists("@LofiGirl", limit=5) # Page[Playlist]

for video in videos:
    print(video.title, video.views_text, video.published_text)
```

### Playlists

```python
# Accepts a playlist id or URL (?list=..., /playlist?list=...).
playlist = yt.playlist("PLD4WCKZfeUfs")
print(playlist.title, playlist.channel_title, playlist.video_count)
print(len(playlist.videos))        # first page (up to ~100 videos)

for video in playlist.videos:
    print(video.index, video.title, video.channel_title)

# Pagination
while playlist.has_more:
    playlist = playlist.next_page()
    for video in playlist.videos:
        print(video.index, video.title)

# Or load a specific number of videos directly
first_10 = yt.playlist("PLD4WCKZfeUfs", limit=10)
```

`playlist(..., limit=N)` returns the first `N` videos. If `N` trims a page that was already fetched, the unreturned videos from that page are kept: the next `playlist.next_page()` returns them first (without another network request), then continues with the following pages. `Playlist.next_page()` returns a new `Playlist` sharing the same metadata.

### Suggestions

```python
yt.suggest("lofi")
# ['lofi', 'lofi coffee shop', 'lofi fireplace', ...]
```

`language=` and `region=` are sent to YouTube's suggestion service as `hl`/`gl`, but YouTube may ignore them and return suggestions in another language (for example English even with `language="si", region="LK"`).

### Async in depth

`AsyncTubeSeek` mirrors `TubeSeek` — same methods, same arguments, same models — just `await` everything.

```python
import asyncio
from tubeseek import AsyncTubeSeek


async def main():
    async with AsyncTubeSeek() as yt:
        results = await yt.search("lofi hip hop", limit=10)

        # Pages are awaitable too
        page = await yt.search("lofi hip hop")
        more = await page.next_page()            # AsyncSearchResults or None
        everything = await page.collect(limit=60)

        video = await yt.video("QHGrpDSp-1Y")
        related = await yt.related("QHGrpDSp-1Y", limit=5)
        channel = await yt.channel("@LofiGirl")
        videos = await yt.channel_videos("@LofiGirl", limit=5)
        playlist = await yt.playlist("PLD4WCKZfeUfs", limit=10)
        more_playlist = await playlist.next_page()   # AsyncPlaylist or None
        suggestions = await yt.suggest("lofi")

        # Run independent requests concurrently
        video, channel, suggestions = await asyncio.gather(
            yt.video("QHGrpDSp-1Y"),
            yt.channel("@LofiGirl"),
            yt.suggest("lofi"),
        )


asyncio.run(main())
```

Async pages are `AsyncPage`, `AsyncSearchResults` and `AsyncPlaylist` — subclasses of the sync models whose `next_page()` is a coroutine that returns `None` when there is nothing left. `AsyncPage` and `AsyncSearchResults` also provide `await page.collect(limit=...)`.

Use `async with AsyncTubeSeek() as yt:` or `await yt.aclose()` to release the underlying `httpx.AsyncClient`.

### Error handling

Every exception inherits from `TubeSeekError`:

```
TubeSeekError
├── InvalidInputError          (also a ValueError)
├── NotFoundError
│   └── VideoUnavailableError
├── HTTPError                  (.status_code, .url)
│   └── RateLimitError
├── NetworkError
└── ParseError
```

```python
from tubeseek import NotFoundError, RateLimitError, TubeSeekError

try:
    video = yt.video("QHGrpDSp-1Y")
except NotFoundError as exc:
    print("Video not found:", exc)
except RateLimitError:
    print("Rate limited — try again later")
except TubeSeekError as exc:
    print(type(exc).__name__, exc)
```

Transient failures (HTTP 429/5xx and network errors) are retried with exponential backoff up to `max_retries` times before an error is raised.

## 📚 API reference

### `TubeSeek` / `AsyncTubeSeek`

| Method | Description |
| --- | --- |
| `search(query, *, type="all", sort="relevance", date=None, duration=None, features=None, limit=None, include_shorts=True)` | Search YouTube. Returns `SearchResults` with `.videos`, `.live`, `.shorts`, `.channels`/`.accounts`, `.playlists`/`.lists` and `.all`. `limit` counts all items in the mixed stream; use `type="video"` and/or `include_shorts=False` to count regular videos. |
| `search_videos(query, **filters)` | Search only regular videos (`type="video"`). Returns `SearchResults` (use `.videos` or iterate); Shorts are included unless `include_shorts=False`. |
| `search_channels(query, *, limit=None)` | Search only channels. Returns `SearchResults` (use `.channels`); channel objects are lightweight — call `channel(id)` for full details. |
| `search_playlists(query, *, limit=None)` | Search only playlists. Returns `SearchResults` (use `.playlists`). |
| `video(video)` | Full details for a video id or URL (player → watch page → oEmbed fallback chain). |
| `related(video, *, limit=None, include_shorts=False)` | Related videos as `Page[Video]`. |
| `channel(channel)` | Channel by id, handle, URL or plain name; validated resolution raises `NotFoundError` for unmatched handles/URLs or nonsense names. |
| `channel_videos(channel, *, limit=None)` | Uploaded videos as `Page[Video]`. |
| `channel_shorts(channel, *, limit=None)` | Uploaded Shorts as `Page[Video]`. |
| `channel_playlists(channel, *, limit=None)` | Public playlists as `Page[Playlist]`. |
| `playlist(playlist, *, limit=None)` | Playlist metadata and videos; leftover videos trimmed by `limit` are kept for `next_page()`. |
| `suggest(query, *, language=None, region=None)` | Autocomplete suggestions as a list of strings. Localization (`language`/`region`) is passed to YouTube but may be ignored by its suggestion service. |

## 🧩 Models

| Model | Key fields |
| --- | --- |
| `Video` | `id` (`video_id`), `title`, `channel` (`author`), `thumbnails`, `duration` (`seconds`), `duration_text` (`timestamp`), `views`, `views_text`, `published_text` (`ago`), `published_at` (`upload_date`), `description`, `is_live`, `is_live_content`, `is_upcoming`, `is_short`, `is_family_safe`, `is_unlisted`, `is_embeddable`, `available_countries`, `captions`, `badges`, `keywords`, `category` (`genre`), `like_count` (`likes`), `comment_count`, `playlist_id`, `index`, `url`, `short_url`, `embed_url`, `shorts_url`, `thumbnail`, `thumbnail_url` (`image`), `channel_id`, `channel_title`, `channel_url` |
| `Channel` | `id`, `title` (`name`), `handle`, `thumbnails`, `description`, `subscribers`, `subscribers_text`, `video_count`, `video_count_text`, `verified`, `links`, `url`, `handle_url`, `thumbnail`, `thumbnail_url` |
| `ChannelLink` | `title` (e.g. `"Facebook"`), `url` (resolved external URL), `display_url` (text shown on YouTube), `favicon_url` |
| `Playlist` | `id` (`list_id`), `title`, `channel` (`author`), `thumbnails`, `video_count` (`size`), `video_count_text`, `views`, `views_text`, `updated_text`, `description`, `videos`, `has_more`, `next_page()`, `url`, `channel_id`, `channel_title`, `thumbnail_url` (`image`) |
| `Thumbnail` | `url`, `width`, `height` |
| `Caption` | `language_code`, `name`, `kind`, `is_auto_generated`, `url` |
| `Page` / `AsyncPage` | List-like over `items`; `continuation`, `estimated`, `has_more`, `next_page()`, `collect()`, `to_dict()` |
| `SearchResults` / `AsyncSearchResults` | `Page` with `.videos`, `.live`, `.shorts`, `.channels`/`.accounts`, `.playlists`/`.lists` and `.all` |

- Pages behave like lists: `len(page)`, `page[0]`, `for item in page`.
- Every model has `to_dict(*, exclude_none=False)` (JSON-friendly: datetimes become ISO strings; `raw` payloads, private and callable fields are omitted):
  - Documented computed properties are included (for example `Video.url`, `short_url`, `embed_url`, `shorts_url`, `video_id`, `seconds`, `timestamp`, `duration_text`, `channel_title`, `channel_url`, `thumbnail_url`; `Channel.name`, `url`, `handle_url`, `thumbnail_url`; `Playlist.url`, `list_id`, `size`, `channel_title`, `thumbnail_url`, `has_more`).
  - Fields whose value is `None` are kept as `null` by default so exported JSON schemas stay stable. Pass `exclude_none=True` for the compact form.
  - `Playlist.to_dict()` excludes the internal pagination `continuation` token; `SearchResults.to_dict()` / `Page.to_dict()` return `items`, `estimated` and `has_more`.
- The original YouTube JSON for an item is available as `.raw` when you need a field that is not modelled.

```python
video_data = video.to_dict()                 # computed + None fields included
video.to_dict(exclude_none=True)             # compact export without null fields
results.to_dict()                            # {"items": [...], "estimated": ..., "has_more": ...}
playlist.to_dict()                           # no "continuation" key
```

### Helpers

```python
from tubeseek import (
    extract_video_id,
    extract_playlist_id,
    parse_channel_ref,
    parse_count,
    parse_duration,
    format_duration,
)

extract_video_id("https://youtu.be/QHGrpDSp-1Y")                      # 'QHGrpDSp-1Y'
extract_playlist_id("https://www.youtube.com/playlist?list=PL...")    # 'PL...'
parse_channel_ref("@LofiGirl")                                        # ('handle', '@LofiGirl')
parse_count("1.2M views")                                             # 1200000
parse_duration("1:05:48")                                             # 3948
format_duration(3948)                                                 # '1:05:48'
```

## ❓ FAQ

**Is this legal / allowed?**
`tubeseek` only requests the same public endpoints your browser uses and does not download videos or bypass logins. You are responsible for complying with YouTube's Terms of Service and applicable laws.

**Why did keyless search stop working?**
YouTube changes its internal response format from time to time. Please open an issue with the query and date — parsers are pure functions in `tubeseek.parsing` and easy to update.

**Why is `sort="date"` rejected?**
YouTube removed upload-date sorting from web search. Use `date="today" | "week" | "month" | "year"` to filter by recency.

**Why is `like_count` `None` in search results / why does a Short have no channel or duration?**
Search and listing responses do not include likes, and Shorts cards may omit the channel and duration. Those fields are populated by `video(id)` where YouTube provides them. See [Listing vs detail](#listing-vs-detail).

**Why is `video.captions` empty?**
Caption tracks are best-effort. YouTube's current keyless player/watch responses frequently omit `captionTracks`; when tracks are present they are parsed into `Caption` objects.

**Why does `channel("@handle")` raise `NotFoundError`?**
The handle or URL could not be verified as that channel (canonical page 404 and no exact handle/title match in channel search). tubeseek no longer returns the first fuzzy search result for an unmatched handle. Plain channel names are still resolved with a relevance-checked channel search.

**Why does `TubeSeek(api_key=...)` or `TubeSeek(backend=...)` raise `TypeError`?**
The API-key / Data API backend was removed in 0.2.0 — everything is keyless now, so those arguments no longer exist. Likewise `trending()` is gone.

**Can I use a proxy?**
Yes — pass `http_client=httpx.Client(proxy="http://...")` (or `httpx.AsyncClient` for async).

**Does it download videos or audio?**
No. `tubeseek` is a metadata and search library.

## 📋 Requirements

- Python 3.9+
- `httpx >= 0.24`
- No API key, account or quota

## 🛠️ Development

```bash
git clone https://github.com/shamikalk/tubeseek
cd tubeseek
pip install -e ".[dev]"
pytest
```

The test suite is fully offline and uses mocked YouTube responses, so no network access is needed. To check every feature against the real YouTube, run `python scripts/live_check.py` from the repository root (no API key needed; exits non-zero if any check fails). See [CONTRIBUTING.md](https://github.com/shamikalk/tubeseek/blob/main/CONTRIBUTING.md) for the project layout and guidelines.

## 🤝 Contributing

Contributions are welcome. For major changes, please open an issue first to discuss what you would like to change.

1. Fork the repository.
2. Create a feature branch: `git checkout -b feature/my-feature`.
3. Add tests for your changes and run `pytest`.
4. Commit your changes.
5. Open a pull request.

## 📄 License

MIT — see [LICENSE](https://github.com/shamikalk/tubeseek/blob/main/LICENSE).

## ⚠️ Disclaimer

`tubeseek` is an unofficial library and is not affiliated with, endorsed by, or sponsored by YouTube or Google. It is intended for educational and personal use. Please respect YouTube's Terms of Service and applicable laws when using it.

## 📬 Contact

- Maintainer:  [**MR.Shamika**](https://github.com/shamikalk)
- Issues: [Click](https://github.com/shamikalk/tubeseek/issues)

🧑‍💻 Built with 💖 by Shamika Harshamal