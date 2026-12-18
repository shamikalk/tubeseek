# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.1] - 2026-12-18

Developer-feedback release: fixes pagination data loss, JSON export gaps, channel validation,
caption handling, live durations and documentation mismatches.

### Added

- `Page.to_dict()` / `SearchResults.to_dict()` returning `items`, `estimated` and `has_more`;
  `SearchResults` and `Page` now export like every other model.
- `to_dict(*, exclude_none=False)` on all models, plus computed properties in exported
  dictionaries. `None` fields are retained by default so JSON schemas stay stable; pass
  `exclude_none=True` for the previous compact output.
- `scripts/live_check.py` now also checks playlist `limit` + `next_page()` leftovers,
  strict channel resolution, `to_dict()` completeness and channel link quality.

### Changed

- README now documents `limit` on `search()` as counting all mixed items (videos, Shorts,
  channels, playlists) and points to `type="video"` / `search_videos(..., include_shorts=False)`
  for counting regular videos. `search_videos()`, `search_channels()` and `search_playlists()`
  return types are explicit.
- Added a README "Listing vs detail" table: search listings have no likes, Shorts cards may
  omit channel/duration, search channel results are lightweight (`video_count=None`, `links=[]`)
  and search groups can be empty; call `video(id)` / `channel(id)` for full metadata.
- Captions documentation is now honest: caption parsing is best-effort and `video.captions`
  may be empty because current keyless player/watch responses often omit caption tracks.
  The parser now handles nested/variant `captionTracks` shapes and de-duplicates tracks.
- Live/upcoming streams that report `lengthSeconds="0"` expose `duration=None` and
  `duration_text=None` instead of `"0:00"`; README explains search "watching now" vs
  `video()` total-view differences.
- Channel lookup documentation explains strict validation: handles/URLs must resolve
  canonically or match an exact handle/title, and plain names use a relevance-checked search.
- Channel links are de-duplicated by resolved URL (ignoring `www.`/trailing slash), preserve
  order, and replace domain-only titles with brand names or prettified display URLs.
- README notes YouTube's suggestion service may ignore `language=`/`region=` (`hl`/`gl`).

### Fixed

- `playlist(..., limit=N).next_page()` no longer skips videos trimmed from fetched pages
  (sync and async): leftover videos from the fetched page are returned first, without another
  request, before the following continuation page.
- `Video.to_dict()` now includes all documented computed fields (`url`, `short_url`,
  `embed_url`, `shorts_url`, `video_id`, `seconds`, `timestamp`, `ago`, `image`, `author`,
  `likes`, `genre`, `channel_id`, `channel_title`, `channel_url`, `thumbnail`,
  `thumbnail_url`, `duration_text`), and `Channel` / `Playlist` include their computed fields.
  `Playlist.to_dict()` no longer leaks the internal `continuation` pagination token.
- Invalid `@handle` / URL channel references (and nonsense plain names) now raise
  `NotFoundError` instead of returning an unrelated channel from a fuzzy search; fallback
  search only accepts exact handle/title matches.
- Playlist `limit` + pagination now matches the documented behavior in both sync and async
  clients.

## [0.2.0] - 2026-12-17

Big refactor: `tubeseek` is now fully keyless (no YouTube API key at all), with grouped
search results and complete single-video metadata.

### Added

- Grouped search result collections on `SearchResults`: `.videos`, `.live`, `.shorts`,
  `.channels` (alias `.accounts`), `.playlists` (alias `.lists`) and `.all`.
- Complete single-video metadata from `video(id)`: caption tracks (`Caption` model and
  `Video.captions`), available countries, family-safe / unlisted / embeddable flags, owner
  handle, live-content flags and more.
- Convenience aliases: `Video.video_id`, `.seconds`, `.timestamp`, `.ago`,
  `.upload_date`, `.image`, `.author`, `.likes`, `.genre`, `.channel_url`;
  `Channel.name`; `Playlist.list_id`, `.author`, `.image`, `.size`.
- Watch-page fallback for `video(id)` — when YouTube's player endpoint asks for a sign-in
  (bot check), the public watch page (`ytInitialPlayerResponse` / `ytInitialData`) is parsed,
  then oEmbed metadata as a last resort.
- New parsing helpers: `parse_watch_page`, `parse_watch_initial_data`,
  `extract_json_assignment`; expanded `parse_player` (handles, captions, countries, flags).
