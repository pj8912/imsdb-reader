# IMSDb Reader

Browse the [Internet Movie Script Database](https://imsdb.com/) from Python, inspect a movie's credits and ratings, and retrieve an individual screenplay with its indentation and line breaks. This is an unofficial, read-only library for movie pages.

## Install

Use Python 3.10 or newer. From the folder containing `pyproject.toml`, run

```sh
python -m pip install .
```

If you downloaded the wheel, run this in the folder containing it instead.

```sh
python -m pip install imsdb_reader-0.1.0-py3-none-any.whl
```

The distribution name is `imsdb-reader`. Import it as `imsdb_reader`. Installation requires access to the dependencies on PyPI or a local package mirror. Reading live data requires Internet access.

## Read a screenplay

```python
import imsdb_reader as imsdb

script = imsdb.get_script("The Matrix")
print(script.movie.title, script.movie.writers)
print(script.text[:300])
script.save_txt("matrix.txt")
script.save_json("matrix.json")
```

The TXT file contains only the screenplay. The JSON file includes `text`, `url`, and a nested `movie` object. Both methods write UTF-8, accept a string or `pathlib.Path`, and replace any existing file at that path. The parent directory must exist.

## Explore the collection

```python
import imsdb_reader as imsdb

catalog = imsdb.all_scripts()
print(len(catalog), catalog[0].to_dict())
print(imsdb.genres(), imsdb.languages())

science_fiction = imsdb.by_genre("Sci-Fi")
letter_a = imsdb.by_letter("A")
numeric = imsdb.by_letter("#")
tarantino = imsdb.by_writer("Quentin Tarantino")
french = imsdb.by_language("French")

added = imsdb.last_added()
releases = imsdb.newest_releases()
recent = imsdb.latest_comments()
for item in recent:
    print(item.movie_title, item.rating, item.movie_url)
```

Catalog and category functions return lists of `MovieSummary` records without downloading each movie. IMSDb sometimes lists different drafts that share a detail page. Each row keeps its draft label. The detail page determines which script is currently readable.

- `genres()` and `languages()` read the current navigation. Category names are case-insensitive. `by_letter()` accepts A–Z, `#` or `0`.
- `by_writer()` looks up a full credited name, including accents. `search()` uses the site's search form and returns an empty list for no matches.
- `last_added()` and `newest_releases()` use separate homepage lists. `latest_comments()` returns the titles and scores shown on the homepage. Use `get_comments()` for the review text.

## Select a specific movie

```python
import imsdb_reader as imsdb

hits = imsdb.search("Alien")
for hit in hits:
    print(hit.title, hit.draft, hit.url)

selected = next(hit for hit in hits if hit.title == "Alien")
movie = imsdb.get_movie(selected)
print(movie.title, movie.genres, movie.script_date, movie.user_rating)
print(movie.available, movie.script_url)
reviews = imsdb.get_comments(movie)
if reviews:
    print(reviews[0].to_dict())

screenplay = imsdb.get_script(selected)
by_page = imsdb.get_movie("https://imsdb.com/Movie%20Scripts/Alien%20Script.html")
by_url = imsdb.get_script("https://imsdb.com/scripts/Alien.html")
assert by_url.text == screenplay.text
```

`get_movie()`, `get_comments()` and `get_script()` accept a title, a movie detail URL, a direct screenplay URL, or a returned `MovieSummary`, `Movie`, `LatestComment` or `Comment`. A direct screenplay URL uses the page's backlink to retrieve the movie metadata. Links are restricted to IMSDb and redirects are checked before following them.

Title lookups ignore case, repeated whitespace and the placement of English articles. For example, `The Matrix` matches `Matrix, The`. The original IMSDb spelling is retained in the result. Exact matches appear first in search results. A title lookup checks the full catalog when the native search misses the exact title. Partial matches never trigger an automatic download.

## Returned data

Each record has `.to_dict()` for a JSON-compatible copy. Missing values are `None` or empty lists. Scores are on a 10-point scale. Dates retain the precision and wording supplied by the site.

| Record | Fields |
| --- | --- |
| `MovieSummary` | `title`, `url`, `writers`, `draft`, `release_year` |
| `Movie` | `title`, `url`, `writers`, `genres`, `script_date`, `release_date`, `imsdb_opinion`, `imsdb_rating`, `user_rating`, `poster_url`, `script_url`, `available` |
| `Script` | `text`, `url`, `movie` |
| `Comment` | `movie_title`, `movie_url`, `author`, `rating`, `text` |
| `LatestComment` | `movie_title`, `movie_url`, `rating` |

`Movie.available` means that IMSDb provides a screenplay link. The linked page can still be moved or removed. Screenplay text uses LF line endings, retains internal blank lines, tabs and indentation, and omits navigation, ads and surrounding blank lines.

## Handle errors

```python
import imsdb_reader as imsdb

try:
    film = imsdb.get_movie("The Dark Knight")
    print(film.title, film.user_rating)
    script = imsdb.get_script(film)
except imsdb.AmbiguousTitleError as exc:
    for candidate in exc.candidates:
        print(candidate.title, candidate.url)
except imsdb.MovieNotFoundError:
    print("No exact match. Try a shorter search query.")
except imsdb.ScriptUnavailableError:
    print("Metadata is available, but the screenplay is unavailable.")
except imsdb.IMSDbError as exc:
    print(exc)
```

Pass one of `exc.candidates` to `get_movie()` or `get_script()` to resolve an ambiguous title. Other `IMSDbError` subclasses include `NetworkError` for failed requests and HTTP errors, `ParseError` for unrecognized markup, and `InvalidURLError` for rejected URLs. Invalid arguments such as a blank query or unknown genre raise `ValueError`. File operations raise normal Python filesystem exceptions.

## Connections, caching and request limits

Module functions share a client. The default client spaces request starts at least one second apart, caches the 32 most recently used successful pages in memory, and retries transient failures up to twice. Cached pages remain until eviction or a cache clear. Use a dedicated client to customize these settings.

```python
import imsdb_reader as imsdb

imsdb.clear_cache()
with imsdb.IMSDbClient(timeout=20, min_interval=1.5, max_retries=2, cache_size=16) as client:
    results = client.search("Matrix")
    print([item.title for item in results])
    client.clear_cache()
```

`timeout` and `min_interval` are in seconds. Set `cache_size=0` to disable caching or `max_retries=0` to disable retries. The context manager calls `client.close()` automatically. Call `close()` yourself if you manage the client without a context manager.

## Tests

From the source directory, install the test extra and run the network-free suite.

```sh
python -m pip install ".[test]"
python -m pytest
```

Live tests are skipped by default. To run them, set the `IMSDB_LIVE` environment variable to `1` and run `python -m pytest -m live`. In PowerShell, use `$env:IMSDB_LIVE = "1"` before that command. The live checks rely on current page layouts and availability.

## Responsible use

Read [IMSDb's disclaimer](https://imsdb.com/disclaimer.html) before using the site. IMSDb describes its scripts as educational material. Respect the authors' rights and use or share content only where permitted. Keep requests paced, reuse cached pages, and stop when the site limits access. This package contains synthetic test fixtures and no movie screenplays.
