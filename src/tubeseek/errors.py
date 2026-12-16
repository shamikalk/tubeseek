"""Exception hierarchy for tubeseek."""

from __future__ import annotations

from typing import Optional


class TubeSeekError(Exception):
    """Base class for every error raised by tubeseek."""


class InvalidInputError(TubeSeekError, ValueError):
    """Raised when a caller passes something that is not a valid search option, id or URL."""


class ConfigurationError(TubeSeekError):
    """Raised when the client is configured in an impossible way (e.g. dataapi backend without a key)."""


class NotFoundError(TubeSeekError):
    """Raised when a video, channel or playlist cannot be found."""


class VideoUnavailableError(NotFoundError):
    """Raised when a video exists but is private, removed or otherwise unplayable."""


class HTTPError(TubeSeekError):
    """Raised when an HTTP request fails with an unexpected status code."""

    def __init__(self, message: str, *, status_code: Optional[int] = None, url: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class NetworkError(TubeSeekError):
    """Raised when a request could not be completed because of a network / timeout problem."""


class RateLimitError(HTTPError):
    """Raised when YouTube or the Data API keeps rate limiting the client after all retries."""


class ParseError(TubeSeekError):
    """Raised when a response from YouTube does not look like something we can understand."""


class APIError(TubeSeekError):
    """Raised when the official YouTube Data API returns an error."""

    def __init__(self, message: str, *, status_code: Optional[int] = None, reason: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason


class QuotaExceededError(APIError):
    """Raised when the YouTube Data API daily quota has been exhausted."""


class InvalidAPIKeyError(APIError):
    """Raised when the YouTube Data API rejects the configured API key."""


class BackendNotSupportedError(TubeSeekError):
    """Raised when a method is not available on the active backend."""
