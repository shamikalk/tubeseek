#This file generate  by AI
import base64

import pytest

from tubeseek.errors import InvalidInputError
from tubeseek.filters import (
    DATES,
    DURATIONS,
    FEATURES,
    SEARCH_TYPES,
    SORT_OPTIONS,
    _encode_varint,
    encode_search_params,
    normalize_date,
    normalize_duration,
    normalize_sort,
    normalize_type,
)


def _read_varint(data: bytes, pos: int):
    result = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def _decode_message(data: bytes) -> dict:
    """Minimal protobuf decoder for varint / length-delimited fields -> {field: [values]}."""
    fields: dict = {}
    pos = 0
    while pos < len(data):
        tag, pos = _read_varint(data, pos)
        field_number, wire_type = tag >> 3, tag & 7
        if wire_type == 0:
            value, pos = _read_varint(data, pos)
        elif wire_type == 2:
            length, pos = _read_varint(data, pos)
            value = data[pos : pos + length]
            pos += length
        else:  # pragma: no cover - the encoder never emits other wire types
            raise AssertionError(f"unexpected wire type {wire_type}")
        fields.setdefault(field_number, []).append(value)
    return fields


def decode_params(params: str) -> dict:
    """Decode a ``params`` string into ``{"sort": int, "filters": {field_number: value}}``."""
    outer = _decode_message(base64.b64decode(params))
    result = {"sort": outer.get(1, [0])[0], "filters": {}}
    for payload in outer.get(2, []):
        for field_number, values in _decode_message(payload).items():
            result["filters"][field_number] = values[0]
    return result


# --------------------------------------------------------------------------- varint helpers


def test_encode_varint():
    assert _encode_varint(0) == b"\x00"
    assert _encode_varint(1) == b"\x01"
    assert _encode_varint(127) == b"\x7f"
    assert _encode_varint(128) == b"\x80\x01"
    assert _encode_varint(300) == b"\xac\x02"
    with pytest.raises(ValueError):
        _encode_varint(-1)


# --------------------------------------------------------------------------- normalizers


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "relevance"),
        ("relevance", "relevance"),
        (" Relevance ", "relevance"),
        ("popularity", "popularity"),
        ("popular", "popularity"),
        ("views", "popularity"),
        ("view_count", "popularity"),
        ("view-count", "popularity"),
        ("view count", "popularity"),
        ("viewcount", "popularity"),
    ],
)
def test_normalize_sort(value, expected):
    assert normalize_sort(value) == expected


@pytest.mark.parametrize("value", ["upload_date", "date", "rating", "newest", "oldest"])
def test_normalize_sort_rejects_unknown_and_removed(value):
    with pytest.raises(InvalidInputError) as excinfo:
        normalize_sort(value)
    message = str(excinfo.value)
    if value in ("upload_date", "date"):
        assert "date=" in message
    elif value == "rating":
        assert "relevance" in message


@pytest.mark.parametrize("value", list(SEARCH_TYPES))
def test_normalize_type_all_valid(value):
    assert normalize_type(value) == value
    assert normalize_type(f" {value.upper()} ") == value


def test_normalize_type_defaults_to_all():
    assert normalize_type(None) == "all"
    with pytest.raises(InvalidInputError):
        normalize_type("movies")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("hour", "hour"),
        ("today", "today"),
        ("week", "week"),
        ("month", "month"),
        ("year", "year"),
        ("last_hour", "hour"),
        ("this_week", "week"),
        ("this-week", "week"),
        ("This Month", "month"),
        ("this_year", "year"),
        ("", None),
        ("all", None),
        ("ALL", None),
        ("any", None),
        ("none", None),
    ],
)
def test_normalize_date(value, expected):
    assert normalize_date(value) == expected


def test_normalize_date_rejects_unknown():
    with pytest.raises(InvalidInputError) as excinfo:
        normalize_date("yesterday")
    assert "today" in str(excinfo.value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("short", "short"),
        ("medium", "medium"),
        ("long", "long"),
        ("under_3", "short"),
        ("under_3_minutes", "short"),
        ("under-3", "short"),
        ("3_20", "medium"),
        ("3_to_20", "medium"),
        ("over_20", "long"),
        ("over_20_minutes", "long"),
        ("LONG", "long"),
        ("", None),
        ("all", None),
        ("ALL", None),
        ("any", None),
        ("none", None),
    ],
)
def test_normalize_duration(value, expected):
    assert normalize_duration(value) == expected


