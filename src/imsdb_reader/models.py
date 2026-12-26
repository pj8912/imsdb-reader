"""Records returned by the public API."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class _Record:
    def to_dict(self) -> dict[str, Any]:
        """Return an independent JSON-compatible copy, including nested records."""
        return asdict(self)


@dataclass(slots=True)
class MovieSummary(_Record):
    """One listing, including its draft label even if two listings share a URL."""

    title: str
    url: str
    writers: list[str] = field(default_factory=list)
    draft: str | None = None
    release_year: int | None = None


@dataclass(slots=True)
class Movie(_Record):
    """Information supplied by a movie detail page. Dates retain IMSDb's precision."""

    title: str
    url: str
    writers: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    script_date: str | None = None
    release_date: str | None = None
    imsdb_opinion: str | None = None
    imsdb_rating: float | None = None
    user_rating: float | None = None
    poster_url: str | None = None
    script_url: str | None = None

    @property
    def available(self) -> bool:
        """Whether IMSDb provides a screenplay link for this movie."""
        return self.script_url is not None

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "available": self.available}


@dataclass(slots=True)
class Script(_Record):
    movie: Movie
    url: str
    text: str = field(repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {"movie": self.movie.to_dict(), "url": self.url, "text": self.text}

    def save_txt(self, path: str | Path) -> None:
        """Write the screenplay using UTF-8 without newline conversion."""
        Path(path).write_text(self.text, encoding="utf-8", newline="")

    def save_json(self, path: str | Path) -> None:
        """Write the text, source URL, and movie metadata as UTF-8 JSON."""
        data = json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
        Path(path).write_text(data + "\n", encoding="utf-8", newline="")


@dataclass(slots=True)
class Comment(_Record):
    movie_title: str
    movie_url: str
    author: str | None
    rating: float | None
    text: str


@dataclass(slots=True)
class LatestComment(_Record):
    """The homepage shows a movie and rating, without the full review."""

    movie_title: str
    movie_url: str
    rating: float | None
