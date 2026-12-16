<div align="center">
    <img src="./assets/tubeseek-logo.png" width="450" alt="tubeseek logo">
    <h1>tubeseek</h1>
</div>

**Search YouTube without an API key.** Videos, channels, playlists, Shorts, suggestions, related videos and more — from Python, with an optional official Data API v3 backend when you have a key.

[![PyPI version](https://img.shields.io/pypi/v/tubeseek.svg)](https://pypi.org/project/tubeseek/)
[![Python versions](https://img.shields.io/pypi/pyversions/tubeseek.svg)](https://pypi.org/project/tubeseek/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/shamikalk/tubeseek/actions/workflows/ci.yml/badge.svg)](https://github.com/shamikalk/tubeseek/actions/workflows/ci.yml)

---

## Features

- **No API key required** — talks to YouTube's public web (Innertube) endpoints by default.
- **Optional Data API v3 backend** — pass `api_key="..."` to use the official API for search, videos, channels, playlists and trending.
- **Everything you need to search YouTube**
  - `search()` with filters: type, sort, upload date, duration and features (HD, 4K, subtitles, live, HDR, …)
  - `search_videos()`, `search_channels()`, `search_playlists()`
  - `video()` — full details: description, keywords, exact dates, views, likes, category
  - `related()` — related videos
  - `channel()`, `channel_videos()`, `channel_shorts()`, `channel_playlists()`
  - `playlist()` — playlist metadata and paginated videos
  - `suggest()` — autocomplete suggestions
  - `trending()` — most popular videos (Data API backend only)
- **Sync and async** — `TubeSeek` and `AsyncTubeSeek` with the same methods and models.
- **Pagination built in** — every list result supports `next_page()`, `has_more`, `collect(limit=...)` or an automatic `limit=`.
- **Typed** — full type hints, ships `py.typed`.
- **Only one dependency** — [`httpx`](https://www.python-httpx.org/). No regex scraping of HTML, no Selenium, no headless browser.
- **Clean errors** — a small, documented exception hierarchy instead of raw HTTP errors.
- **Sync + async, Python 3.9+**.

## Installation

```bash
pip install tubeseek
```

With development tools (pytest, build, twine):

```bash
pip install "tubeseek[dev]"
```

## Quick start

```python
from tubeseek import TubeSeek

yt = TubeSeek()  # no API key needed
results = yt.search("lofi hip hop", limit=10)

for video in results.videos:
    print(video.title, "—", video.channel_title, "—", video.duration_text, "—", video.url)

print(len(results.shorts), "Shorts,", len(results.channels), "channels,", len(results.playlists), "playlists")
```

`TubeSeek` holds an `httpx.Client`, so use it as a context manager (or call `close()`) to release connections:

```python
with TubeSeek() as yt:
    results = yt.search("python tutorial", date="month", duration="long", limit=20)
```

All clients accept:

| Argument | Default | Description |
| --- | --- | --- |
| `api_key` | `None` | YouTube Data API v3 key. Switches the backend to `dataapi` when given. |
| `backend` | `"auto"` | `"auto"`, `"innertube"` (keyless) or `"dataapi"` (requires `api_key`). |
| `language` | `"en"` | Content language (`hl`), e.g. `"en"`, `"si"`, `"ja"`. |
| `region` | `"US"` | Content region (`gl`), e.g. `"US"`, `"LK"`, `"GB"`. |
| `timeout` | `10.0` | Per-request timeout in seconds. |
| `max_retries` | `3` | Retries for transient failures (5xx, 429, network errors). |
| `retry_backoff` | `0.5` | Base delay in seconds for exponential backoff. |
| `user_agent` | Chrome UA | Override the `User-Agent` header. |
| `http_client` | `None` | Custom `httpx.Client` (or `httpx.AsyncClient`) — useful for proxies and tests. |

## Usage

### Search

```python
from tubeseek import TubeSeek

yt = TubeSeek(language="en", region="US")

# First page (~20 results); call .next_page() for more.
page = yt.search("lofi hip hop")
print(page.has_more)
more = page.next_page()          # SearchResults or None

# Automatically paginate up to N results.
top = yt.search("lofi hip hop", limit=50)
for video in top.videos:         # regular videos (Shorts are in .shorts)
    print(video.title, video.views, video.published_text)

# Collect everything from an existing page.
everything = page.collect(limit=100)   # list of Video / Channel / Playlist

# Dedicated helpers
videos = yt.search_videos("python tutorial", sort="popularity", limit=5)
channels = yt.search_channels("lofi girl", limit=3)
playlists = yt.search_playlists("lofi", limit=3)

# Mixed results: iterate directly or use typed accessors.
for item in yt.search("rust programming", limit=10):
    print(type(item).__name__, item.title)
```

#### Search filters

```python
yt.search(
    "python tutorial",
    type="video",          # "all", "video", "channel", "playlist", "movie", "shorts"
    sort="popularity",     # "relevance", "popularity" (aliases: popular, views, view_count)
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
| `date` | `hour`, `today`, `week`, `month`, `year` (aliases: `last_hour`, `this_week`, `this_month`, `this_year`) |
| `duration` | `short`, `medium`, `long` (aliases: `under_3`, `under_3_minutes`, `3_20`, `3_to_20`, `over_20`, `over_20_minutes`) |
| `features` | `hd`, `4k` (alias `uhd`, `four_k`), `subtitles` (alias `cc`, `closed_captions`), `creative_commons`, `3d`, `live`, `purchased`, `360`, `location`, `hdr`, `vr180` |

> **Note:** YouTube removed the *upload date* sort from web search. `sort="upload_date"`, `sort="date"` and `sort="rating"` raise `InvalidInputError` with a hint to use the `date=` filter instead.

### Videos

```python
# Accepts an id or almost any YouTube URL (watch, youtu.be, /shorts/, /embed/, /live/).
video = yt.video("https://www.youtube.com/watch?v=QHGrpDSp-1Y")

print(video.title)
print(video.channel_title, video.channel_id)
print(video.duration, video.duration_text)      # 213, "3:33"
print(video.views, video.views_text)            # 1847246768, "1.8B views"
print(video.published_at)                       # exact datetime when available
print(video.published_text)                     # "17 years ago"
print(video.like_count, video.keywords, video.category)
print(video.description)
print(video.thumbnail_url)
print(video.is_live, video.is_short, video.is_upcoming)
```

A `Video` exposes `url` (watch URL), `short_url` (`youtu.be/ID`), `embed_url`, `shorts_url`, `duration_text`, `thumbnail` / `thumbnail_url`, `to_dict()` and more. See [Models](#models).

### Related videos

```python
page = yt.related("QHGrpDSp-1Y", limit=10)   # Page[Video]; Shorts excluded by default
for video in page:
    print(video.title, video.channel_title, video.published_text)

page = yt.related("QHGrpDSp-1Y", include_shorts=True)
```

### Channels

`channel` / `channel_videos` / `channel_shorts` / `channel_playlists` accept:

- a channel id (`UC...`)
- a handle (`@LofiGirl`)
- a channel URL (`https://www.youtube.com/@LofiGirl`, `/channel/UC...`, `/c/Name`, `/user/Name`)
- a plain channel name (`"Lofi Girl"`) — resolved with a channel search

```python
channel = yt.channel("@LofiGirl")
print(channel.id, channel.title, channel.handle)
print(channel.subscribers, channel.subscribers_text)   # 15800000, "15.8M subscribers"
print(channel.video_count, channel.verified)
print(channel.description, channel.thumbnail_url)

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
print(len(playlist.videos))        # first page (~100 keyless / 50 Data API)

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

### Suggestions

```python
yt.suggest("lofi")
# ['lofi', 'lofi coffee shop', 'lofi fireplace', ...]
```

### Trending (Data API backend only)

YouTube retired the keyless Trending feed, so `trending()` requires the official API:

```python
yt = TubeSeek(api_key="YOUR_API_KEY", region="LK")
for video in yt.trending(limit=20):
    print(video.title, video.channel_title, video.views)

yt.trending()  # without a key -> BackendNotSupportedError
```

### Async

`AsyncTubeSeek` mirrors `TubeSeek` — same methods, same arguments, same models — just `await` everything.

```python
import asyncio
from tubeseek import AsyncTubeSeek


async def main():
    async with AsyncTubeSeek() as yt:
        results = await yt.search("lofi hip hop", limit=10)
        for video in results.videos:
            print(video.title, video.url)

        # Pages are awaitable too
        page = await yt.search("lofi hip hop")
        more = await page.next_page()          # AsyncSearchResults or None
        everything = await page.collect(limit=60)

        video = await yt.video("QHGrpDSp-1Y")
        related = await yt.related("QHGrpDSp-1Y", limit=5)
        channel = await yt.channel("@LofiGirl")
        videos = await yt.channel_videos("@LofiGirl", limit=5)
        playlist = await yt.playlist("PLD4WCKZfeUfs", limit=10)
        more_playlist = await playlist.next_page()   # AsyncPlaylist or None
        suggestions = await yt.suggest("lofi")

        # Run independent requests concurrently
        v, c, s = await asyncio.gather(
            yt.video("QHGrpDSp-1Y"),
            yt.channel("@LofiGirl"),
            yt.suggest("lofi"),
        )


asyncio.run(main())
```

Async pages are `AsyncPage`, `AsyncSearchResults` and `AsyncPlaylist` — subclasses of the sync models whose `next_page()` is a coroutine that returns `None` when there is nothing left. `AsyncPage` and `AsyncSearchResults` also provide `await page.collect(limit=...)`.

Use `async with AsyncTubeSeek() as yt:` or `await yt.aclose()` to release the underlying `httpx.AsyncClient`.

### Data API backend

Pass `api_key=...` to use the official YouTube Data API v3. The keyless helper endpoints (suggestions, related videos, channel tabs) keep using Innertube because the Data API has no equivalent.

```python
from tubeseek import TubeSeek

yt = TubeSeek(api_key="YOUR_API_KEY")       # backend becomes "dataapi"

results = yt.search("lofi", date="week", limit=25)
video = yt.video("QHGrpDSp-1Y")
channel = yt.channel("@LofiGirl")
playlist = yt.playlist("PLD4WCKZfeUfs", limit=50)
trending = yt.trending(region="US", limit=20)
```

Differences you should know about:

- `search()` supports `type`, `sort`, `date`, `duration` and a subset of `features` (`live`, `hd`/`4k`); unsupported feature filters are ignored by the API. Results are filtered client-side for consistency where possible.
- `enrich=True` (default) fetches durations, exact view counts, likes and keywords for videos with one cheap `videos.list` call.
- `playlist()` loads videos 50 at a time (API limit) rather than ~100.
- `trending()` only works on this backend.
- Quota, invalid key and rate limit errors are mapped to `QuotaExceededError`, `InvalidAPIKeyError` and `RateLimitError`.

To force the keyless backend even when you have a key (e.g. to avoid quota), use `TubeSeek(api_key="...", backend="innertube")`.

### Errors

Every exception inherits from `TubeSeekError`:

```
TubeSeekError
├── InvalidInputError          (also a ValueError)
├── ConfigurationError
├── NotFoundError
│   └── VideoUnavailableError
├── HTTPError                  (.status_code, .url)
│   └── RateLimitError
├── NetworkError
├── ParseError
├── APIError                   (.status_code, .reason)
│   ├── QuotaExceededError
│   └── InvalidAPIKeyError
└── BackendNotSupportedError
```

```python
from tubeseek import TubeSeek, NotFoundError, RateLimitError, TubeSeekError

try:
    video = yt.video("QHGrpDSp-1Y")
except TubeSeekError as exc:
    print(type(exc).__name__, exc)
```

Transient failures (HTTP 429/5xx and network errors) are retried with exponential backoff up to `max_retries` times before an error is raised.

### Models

| Model | Key fields |
| --- | --- |
| `Video` | `id`, `title`, `channel` (`Channel`), `thumbnails`, `duration` (seconds), `duration_text`, `views`, `views_text`, `published_text`, `published_at` (datetime), `description`, `is_live`, `is_upcoming`, `is_short`, `badges`, `keywords`, `category`, `like_count`, `playlist_id`, `index`, `url`, `short_url`, `embed_url`, `shorts_url`, `thumbnail`, `thumbnail_url`, `channel_id`, `channel_title` |
| `Channel` | `id`, `title`, `handle`, `thumbnails`, `description`, `subscribers`, `subscribers_text`, `video_count`, `video_count_text`, `verified`, `url`, `handle_url`, `thumbnail`, `thumbnail_url` |
| `Playlist` | `id`, `title`, `channel`, `thumbnails`, `video_count`, `video_count_text`, `views`, `views_text`, `updated_text`, `description`, `videos`, `has_more`, `next_page()`, `url`, `channel_id`, `channel_title`, `thumbnail_url` |
| `Thumbnail` | `url`, `width`, `height` |
| `Page` / `AsyncPage` | list-like over `items`; `continuation`, `estimated`, `has_more`, `next_page()`, `collect()` |
| `SearchResults` / `AsyncSearchResults` | `Page` with `.videos`, `.shorts`, `.channels`, `.playlists` |

- Pages behave like lists: `len(page)`, `page[0]`, `for item in page`.
- Every model has `to_dict()` (JSON-friendly: datetimes become ISO strings; `raw` payloads, private and callable fields are omitted).
- The original YouTube JSON for an item is available as `.raw` when you need a field that is not modelled.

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

extract_video_id("https://youtu.be/QHGrpDSp-1Y")              # 'QHGrpDSp-1Y'
extract_playlist_id("https://www.youtube.com/playlist?list=PL...")  # 'PL...'
parse_channel_ref("@LofiGirl")                                 # ('handle', '@LofiGirl')
parse_count("1.2M views")                                      # 1200000
parse_duration("1:05:48")                                      # 3948
format_duration(3948)                                          # '1:05:48'
```

### Backends at a glance

| Feature | Keyless (`innertube`) | Data API v3 (`dataapi`) |
| --- | --- | --- |
| API key | Not needed | Required |
| Quota | None | 10,000 units/day by default |
| `search` | Yes (all filters) | Yes (most filters; features approximated) |
| `video` | Yes (+ oEmbed fallback) | Yes |
| `related` | Yes | Keyless fallback |
| `channel`, tabs | Yes | Yes for `channel()`; tabs keyless |
| `playlist` | Yes (~100 videos/page) | Yes (50 videos/page) |
| `suggest` | Yes | Yes (keyless) |
| `trending` | No (`BackendNotSupportedError`) | Yes |

## FAQ

**Is this legal / allowed?**
`tubeseek` only requests the same public endpoints your browser uses and does not download videos or bypass logins. You are responsible for complying with YouTube's Terms of Service and applicable laws. For commercial or high-volume use, prefer the official Data API backend.

**Why did keyless search stop working?**
YouTube changes its internal response format from time to time. Please open an issue with the query and date — parsers are pure functions in `tubeseek.parsing` and easy to update.

**Why is `sort="date"` rejected?**
YouTube removed upload-date sorting from web search. Use `date="today" | "week" | "month" | "year"` to filter by recency.

**Why does `trending()` raise `BackendNotSupportedError`?**
YouTube retired the keyless Trending feed. Use the Data API backend (`TubeSeek(api_key=...)`) for `trending()`.

**Can I use a proxy?**
Yes — pass `http_client=httpx.Client(proxy="http://...")` (or `httpx.AsyncClient` for async).

**Does it download videos or audio?**
No. `tubeseek` is a metadata and search library.

## Development

```bash
git clone https://github.com/shamikalk/tubeseek
cd tubeseek
pip install -e ".[dev]"
pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## License

MIT — see [LICENSE](LICENSE).
