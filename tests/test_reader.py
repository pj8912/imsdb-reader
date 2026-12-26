"""Network-free tests using synthetic HTML and an in-process HTTP transport."""

import json
from pathlib import Path

import httpx
import pytest

import imsdb_reader as imsdb
from imsdb_reader import parsers

FIXTURES = Path(__file__).parent / "fixtures"
DETAIL = "https://imsdb.com/Movie%20Scripts/Example%20Script.html"
SCRIPT = "https://imsdb.com/scripts/Example.html"


def fixture(name):
    return (FIXTURES / f"{name}.html").read_text(encoding="utf-8")


@pytest.fixture
def site():
    calls = []

    def serve(request):
        calls.append(request)
        path = request.url.path
        if path == "/":
            page = fixture("home")
        elif path == "/search.php" and b"missing" in request.content:
            page = "<h1>Search results for 'missing'</h1>"
        elif path == "/search.php" and b"Ambiguous" in request.content:
            page = "".join(
                f'<p><a href="/Movie Scripts/Version {n} Script.html">Ambiguous</a></p>'
                for n in (1, 2)
            )
        elif path in (
            "/all-scripts.html",
            "/search.php",
            "/genre/Sci-Fi",
            "/alphabetical/0",
            "/alphabetical/A",
        ):
            page = fixture("listing")
        elif path in ("/language/French", "/writer.php"):
            page = '<p><a href="/Movie Scripts/Exemple Script.html">Exemple</a> (Undated )<br><i>Written by René Clément,François Test</i></p>'
            return httpx.Response(
                200,
                content=page.encode("cp1252"),
                headers={"Content-Type": "text/html; charset=utf-8"},
            )
        elif path == "/Movie Scripts/Dark Knight, The Script.html":
            page = """<table class="script-details"><tr><td><h1>Dark Knight, The Script</h1>
            <img class="avimg" src="/images/no-poster.gif">
            <b>IMSDb rating</b><br>Not available<br><b>Average user rating</b>None available
            <b>IMSDb opinion</b><br>None available</td></tr></table>"""
        elif path.startswith("/Movie Scripts/"):
            title = path.removeprefix("/Movie Scripts/").removesuffix(" Script.html")
            page = fixture("movie").replace("Example", title)
        elif path == "/scripts/Example.html":
            page = fixture("screenplay")
        else:
            raise AssertionError(f"Unexpected request {request.url}")
        return httpx.Response(200, text=page)

    with imsdb.IMSDbClient(transport=httpx.MockTransport(serve), min_interval=0) as client:
        yield client, calls


def test_discovery(site):
    client, calls = site
    assert client.genres() == ["Sci-Fi", "Comedy"]
    assert client.languages() == ["French"]
    assert [row.release_year for row in client.last_added()] == [2024, 2023]
    assert client.newest_releases()[0].writers == ["Ana Test", "Zoë Sample"]
    recent = client.latest_comments()
    assert [(r.movie_title, r.rating) for r in recent] == [("Example", 9), ("Another", 10)]
    assert len(calls) == 1
    assert client.get_movie(recent[0]).url == DETAIL
    assert client.by_genre("sci-fi") == client.by_letter("a") == client.by_letter("#")
    assert [r.url.path for r in calls[-3:]] == [
        "/genre/Sci-Fi",
        "/alphabetical/A",
        "/alphabetical/0",
    ]
    with pytest.raises(ValueError):
        client.by_letter("AB")
    with pytest.raises(ValueError):
        client.by_genre("unknown")


def test_catalog_retains_drafts_and_repairs_question_mark(site):
    client, calls = site
    rows = client.all_scripts()
    assert len(rows) == 5
    assert rows[1].writers == ["Example Author", "Other Writer"]
    assert rows[2].url == rows[3].url == DETAIL
    assert [r.draft for r in rows[2:4]] == ["Undated Draft", "Undated Final draft"]
    assert rows[-1].url.endswith("/Who%20Framed%20Roger%20Rabbit%3F%20Script.html")
    assert client.get_movie(rows[-1]).title == "Who Framed Roger Rabbit?"
    assert b"%3F" in calls[-1].url.raw_path


