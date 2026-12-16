# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1] - 2026-12-16

Documentation and CI release — no library code changes.

### Changed

- Refreshed README layout: centered header and logo, section emojis, API reference table, FAQ, requirements, disclaimer and contact sections.
- CI: Linux tests pinned to Ubuntu 24.04 (Python 3.9 builds are not available for Ubuntu 26.04) and macOS jobs removed to avoid runner queue cancellations.
- Updated GitHub Actions (`checkout@v5`, `setup-python@v6`).

## [0.1.0] - 2026-12-16

Initial release.

### Added

- `TubeSeek` (synchronous) and `AsyncTubeSeek` (asynchronous) clients.
- Keyless search via YouTube's public Innertube endpoints — no API key required.
- Optional official YouTube Data API v3 backend when `api_key` is supplied.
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
- `trending()` most popular videos (Data API backend only; YouTube retired the
  keyless Trending feed).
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

[0.1.1]: https://github.com/shamikalk/tubeseek/releases/tag/v0.1.1
[0.1.0]: https://github.com/shamikalk/tubeseek/releases/tag/v0.1.0
