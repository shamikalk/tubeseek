"""Small, dependency-free helpers: id extraction, number / duration / date parsing."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Tuple, Union
from urllib.parse import parse_qs, urlparse

from .errors import InvalidInputError

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,}$")

_MULTIPLIERS = {
    "k": 1_000,
    "thousand": 1_000,
    "m": 1_000_000,
    "million": 1_000_000,
    "b": 1_000_000_000,
    "billion": 1_000_000_000,
}

_RELATIVE_RE = re.compile(
    r"(\d+)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w|months?|mo|years?|yrs?|y)\s+ago",
    re.IGNORECASE,
)
# Normalises the unit captured by ``_RELATIVE_RE`` ("d" -> "day", "hrs" -> "hour", ...).
_RELATIVE_UNITS = {
    "second": "second",
    "sec": "second",
    "s": "second",
    "minute": "minute",
    "min": "minute",
    "m": "minute",
    "hour": "hour",
    "hr": "hour",
    "h": "hour",
    "day": "day",
    "d": "day",
    "week": "week",
    "w": "week",
    "month": "month",
    "mo": "month",
    "year": "year",
    "yr": "year",
    "y": "year",
}
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)


# --------------------------------------------------------------------------- ids


def _looks_like_url(value: str) -> bool:
    return "://" in value or value.startswith("www.") or "youtube.com" in value or "youtu.be" in value


def extract_video_id(value: str) -> str:
    """Extract an 11-character YouTube video id from an id or almost any YouTube URL.

    Accepts ``QHGrpDSp-1Y``, ``https://www.youtube.com/watch?v=...``, ``youtu.be/...``,
    ``/shorts/...``, ``/embed/...``, ``/live/...`` and URLs without a scheme.
    """
    if not isinstance(value, str):
        raise InvalidInputError(f"Expected a video id or URL string, got {type(value).__name__}")
    raw = value.strip()
    if _VIDEO_ID_RE.match(raw):
        return raw

    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m.") or host.startswith("music."):
        host = host.split(".", 1)[1]

    if host in ("youtube.com", "youtu.be", "youtube-nocookie.com"):
        parts = [p for p in parsed.path.split("/") if p]
        if host == "youtu.be" and parts and _VIDEO_ID_RE.match(parts[0]):
            return parts[0]
        query = parse_qs(parsed.query)
        candidate = (query.get("v") or [None])[0]
        if candidate and _VIDEO_ID_RE.match(candidate):
            return candidate
        if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v", "e", "watch"):
            if _VIDEO_ID_RE.match(parts[1]):
                return parts[1]

    raise InvalidInputError(f"Could not extract a YouTube video id from {value!r}")


def extract_playlist_id(value: str) -> str:
    """Extract a playlist id from a bare id or a YouTube URL (``?list=``, ``/playlist?list=``)."""
    if not isinstance(value, str):
        raise InvalidInputError(f"Expected a playlist id or URL string, got {type(value).__name__}")
    raw = value.strip()
    if _PLAYLIST_ID_RE.match(raw) and not any(ch in raw for ch in "/?."):
        return raw

    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    query = parse_qs(parsed.query)
    candidate = (query.get("list") or [None])[0]
    if candidate and _PLAYLIST_ID_RE.match(candidate):
        return candidate
    parts = [p for p in parsed.path.split("/") if p]
    for i, part in enumerate(parts):
        if part == "playlist" and i + 1 < len(parts) and _PLAYLIST_ID_RE.match(parts[i + 1]):
            return parts[i + 1]

    raise InvalidInputError(f"Could not extract a YouTube playlist id from {value!r}")


def parse_channel_ref(value: str) -> Tuple[str, str]:
    """Classify a channel reference.

    Returns a ``(kind, value)`` tuple where ``kind`` is one of:
    ``"id"`` (UC...), ``"handle"`` (@name), ``"path"`` (/c/name or /user/name) or
    ``"query"`` (a plain channel name that has to be searched for).
    """
    if not isinstance(value, str) or not value.strip():
        raise InvalidInputError("Channel reference must be a non-empty string")
    raw = value.strip()

    if _CHANNEL_ID_RE.match(raw):
        return ("id", raw)
    if raw.startswith("@"):
        return ("handle", raw.split("/")[0])
    if _looks_like_url(raw) or raw.startswith("/"):
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        parts = [p for p in parsed.path.split("/") if p]
        if parts:
            if parts[0] == "channel" and len(parts) > 1 and _CHANNEL_ID_RE.match(parts[1]):
                return ("id", parts[1])
            if parts[0].startswith("@"):
                return ("handle", parts[0])
            if parts[0] in ("c", "user") and len(parts) > 1:
                return ("path", "/" + "/".join(parts[:2]))
    return ("query", raw)


# --------------------------------------------------------------------------- numbers / durations


def parse_count(value: Any) -> Optional[int]:
    """Parse a human count such as ``"1.2M views"``, ``"15.8M subscribers"`` or ``"1,234 views"`` -> int."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).replace(",", "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*(k|m|b|thousand|million|billion)?", text, re.IGNORECASE)
    if not match:
        return None
    number = float(match.group(1))
    unit = (match.group(2) or "").lower()
    return int(round(number * _MULTIPLIERS.get(unit, 1)))