def test_legacy_credits_and_writer_form(site):
    client, calls = site
    rows = client.by_language("french")
    assert rows[0].writers == ["René Clément", "François Test"]
    assert client.by_writer("René Clément") == rows
    assert calls[-1].url.query == b"w=Ren%E9+Cl%E9ment"


def test_search_order_and_exact_resolution(site):
    client, calls = site
    results = client.search("The Matrix")
    assert results[0].title == "Matrix, The"
    assert calls[0].method == "POST"
    assert calls[0].content == b"search_query=The+Matrix&submit=Go%21"
    assert client.get_movie("The Matrix").title == "Matrix, The"
    assert client.get_movie("  MATRIX,   the ").url == results[0].url
    assert client.get_movie("Example").url == DETAIL
    assert client.search("missing") == []
    with pytest.raises(imsdb.MovieNotFoundError):
        client.get_movie("Matrix")
    with pytest.raises(imsdb.AmbiguousTitleError) as error:
        client.get_movie("Ambiguous")
    assert len(error.value.candidates) == 2
    assert client.get_movie(error.value.candidates[0]).title == "Version 1"
    with pytest.raises(ValueError):
        client.search(" ")


def test_catalog_fallback_and_cache_control():
    calls = []

    def serve(request):
        calls.append(request.url.path)
        if request.method == "POST":
            return httpx.Response(200, text="<h1>Search results</h1>")
        page = "listing" if request.url.path == "/all-scripts.html" else "movie"
        return httpx.Response(200, text=fixture(page))

    with imsdb.IMSDbClient(transport=httpx.MockTransport(serve), min_interval=0) as client:
        assert client.get_movie("Example").url == DETAIL
        assert calls == ["/search.php", "/all-scripts.html", "/Movie Scripts/Example Script.html"]
        client.get_movie("Example")
        assert len(calls) == 3
        client.clear_cache()
        client.all_scripts()
        assert len(calls) == 4


def test_details_and_comments(site):
    client, calls = site
    movie = client.get_movie(DETAIL)
    assert movie.title == "Example"
    assert movie.writers == ["Zoë Sample"] and movie.genres == ["Sci-Fi"]
    assert movie.script_date == "June 1997" and movie.release_date == "July 1999"
    assert movie.imsdb_opinion == "An original example."
    assert movie.imsdb_rating == 8 and movie.user_rating == 9.75
    assert movie.poster_url == "https://imsdb.com/posters/Example.jpg"
    assert movie.available and movie.script_url == SCRIPT
    comments = client.get_comments(movie)
    assert len(comments) == 2
    assert comments[0] == imsdb.Comment(
        "Example", DETAIL, "Test reader", 9, "First & second\nThird"
    )
    assert comments[1].rating is None
    assert client.get_movie(comments[0]) == movie
    assert len(calls) == 1


def test_no_screenplay(site):
    client, calls = site
    movie = client.get_movie("/Movie Scripts/Dark Knight, The Script.html")
    assert movie.user_rating is movie.imsdb_rating is movie.imsdb_opinion is None
    assert not movie.available and movie.poster_url is None and movie.writers == []
    assert client.get_comments(movie) == []
    with pytest.raises(imsdb.ScriptUnavailableError):
        client.get_script(movie)
    assert len(calls) == 1


def test_script_targets_and_export(site, tmp_path):
    client, calls = site
    result = client.search("Example")[0]
    script = client.get_script(result)
    assert script == client.get_script(SCRIPT) == client.get_script(DETAIL)
    assert script == client.get_script("Example") == client.get_script(script.movie)
    assert script.movie == client.get_movie(SCRIPT)
    assert client.get_comments(SCRIPT) == client.get_comments(DETAIL)
    assert len(calls) == 3
    assert script.text == (
        "    INT. WORKSHOP - DAWN\n\n          ZOË\n    Test & retest.\n"
        "    Keep the spaces.\n    Another paragraph.\n\n      END."
    )
    script.save_txt(tmp_path / "example.txt")
    script.save_json(tmp_path / "example.json")
    assert (tmp_path / "example.txt").read_bytes() == script.text.encode("utf-8")
    parsed = json.loads((tmp_path / "example.json").read_text(encoding="utf-8"))
    assert parsed == script.to_dict()
    assert parsed["movie"]["available"] is True
    assert parsed["movie"]["writers"] == ["Zoë Sample"]


