#This file generate  by AI
from datetime import datetime, timedelta, timezone

import pytest

from tubeseek.errors import InvalidInputError
from tubeseek.utils import (
    extract_playlist_id,
    extract_video_id,
    format_duration,
    humanize_time_ago,
    parse_channel_ref,
    parse_count,
    parse_duration,
    parse_iso_datetime,
    parse_iso_duration,
    parse_relative_date,
)

# --------------------------------------------------------------------------- video ids


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("  dQw4w9WgXcQ  ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://music.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/watch?list=PL123&v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ],
)
def test_extract_video_id_accepts_ids_and_urls(value, expected):
    assert extract_video_id(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "too-short",
        "https://vimeo.com/123456",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/@LofiGirl",
        None,
        12345,
    ],
)
def test_extract_video_id_rejects_invalid_values(value):
    with pytest.raises(InvalidInputError):
        extract_video_id(value)


# --------------------------------------------------------------------------- playlist ids


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("PLabcdefghijklmnop", "PLabcdefghijklmnop"),
        ("UUabcdefghijklmnop", "UUabcdefghijklmnop"),
        ("https://www.youtube.com/playlist?list=PLabcdefghijklmnop", "PLabcdefghijklmnop"),
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghijklmnop", "PLabcdefghijklmnop"),
        ("www.youtube.com/playlist?list=PLabcdefghijklmnop&si=x", "PLabcdefghijklmnop"),
        ("https://www.youtube.com/playlist/PLabcdefghijklmnop", "PLabcdefghijklmnop"),
    ],
)
def test_extract_playlist_id_accepts_ids_and_urls(value, expected):
    assert extract_playlist_id(value) == expected


@pytest.mark.parametrize("value", ["", "short", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", None, 5])
def test_extract_playlist_id_rejects_invalid_values(value):
    with pytest.raises(InvalidInputError):
        extract_playlist_id(value)


# --------------------------------------------------------------------------- channel refs


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("UC" + "a" * 22, ("id", "UC" + "a" * 22)),
        ("@LofiGirl", ("handle", "@LofiGirl")),
        ("https://www.youtube.com/@LofiGirl", ("handle", "@LofiGirl")),
        ("https://www.youtube.com/@LofiGirl/videos", ("handle", "@LofiGirl")),
        ("youtube.com/channel/UC" + "b" * 22, ("id", "UC" + "b" * 22)),
        ("https://www.youtube.com/c/SomeName", ("path", "/c/SomeName")),
        ("https://www.youtube.com/user/OldUser/videos", ("path", "/user/OldUser")),
        ("/c/SomeName", ("path", "/c/SomeName")),
        ("  Lofi Girl  ", ("query", "Lofi Girl")),
        ("@handle/featured", ("handle", "@handle")),
    ],
)
def test_parse_channel_ref(value, expected):
    assert parse_channel_ref(value) == expected


@pytest.mark.parametrize("value", ["", "   ", None, 42])
def test_parse_channel_ref_rejects_empty(value):
    with pytest.raises(InvalidInputError):
        parse_channel_ref(value)


# --------------------------------------------------------------------------- numbers / durations


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.2M views", 1_200_000),
        ("15.8M subscribers", 15_800_000),
        ("1,234 views", 1234),
        ("31K", 31_000),
        ("31k views", 31_000),
        ("2.5B views", 2_500_000_000),
        ("750 thousand views", 750_000),
        ("1.1 million subscribers", 1_100_000),
        ("2 billion", 2_000_000_000),
        ("No views", None),
        ("", None),
        (None, None),
        (True, None),
        (1234, 1234),
        (12.9, 12),
    ],
)
def test_parse_count(value, expected):
    assert parse_count(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1:05:48", 3948),
        ("12:34", 754),
        ("0:59", 59),
        ("1:00:00", 3600),
        (212, 212),
        (None, None),
        (True, None),
        ("not a duration", None),
        ("1:2:3:4", None),
        ("ab:cd", None),
    ],
)
def test_parse_duration(value, expected):
    assert parse_duration(value) == expected


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (None, None),
        (0, "0:00"),
        (59, "0:59"),
        (60, "1:00"),
        (754, "12:34"),
        (3948, "1:05:48"),
        (3600, "1:00:00"),
    ],
)
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("PT1H2M3S", 3723),
        ("PT4M", 240),
        ("PT45S", 45),
        ("P1DT2H", 93600),
        ("PT1.5S", 1),
        ("P", 0),
        ("", None),
        (None, None),
        ("garbage", None),
        ("1H2M", None),
    ],
)
def test_parse_iso_duration(value, expected):
    assert parse_iso_duration(value) == expected


