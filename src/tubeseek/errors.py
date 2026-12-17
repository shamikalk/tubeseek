"""Exception hierarchy for tubeseek."""

from __future__ import annotations

from typing import Optional


class TubeSeekError(Exception):
    """Base class for every error raised by tubeseek."""


class InvalidInputError(TubeSeekError, ValueError):
    """Raised when a caller passes something that is not a valid search option, id or URL."""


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
    """Raised when YouTube keeps rate limiting the client after all retries."""


class ParseError(TubeSeekError):
    """Raised when a response from YouTube does not look like something we can understand."""
