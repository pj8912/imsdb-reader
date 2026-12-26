"""Synchronous client for the public movie pages on IMSDb."""

from __future__ import annotations

import re
import time
import unicodedata
from collections import OrderedDict
from contextlib import AbstractContextManager
from threading import RLock
from types import TracebackType
from urllib.parse import urlencode

import httpx

from . import parsers
from .exceptions import (
    AmbiguousTitleError,
    MovieNotFoundError,
    NetworkError,
    ParseError,
    ScriptUnavailableError,
)
from .models import Comment, LatestComment, Movie, MovieSummary, Script
from .urls import BASE, is_detail, is_screenplay, site_url, target_url

Target = str | MovieSummary | Movie | LatestComment | Comment
_RETRYABLE = {408, 429, 500, 502, 503, 504}


def _title_key(title: str) -> str:
    value = unicodedata.normalize("NFKC", title).casefold().replace("’", "'")
    value = " ".join(value.split())
    return re.sub(r"^(.+),\s*(the|an|a)$", r"\2 \1", value)


def _form(fields: dict[str, str]) -> str:
    # Accented writer names must use the encoding of IMSDb's legacy form.
    try:
        return urlencode(fields, encoding="cp1252")
    except UnicodeEncodeError:
        return urlencode(fields)


class IMSDbClient(AbstractContextManager["IMSDbClient"]):
    """Reuse connections and a bounded cache. Use as a context manager to close it."""

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        min_interval: float = 1.0,
        max_retries: int = 2,
        cache_size: int = 32,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if timeout <= 0 or min_interval < 0 or max_retries < 0 or cache_size < 0:
            raise ValueError("timeout must be positive and other limits must be nonnegative")
        self._interval = min_interval
        self._max_retries = max_retries
        self._cache_size = cache_size
        self._cache: OrderedDict[tuple[str, str | None], str] = OrderedDict()
        self._lock = RLock()
        self._next_request = 0.0
        self._http = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            headers={"User-Agent": "imsdb-reader/0.1", "Accept": "text/html"},
        )

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Release pooled connections and cached pages."""
        with self._lock:
            self._http.close()
            self._cache.clear()

    def clear_cache(self) -> None:
        """Forget all cached pages, including previous homepage and search results."""
        with self._lock:
            self._cache.clear()

    def _request(self, url: str, form: str | None) -> httpx.Response:
        for attempt in range(self._max_retries + 1):
            wait = self._next_request - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._next_request = time.monotonic() + self._interval
            backoff = 0.5 * 2**attempt
            try:
                if form is None:
                    response = self._http.get(url)
                else:
                    response = self._http.post(
                        url,
                        content=form.encode("ascii"),
                        headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
            except httpx.RequestError as exc:
                if attempt == self._max_retries:
                    raise NetworkError(f"Request failed for {url}: {exc}") from exc
            else:
                if response.status_code not in _RETRYABLE or attempt == self._max_retries:
                    return response
                retry_after = response.headers.get("retry-after")
                if retry_after:
                    if not retry_after.isdecimal() or int(retry_after) > 60:
                        return response
                    backoff = max(backoff, float(retry_after))
            self._next_request = max(self._next_request, time.monotonic() + backoff)
        raise AssertionError("Unreachable retry state")

    def _fetch(self, url: str, form: str | None = None) -> str:
        # Check each redirect before sending it, including redirects from POST.
        for _ in range(6):
            response = self._request(url, form)
            if response.has_redirect_location:
                url = site_url(response.headers["location"], base=url)
                if response.status_code in (301, 302, 303):
                    form = None
                continue
            if response.status_code in (404, 410):
                if is_screenplay(url):
                    raise ScriptUnavailableError(f"Screenplay unavailable at {url}")
                if is_detail(url):
                    raise MovieNotFoundError(f"Movie not found at {url}")
            if not response.is_success:
                raise NetworkError(f"IMSDb returned HTTP {response.status_code} for {url}")
            return parsers.decode(response.content)
        raise NetworkError(f"Too many redirects for {url}")

    def _page(self, url: str, form: str | None = None) -> str:
        key = (site_url(url), form)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            html = self._fetch(*key)
            if self._cache_size:
                self._cache[key] = html
                if len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
            return html

    def all_scripts(self) -> list[MovieSummary]:
        """List every movie row, retaining draft variants, without fetching scripts."""
        return parsers.listing(self._page("/all-scripts.html"))

    def search(self, query: str) -> list[MovieSummary]:
        """Submit the site's native movie search and place exact matches first."""
        query = query.strip()
        if not query or len(query) > 255:
            raise ValueError("Search queries must be between 1 and 255 characters")
        form = _form({"search_query": query, "submit": "Go!"})
        results = parsers.listing(self._page("/search.php", form), allow_empty=True)
        key = _title_key(query)
        return sorted(results, key=lambda row: _title_key(row.title) != key)

    def _categories(self, kind: str) -> dict[str, str]:
        return parsers.categories(parsers.home(self._page(BASE)), kind)

    def genres(self) -> list[str]:
        """List the genres currently linked from the homepage."""
        return list(self._categories("genre"))

    def languages(self) -> list[str]:
        """List international script collections linked from the homepage."""
        return list(self._categories("language"))

    def _browse(self, kind: str, value: str) -> list[MovieSummary]:
        choices = self._categories(kind)
        for name, url in choices.items():
            if name.casefold() == value.strip().casefold():
                return parsers.listing(self._page(url))
        raise ValueError(f"Unknown {kind} {value!r}. Choose from {', '.join(choices)}.")

    def by_genre(self, genre: str) -> list[MovieSummary]:
        """Browse an IMSDb genre such as Sci-Fi."""
        return self._browse("genre", genre)

    def by_language(self, language: str) -> list[MovieSummary]:
        """Browse an international collection such as French."""
        return self._browse("language", language)

    def by_letter(self, letter: str) -> list[MovieSummary]:
        """Browse A-Z. The '#' and '0' keys return the numeric section."""
        key = letter.strip().upper()
        if not re.fullmatch(r"[A-Z0#]", key):
            raise ValueError("Use one letter A-Z or '#' for numeric titles")
        return self._browse("alphabetical", "0" if key == "#" else key)

    def by_writer(self, writer: str) -> list[MovieSummary]:
        """Look up a full writer credit on IMSDb."""
        if not writer.strip():
            raise ValueError("Specify a writer's name")
        url = "/writer.php?" + _form({"w": writer.strip()})
        return parsers.listing(self._page(url), allow_empty=True)

    def last_added(self) -> list[MovieSummary]:
        """Return the Last added homepage section in site order."""
        return parsers.featured(parsers.home(self._page(BASE)), newest=False)

    def newest_releases(self) -> list[MovieSummary]:
        """Return the Newest releases homepage section in site order."""
        return parsers.featured(parsers.home(self._page(BASE)), newest=True)

    def latest_comments(self) -> list[LatestComment]:
        """Return the movie and rating for each recent comment on the homepage."""
        return parsers.latest_comments(parsers.home(self._page(BASE)))

    def _resolve(self, target: Target) -> str:
        if isinstance(target, (Movie, MovieSummary)):
            return target_url(target.url)
        if isinstance(target, (LatestComment, Comment)):
            return target_url(target.movie_url)
        if not isinstance(target, str):
            raise TypeError("Expected a title, IMSDb URL, movie, listing, or comment")
        title = target.strip()
        if (
            title.startswith(("/", "\\"))
            or "://" in title
            or re.match(r"^(https?|file):", title, re.IGNORECASE)
        ):
            return target_url(title)
        key = _title_key(title)
        # The native search sometimes omits titles with punctuation or articles.
        # Two catalog rows with the same URL are one destination, not a choice.
        for source in (lambda: self.search(title), self.all_scripts):
            matches = {row.url: row for row in source() if _title_key(row.title) == key}
            if len(matches) == 1:
                return next(iter(matches))
            if matches:
                raise AmbiguousTitleError(title, list(matches.values()))
        raise MovieNotFoundError(
            f"No exact IMSDb match for {title!r}. Try search() for suggestions."
        )

    def _details(self, url: str) -> tuple[Movie, list[Comment]]:
        return parsers.movie_page(self._page(url), url)

    def _direct(self, url: str) -> tuple[Script, list[Comment]]:
        text, backlink = parsers.screenplay(self._page(url))
        if not backlink:
            raise ParseError(f"Missing movie detail link for {url}")
        movie, comments = self._details(backlink)
        movie.script_url = url
        return Script(movie, url, text), comments

    def get_movie(self, target: Target) -> Movie:
        """Fetch metadata, even for movies without a readable script."""
        url = self._resolve(target)
        if is_screenplay(url):
            return self._direct(url)[0].movie
        return self._details(url)[0]

    def get_comments(self, target: Target) -> list[Comment]:
        """Return reviews from the selected movie's detail page."""
        url = self._resolve(target)
        if is_screenplay(url):
            return self._direct(url)[1]
        return self._details(url)[1]

    def get_script(self, target: Target) -> Script:
        """Read one screenplay by exact title, listing, movie, or IMSDb URL."""
        url = self._resolve(target)
        if is_screenplay(url):
            return self._direct(url)[0]
        movie = self._details(url)[0]
        if not movie.script_url:
            raise ScriptUnavailableError(f"No screenplay link for {movie.title!r} at {url}")
        text, _ = parsers.screenplay(self._page(movie.script_url))
        return Script(movie, movie.script_url, text)
