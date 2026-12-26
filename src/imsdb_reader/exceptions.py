"""Public exceptions for IMSDb Reader."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import MovieSummary


class IMSDbError(Exception):
    """Base class for IMSDb lookup, parsing, and network errors."""


class MovieNotFoundError(IMSDbError):
    """No exact title match or no such movie page."""


class AmbiguousTitleError(IMSDbError):
    """Several distinct movie pages match. Pass a candidate to get_movie or get_script."""

    def __init__(self, title: str, candidates: list[MovieSummary]) -> None:
        self.candidates = candidates
        super().__init__(f"Multiple matches for {title!r}. Choose one of .candidates.")


class ScriptUnavailableError(IMSDbError):
    """IMSDb provides no readable screenplay at this location."""


class ParseError(IMSDbError):
    """The response did not contain the expected IMSDb page structure."""


class NetworkError(IMSDbError):
    """A request failed or the server returned an unexpected HTTP status."""


class InvalidURLError(IMSDbError, ValueError):
    """An unsupported URL was supplied by the caller or the website."""
