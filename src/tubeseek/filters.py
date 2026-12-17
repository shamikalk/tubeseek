"""Search filter encoding for YouTube's Innertube ``search`` endpoint.

YouTube expects the ``params`` field of a search request to be a base64-encoded protobuf.
The layout below was decoded from the live web client (2026) and verified against the real
search results — every filter combination is built by hand instead of hard-coding magic strings::

    message SearchParams {
      optional uint32 sort = 1;            // 3 = popularity; relevance is the default (omitted)
      optional Filters filters = 2;
    }
    message Filters {
      optional uint32 upload_date = 1;     // 1 = last hour, 2 = today, 3 = this week, 4 = month, 5 = year
      optional uint32 type = 2;            // 1 = video, 2 = channel, 3 = playlist, 4 = movie, 9 = shorts
      optional uint32 duration = 3;        // 2 = over 20 min, 4 = under 3 min, 5 = 3-20 min
      optional uint32 hd = 4;
      optional uint32 subtitles = 5;
      optional uint32 creative_commons = 6;
      optional uint32 three_d = 7;
      optional uint32 live = 8;
      optional uint32 purchased = 9;
      optional uint32 four_k = 14;
      optional uint32 three_sixty = 15;
      optional uint32 location = 23;
      optional uint32 hdr = 25;
      optional uint32 vr180 = 26;
    }

Note: YouTube removed the "upload date" *sort* from web search; date filtering is now done with
the ``date`` filter (``today`` / ``week`` / ``month`` / ``year``).
"""

from __future__ import annotations

import base64
from typing import Iterable, Optional, Tuple

from .errors import InvalidInputError

SEARCH_TYPES = {
    "all": 0,
    "video": 1,
    "channel": 2,
    "playlist": 3,
    "movie": 4,
    "shorts": 9,
}

SORT_OPTIONS = {
    "relevance": 0,
    "popularity": 3,
}

SORT_ALIASES = {
    "relevance": "relevance",
    "popularity": "popularity",
    "popular": "popularity",
    "views": "popularity",
    "view_count": "popularity",
    "viewcount": "popularity",
}

# Legacy sort names that YouTube no longer honours — rejected with a helpful message.
_REMOVED_SORTS = {
    "upload_date": (
        "sort='upload_date' is no longer supported: YouTube removed upload-date sorting from web "
        "search. Filter by recency instead, e.g. search(..., date='today' | 'week' | 'month' | 'year')."
    ),
    "date": (
        "sort='date' is no longer supported: YouTube removed upload-date sorting from web "
        "search. Filter by recency instead, e.g. search(..., date='today' | 'week' | 'month' | 'year')."
    ),
    "rating": (
        "sort='rating' is no longer supported by YouTube web search. "
        "Use sort='relevance' or sort='popularity'."
    ),
}

# date filter -> inner field 1 value
DATES = {
    "hour": 1,
    "today": 2,
    "week": 3,
    "month": 4,
    "year": 5,
}

DATE_ALIASES = {
    "last_hour": "hour",
    "this_week": "week",
    "this_month": "month",
    "this_year": "year",
}

# Values that explicitly mean "do not filter" (same as omitting the filter / passing None).
NO_FILTER_VALUES = {"", "all", "any", "none", "no_filter"}

# duration filter -> inner field 3 value
DURATIONS = {
    "long": 2,  # over 20 minutes
    "short": 4,  # under 3 minutes
    "medium": 5,  # 3 - 20 minutes
}

DURATION_ALIASES = {
    "under_3": "short",
    "under_3_minutes": "short",
    "3_20": "medium",
    "3_to_20": "medium",
    "over_20": "long",
    "over_20_minutes": "long",
}

# feature name -> (protobuf field number, value)
FEATURES = {
    "hd": (4, 1),
    "subtitles": (5, 1),
    "creative_commons": (6, 1),
    "3d": (7, 1),
    "live": (8, 1),
    "purchased": (9, 1),
    "4k": (14, 1),
    "360": (15, 1),
    "location": (23, 1),
    "hdr": (25, 1),
    "vr180": (26, 1),
}

FEATURE_ALIASES = {
    "cc": "subtitles",
    "closed_captions": "subtitles",
    "creative-commons": "creative_commons",
    "four_k": "4k",
    "uhd": "4k",
    "three_d": "3d",
    "three_sixty": "360",
    "full_hd": "hd",
}


def _encode_varint(value: int) -> bytes:
    if value < 0:
        raise ValueError("varint must be non-negative")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _tag(field_number: int, wire_type: int) -> bytes:
    return _encode_varint((field_number << 3) | wire_type)