# --------------------------------------------------------------------------- dates


def test_parse_iso_datetime():
    parsed = parse_iso_datetime("2024-01-15T12:30:00Z")
    assert parsed == datetime(2024, 1, 15, 12, 30, tzinfo=timezone.utc)
    assert parsed.tzinfo is not None

    offset = parse_iso_datetime("2024-01-15T12:30:00+05:30")
    assert offset.utcoffset() == timedelta(hours=5, minutes=30)

    naive = parse_iso_datetime("2024-01-15T12:30:00")
    assert naive.tzinfo is timezone.utc

    assert parse_iso_datetime(None) is None
    assert parse_iso_datetime("") is None
    assert parse_iso_datetime("not a date") is None


NOW = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("text", "delta"),
    [
        ("5 seconds ago", timedelta(seconds=5)),
        ("30 minutes ago", timedelta(minutes=30)),
        ("2 hours ago", timedelta(hours=2)),
        ("2 days ago", timedelta(days=2)),
        ("3 weeks ago", timedelta(weeks=3)),
        ("Streamed 3 years ago", timedelta(days=3 * 365.25)),
        ("1 month ago", timedelta(days=30.44)),
        ("3d ago", timedelta(days=3)),
        ("7h ago", timedelta(hours=7)),
        ("5m ago", timedelta(minutes=5)),
        ("2w ago", timedelta(weeks=2)),
        ("1y ago", timedelta(days=365.25)),
        ("4mo ago", timedelta(days=4 * 30.44)),
        ("45s ago", timedelta(seconds=45)),
    ],
)
def test_parse_relative_date(text, delta):
    assert parse_relative_date(text, now=NOW) == NOW - delta


def test_parse_relative_date_without_now_is_aware_and_recent():
    before = datetime.now(timezone.utc)
    parsed = parse_relative_date("1 hour ago")
    after = datetime.now(timezone.utc)
    assert parsed is not None and parsed.tzinfo is not None
    assert before - timedelta(hours=1, seconds=5) <= parsed <= after - timedelta(hours=1) + timedelta(
        seconds=5
    )


def test_parse_relative_date_naive_reference_is_treated_as_utc():
    naive_now = datetime(2026, 6, 15, 12, 0)
    assert parse_relative_date("1 day ago", now=naive_now) == datetime(
        2026, 6, 14, 12, 0, tzinfo=timezone.utc
    )


@pytest.mark.parametrize("text", [None, "", "yesterday", "2 fortnights ago", "Updated recently"])
def test_parse_relative_date_unknown_formats(text):
    assert parse_relative_date(text, now=NOW) is None


@pytest.mark.parametrize(
    ("delta", "expected"),
    [
        (timedelta(seconds=10), "10 seconds ago"),
        (timedelta(seconds=61), "1 minute ago"),
        (timedelta(minutes=5), "5 minutes ago"),
        (timedelta(hours=1), "1 hour ago"),
        (timedelta(hours=7), "7 hours ago"),
        (timedelta(days=1), "1 day ago"),
        (timedelta(days=3), "3 days ago"),
        (timedelta(days=14), "2 weeks ago"),
        (timedelta(days=61), "2 months ago"),
        (timedelta(days=400), "1 year ago"),
        (timedelta(days=800), "2 years ago"),
        (timedelta(seconds=-30), "0 seconds ago"),
    ],
)
def test_humanize_time_ago(delta, expected):
    assert humanize_time_ago(NOW - delta, now=NOW) == expected


def test_humanize_time_ago_handles_none_and_naive_datetimes():
    assert humanize_time_ago(None) is None
    naive = datetime(2026, 1, 1, 0, 0)
    assert humanize_time_ago(naive, now=NOW) == "5 months ago"
    assert humanize_time_ago(NOW.replace(tzinfo=None), now=NOW) == "0 seconds ago"