@pytest.mark.parametrize(
    "target",
    [
        "https://imsdb.com.other.org/scripts/Example.html",
        "https://imsdb.com@other.org/scripts/Example.html",
        "http://localhost/scripts/Example.html",
        "//other.org/scripts/Example.html",
        "file:///scripts/Example.html",
        "https://imsdb.com/TV/Example.html",
        "https://imsdb.com/scripts/..%2fother.html",
        imsdb.MovieSummary("Example", "https://other.org/scripts/Example.html"),
    ],
)
def test_invalid_targets_make_no_requests(site, target):
    client, calls = site
    with pytest.raises(imsdb.InvalidURLError):
        client.get_script(target)
    assert not calls


def test_redirects_revalidated():
    calls = []

    def serve(request):
        calls.append(request.url.host)
        location = "/scripts/Second.html" if len(calls) == 1 else "https://elsewhere.org/"
        return httpx.Response(302, headers={"Location": location})

    with (
        imsdb.IMSDbClient(transport=httpx.MockTransport(serve), min_interval=0) as client,
        pytest.raises(imsdb.InvalidURLError),
    ):
        client.get_script(SCRIPT)
    assert calls == ["imsdb.com", "imsdb.com"]


@pytest.mark.parametrize(
    ("status", "url", "error"),
    [
        (404, DETAIL, imsdb.MovieNotFoundError),
        (410, SCRIPT, imsdb.ScriptUnavailableError),
        (403, SCRIPT, imsdb.NetworkError),
        (200, DETAIL, imsdb.ParseError),
        (200, SCRIPT, imsdb.ParseError),
    ],
)
def test_http_and_parse_failures(status, url, error):
    transport = httpx.MockTransport(lambda request: httpx.Response(status, text="<p>Oops</p>"))
    with imsdb.IMSDbClient(transport=transport) as client, pytest.raises(error):
        client.get_script(url)


def test_parse_failures_are_not_empty_results():
    with pytest.raises(imsdb.ParseError):
        parsers.listing("<h1>Under maintenance</h1>", allow_empty=True)
    with pytest.raises(imsdb.ParseError):
        parsers.screenplay('<td class="scrtext"><pre> </pre></td>')
    with pytest.raises(imsdb.InvalidURLError):
        parsers.movie_page(
            fixture("movie").replace("/scripts/", "https://other.org/scripts/"), DETAIL
        )


def test_scores_prefer_exact_numbers_and_multiline_drafts():
    page = fixture("movie").replace('8-stars.gif">', '8-stars.gif"> (7.60 out of 10)')
    assert parsers.movie_page(page, DETAIL)[0].imsdb_rating == 7.6
    html = '<p>\n <a href="/Movie Scripts/A (B) Script.html">A (B)</a>\n (Final\n draft)</p>'
    assert parsers.listing(html)[0].draft == "Final draft"


@pytest.mark.parametrize(("size", "expected"), [(0, 4), (1, 3), (2, 2)])
def test_bounded_page_cache(size, expected):
    calls = []

    def serve(request):
        calls.append(request.url.path)
        name = "home" if request.url.path == "/" else "listing"
        return httpx.Response(200, text=fixture(name))

    with imsdb.IMSDbClient(
        transport=httpx.MockTransport(serve), min_interval=0, cache_size=size
    ) as client:
        client.genres()
        client.languages()
        client.all_scripts()
        client.genres()
    assert len(calls) == expected


def test_retries_rate_limit_and_cache(monkeypatch):
    now = [10.0]
    starts = []

    def serve(request):
        starts.append(now[0])
        if len(starts) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        if request.url.path == "/":
            return httpx.Response(200, text=fixture("home"))
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    monkeypatch.setattr("imsdb_reader.client.time.monotonic", lambda: now[0])
    monkeypatch.setattr(
        "imsdb_reader.client.time.sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)
    )
    with imsdb.IMSDbClient(transport=httpx.MockTransport(serve), max_retries=1) as client:
        client.genres()
        client.latest_comments()
        with pytest.raises(imsdb.NetworkError):
            client.all_scripts()
    assert starts == [10.0, 13.0, 14.0, 15.0]