def _varint_field(field_number: int, value: int) -> bytes:
    return _tag(field_number, 0) + _encode_varint(value)


def _bytes_field(field_number: int, payload: bytes) -> bytes:
    return _tag(field_number, 2) + _encode_varint(len(payload)) + payload


def normalize_sort(sort: Optional[str]) -> str:
    """Validate ``sort`` and return its canonical name (``"relevance"`` or ``"popularity"``)."""
    name = (sort or "relevance").strip().lower().replace("-", "_").replace(" ", "_")
    if name in _REMOVED_SORTS:
        raise InvalidInputError(_REMOVED_SORTS[name])
    if name not in SORT_ALIASES:
        valid = ", ".join(SORT_OPTIONS)
        raise InvalidInputError(f"Unknown sort option {sort!r}. Valid options: {valid}")
    return SORT_ALIASES[name]


def normalize_type(type: Optional[str]) -> str:
    """Validate ``type`` and return its canonical name."""
    name = (type or "all").strip().lower()
    if name not in SEARCH_TYPES:
        valid = ", ".join(SEARCH_TYPES)
        raise InvalidInputError(f"Unknown search type {type!r}. Valid types: {valid}")
    return name


def normalize_date(date: Optional[str]) -> Optional[str]:
    """Validate the ``date`` filter and return its canonical name.

    ``None``, an empty string, or ``"all"`` / ``"any"`` / ``"none"`` mean "no date filter".
    """
    if date is None:
        return None
    name = str(date).strip().lower().replace("-", "_").replace(" ", "_")
    if name in NO_FILTER_VALUES:
        return None
    name = DATE_ALIASES.get(name, name)
    if name not in DATES:
        valid = ", ".join(DATES)
        raise InvalidInputError(
            f"Unknown date filter {date!r}. Valid values: {valid} (or 'all' for no filter)"
        )
    return name


def normalize_duration(duration: Optional[str]) -> Optional[str]:
    """Validate the ``duration`` filter and return its canonical name.

    ``None``, an empty string, or ``"all"`` / ``"any"`` / ``"none"`` mean "no duration filter".
    """
    if duration is None:
        return None
    name = str(duration).strip().lower().replace("-", "_").replace(" ", "_")
    if name in NO_FILTER_VALUES:
        return None
    name = DURATION_ALIASES.get(name, name)
    if name not in DURATIONS:
        valid = ", ".join(DURATIONS)
        raise InvalidInputError(
            f"Unknown duration filter {duration!r}. Valid values: {valid} (or 'all' for no filter)"
        )
    return name


def _normalise_features(features: Optional[Iterable[str]]) -> Iterable[Tuple[int, int]]:
    if features is None:
        return []
    if isinstance(features, str):
        features = [features]
    seen = set()
    fields: list = []
    for feature in features:
        name = str(feature).strip().lower().replace("-", "_").replace(" ", "_")
        name = FEATURE_ALIASES.get(name, name)
        if name not in FEATURES:
            valid = ", ".join(sorted(FEATURES))
            raise InvalidInputError(f"Unknown search feature {feature!r}. Valid features: {valid}")
        field = FEATURES[name]
        if field not in seen:
            seen.add(field)
            fields.append(field)
    return sorted(fields)


def encode_search_params(
    *,
    type: str = "all",
    sort: str = "relevance",
    date: Optional[str] = None,
    duration: Optional[str] = None,
    features: Optional[Iterable[str]] = None,
) -> Optional[str]:
    """Encode search filters into the base64 ``params`` string YouTube expects.

    Returns ``None`` when no filter is active (i.e. a plain, unfiltered search).
    """
    type_code = SEARCH_TYPES[normalize_type(type)]
    sort_code = SORT_OPTIONS[normalize_sort(sort)]
    date_name = normalize_date(date)
    duration_name = normalize_duration(duration)
    feature_fields = _normalise_features(features)

    filters = bytearray()
    if date_name:
        filters += _varint_field(1, DATES[date_name])
    if type_code:
        filters += _varint_field(2, type_code)
    if duration_name:
        filters += _varint_field(3, DURATIONS[duration_name])
    for field_number, value in feature_fields:
        filters += _varint_field(field_number, value)

    outer = bytearray()
    if sort_code:
        outer += _varint_field(1, sort_code)
    if filters:
        outer += _bytes_field(2, bytes(filters))

    if not outer:
        return None
    return base64.b64encode(bytes(outer)).decode("ascii")
