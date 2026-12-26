"""Read movie listings, metadata, and individual screenplays from IMSDb."""

import atexit

from .client import IMSDbClient
from .exceptions import (
    AmbiguousTitleError,
    IMSDbError,
    InvalidURLError,
    MovieNotFoundError,
    NetworkError,
    ParseError,
    ScriptUnavailableError,
)
from .models import Comment, LatestComment, Movie, MovieSummary, Script

# The convenience API shares one rate limiter, connection pool and page cache.
_default = IMSDbClient()
atexit.register(_default.close)
all_scripts = _default.all_scripts
search = _default.search
genres = _default.genres
languages = _default.languages
by_genre = _default.by_genre
by_language = _default.by_language
by_letter = _default.by_letter
by_writer = _default.by_writer
last_added = _default.last_added
newest_releases = _default.newest_releases
latest_comments = _default.latest_comments
get_movie = _default.get_movie
get_comments = _default.get_comments
get_script = _default.get_script
clear_cache = _default.clear_cache

__all__ = [
    "AmbiguousTitleError",
    "Comment",
    "IMSDbClient",
    "IMSDbError",
    "InvalidURLError",
    "LatestComment",
    "Movie",
    "MovieNotFoundError",
    "MovieSummary",
    "NetworkError",
    "ParseError",
    "Script",
    "ScriptUnavailableError",
    "all_scripts",
    "by_genre",
    "by_language",
    "by_letter",
    "by_writer",
    "clear_cache",
    "genres",
    "get_comments",
    "get_movie",
    "get_script",
    "languages",
    "last_added",
    "latest_comments",
    "newest_releases",
    "search",
]