- Channel external links: `Channel.links` (list of `ChannelLink(title, url, display_url, favicon_url)`)
  parsed from the channel's About/Info panel ("Links" section — Facebook, Instagram, TikTok, ...),
  with a fallback to the home response's `microformat` `sameAs` URLs when the About panel is unavailable.
- Video comment counts: `Video.comment_count` (number of comments, parsed from YouTube's
  watch-next `/next` comments entry point / panel; `"2.4M"` style text becomes `2400000`).
  Filled for `video()` and, via one extra `/next` request per video (in parallel), for videos
  from `search()`, `channel_videos()`, `channel_shorts()`, `playlist()` and `related()`;
  pass `comment_counts=False` to `TubeSeek` / `AsyncTubeSeek` to skip the extra requests.
- `scripts/live_check.py` — an end-to-end self-check against real YouTube covering search,
  filters, pagination, videos, related, channels, playlists, suggestions, errors and both
  sync and async clients.

### Removed

- The official YouTube Data API v3 backend and every API-key option: `api_key`, `backend`,
  `trending()`, `enrich=` arguments, `_dataapi.py`, `examples/data_api.py` and the
  API-related exceptions (`ConfigurationError`, `APIError`, `QuotaExceededError`,
  `InvalidAPIKeyError`, `BackendNotSupportedError`). Everything is keyless and there is no
  quota or backend switch.

### Changed

- `date=` and `duration=` filters accept `"all"`, `"any"`, `"none"` or an empty string as
  "no filter" (same as `None`), so unfiltered searches can pass `date="all", duration="all"`
  and results from any date and any length are returned.
- README, examples and docs rewritten for the keyless API (no API-key or backend
  documentation).
- Includes the documentation and CI refresh originally prepared as 0.1.1: refreshed README
  layout (centered header and logo, section emojis, API reference, FAQ, requirements,
  disclaimer and contact), Ubuntu 24.04 test pin for Python 3.9, macOS CI jobs removed and
  updated GitHub Actions (`checkout@v5`, `setup-python@v6`).

### Fixed

- `playlist()` now raises `NotFoundError` with a clear message when YouTube rejects the
  playlist id with HTTP 400/404 (for example a truncated or invalid id) instead of a raw
  `HTTPError`.

## [0.1.0] - 2026-12-16

Initial release.

### Added

- `TubeSeek` (synchronous) and `AsyncTubeSeek` (asynchronous) clients.
- Keyless search via YouTube's public Innertube endpoints — no API key required.
- `search()` with filters for type (`all`, `video`, `channel`, `playlist`, `movie`,
  `shorts`), sort (`relevance`, `popularity`), upload date (`hour`, `today`, `week`,
  `month`, `year`), duration (`short`, `medium`, `long`) and features (`hd`, `4k`,
  `subtitles`, `creative_commons`, `3d`, `live`, `purchased`, `360`, `location`,
  `hdr`, `vr180`).
- `search_videos()`, `search_channels()`, `search_playlists()` helpers.
- `video()` with full details (description, keywords, exact dates, views, likes,
  category) and oEmbed fallback for limited videos.
- `related()` related videos with pagination.
- `channel()`, `channel_videos()`, `channel_shorts()`, `channel_playlists()` —
  accepts channel ids, handles, URLs and plain names.
- `playlist()` with paginated videos.
- `suggest()` autocomplete suggestions.
- Pagination helpers on every list result: `next_page()`, `has_more`,
  `collect(limit=...)` and automatic `limit=` expansion.
- Typed data models (`Video`, `Channel`, `Playlist`, `Thumbnail`, `Page`,
  `SearchResults`) with `to_dict()` and URL helpers; async variants `AsyncPage`,
  `AsyncSearchResults`, `AsyncPlaylist`.
- Documented exception hierarchy under `TubeSeekError`, with automatic retries
  and exponential backoff for transient failures.
- Helper functions: `extract_video_id`, `extract_playlist_id`,
  `parse_channel_ref`, `parse_count`, `parse_duration`, `format_duration`.
- Full type hints (`py.typed`) and support for Python 3.9+.

[0.2.1]: https://github.com/shamikalk/tubeseek/releases/tag/v0.2.1
[0.2.0]: https://github.com/shamikalk/tubeseek/releases/tag/v0.2.0
[0.1.0]: https://github.com/shamikalk/tubeseek/releases/tag/v0.1.0