def parse_duration(value: Any) -> Optional[int]:
    """Parse ``"1:05:48"`` / ``"12:34"`` (or an int) into seconds."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if ":" not in text:
        return None
    parts = text.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        numbers = [int(p) for p in parts]
    except ValueError:
        return None
    if len(numbers) == 2:
        return numbers[0] * 60 + numbers[1]
    return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]


def format_duration(seconds: Optional[Union[int, float]]) -> Optional[str]:
    """Format seconds as ``"1:05:48"`` or ``"4:20"``."""
    if seconds is None:
        return None
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def parse_iso_duration(value: Optional[str]) -> Optional[int]:
    """Parse an ISO-8601 duration such as ``"PT1H2M3S"`` into seconds."""
    if not value or not isinstance(value, str):
        return None
    match = _ISO_DURATION_RE.match(value.strip())
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = float(match.group("seconds") or 0)
    return int(days * 86400 + hours * 3600 + minutes * 60 + seconds)


# --------------------------------------------------------------------------- dates


def parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp (``2024-01-15T12:30:00Z`` / ``...+00:00``) into an aware datetime."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_relative_date(text: Optional[str], now: Optional[datetime] = None) -> Optional[datetime]:
    """Best-effort conversion of ``"2 days ago"`` / ``"Streamed 3 years ago"`` into an aware datetime."""
    if not text:
        return None
    match = _RELATIVE_RE.search(text)
    if not match:
        return None
    amount = int(match.group(1))
    raw_unit = match.group(2).lower()
    unit = _RELATIVE_UNITS.get(raw_unit) or _RELATIVE_UNITS.get(raw_unit.rstrip("s"))
    if unit is None:
        return None
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    delta = {
        "second": timedelta(seconds=amount),
        "minute": timedelta(minutes=amount),
        "hour": timedelta(hours=amount),
        "day": timedelta(days=amount),
        "week": timedelta(weeks=amount),
        "month": timedelta(days=amount * 30.44),
        "year": timedelta(days=amount * 365.25),
    }[unit]
    return reference - delta


def humanize_time_ago(moment: Optional[datetime], now: Optional[datetime] = None) -> Optional[str]:
    """Turn a datetime into a YouTube-style relative string such as ``"3 years ago"``."""
    if moment is None:
        return None
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    seconds = max(0.0, (reference - moment).total_seconds())
    if seconds < 60:
        amount, unit = int(seconds), "second"
    elif seconds < 3600:
        amount, unit = int(seconds // 60), "minute"
    elif seconds < 86400:
        amount, unit = int(seconds // 3600), "hour"
    elif seconds < 86400 * 7:
        amount, unit = int(seconds // 86400), "day"
    elif seconds < 86400 * 30.44:
        amount, unit = int(seconds // (86400 * 7)), "week"
    elif seconds < 86400 * 365.25:
        amount, unit = int(seconds // (86400 * 30.44)), "month"
    else:
        amount, unit = int(seconds // (86400 * 365.25)), "year"
    amount = max(amount, 1) if unit != "second" else amount
    suffix = "" if amount == 1 else "s"
    return f"{amount} {unit}{suffix} ago"