def test_normalize_duration_rejects_unknown():
    with pytest.raises(InvalidInputError) as excinfo:
        normalize_duration("epic")
    assert "short" in str(excinfo.value)


# --------------------------------------------------------------------------- encoding


def test_empty_and_default_search_has_no_params():
    assert encode_search_params() is None
    assert encode_search_params(type="all", sort="relevance") is None
    assert encode_search_params(type="all", sort="relevance", features=[]) is None
    assert encode_search_params(date="all", duration="all") is None
    assert encode_search_params(date="any", duration="none") is None
    assert encode_search_params(date="", duration="") is None


def test_sort_only_popularity():
    params = encode_search_params(sort="popularity")
    assert params == "CAM="
    assert decode_params(params) == {"sort": 3, "filters": {}}


@pytest.mark.parametrize(
    ("type_name", "code"),
    [("video", 1), ("channel", 2), ("playlist", 3), ("movie", 4), ("shorts", 9)],
)
def test_type_filter_encoding(type_name, code):
    params = encode_search_params(type=type_name)
    assert decode_params(params) == {"sort": 0, "filters": {2: code}}


@pytest.mark.parametrize(
    ("date_name", "code"),
    [("hour", 1), ("today", 2), ("week", 3), ("month", 4), ("year", 5)],
)
def test_date_filter_encoding(date_name, code):
    params = encode_search_params(date=date_name)
    assert decode_params(params) == {"sort": 0, "filters": {1: code}}


@pytest.mark.parametrize(("duration_name", "code"), [("long", 2), ("short", 4), ("medium", 5)])
def test_duration_filter_encoding(duration_name, code):
    params = encode_search_params(duration=duration_name)
    assert decode_params(params) == {"sort": 0, "filters": {3: code}}


@pytest.mark.parametrize(
    ("feature", "expected_field"),
    [
        ("hd", 4),
        ("full_hd", 4),
        ("subtitles", 5),
        ("cc", 5),
        ("closed_captions", 5),
        ("creative_commons", 6),
        ("creative-commons", 6),
        ("3d", 7),
        ("three_d", 7),
        ("live", 8),
        ("purchased", 9),
        ("4k", 14),
        ("four_k", 14),
        ("uhd", 14),
        ("360", 15),
        ("three_sixty", 15),
        ("location", 23),
        ("hdr", 25),
        ("vr180", 26),
    ],
)
def test_feature_filter_encoding(feature, expected_field):
    params = encode_search_params(features=[feature])
    assert decode_params(params) == {"sort": 0, "filters": {expected_field: 1}}


def test_features_accepts_a_single_string_and_deduplicates():
    params = encode_search_params(features="hd")
    assert decode_params(params)["filters"] == {4: 1}

    params = encode_search_params(features=["4k", "hd", "four_k", "HD", "live"])
    assert decode_params(params)["filters"] == {4: 1, 8: 1, 14: 1}

    # Every known feature can be combined at once.
    params = encode_search_params(features=list(FEATURES))
    assert decode_params(params)["filters"] == {field: 1 for field, _ in FEATURES.values()}


def test_unknown_feature_is_rejected():
    with pytest.raises(InvalidInputError) as excinfo:
        encode_search_params(features=["8k"])
    assert "hd" in str(excinfo.value)


def test_combined_filters():
    params = encode_search_params(
        type="video",
        sort="views",
        date="week",
        duration="short",
        features=["hd", "4k"],
    )
    assert decode_params(params) == {
        "sort": 3,
        "filters": {1: DATES["week"], 2: SEARCH_TYPES["video"], 3: DURATIONS["short"], 4: 1, 14: 1},
    }


def test_sort_relevance_is_omitted_but_filters_are_kept():
    params = encode_search_params(type="channel", sort="relevance")
    assert decode_params(params) == {"sort": 0, "filters": {2: 2}}


def test_known_base64_values():
    # Verified against the live web client: type=video -> 0x12 0x02 0x10 0x01, date=week -> 0x12 0x02 0x08 0x03.
    assert encode_search_params(type="video") == "EgIQAQ=="
    assert encode_search_params(date="week") == "EgIIAw=="
    assert encode_search_params(sort="popularity") == base64.b64encode(
        bytes([0x08, SORT_OPTIONS["popularity"]])
    ).decode("ascii")


def test_encoder_output_is_url_safe_base64_without_padding_issues():
    params = encode_search_params(type="video", sort="popularity", features=list(FEATURES))
    assert base64.b64encode(base64.b64decode(params)).decode("ascii") == params
    assert "+" not in params and "/" not in params
