"""Opt in explicitly. These checks never save live screenplays or comments."""

import os

import pytest

import imsdb_reader as imsdb

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("IMSDB_LIVE") != "1", reason="set IMSDB_LIVE=1"),
]


@pytest.fixture(scope="module")
def client():
    with imsdb.IMSDbClient() as session:
        yield session


def test_home_and_categories(client):
    assert "Sci-Fi" in client.genres()
    assert "French" in client.languages()
    assert client.last_added()[0].release_year
    assert client.newest_releases()[0].writers
    assert client.latest_comments()[0].rating is not None
    assert client.by_genre("Sci-Fi")
    assert client.by_letter("#")[0].title[0].isdigit()
    assert any("René Clément" in row.writers for row in client.by_language("French"))
    assert client.by_writer("René Clément")


def test_catalog_and_punctuation(client):
    rows = client.all_scripts()
    assert len(rows) > 1000
    rabbit = next(row for row in rows if row.title == "Who Framed Roger Rabbit?")
    assert "%3F" in rabbit.url
    assert client.get_movie(rabbit).title == rabbit.title


def test_exact_title_and_ratings(client):
    movie = client.get_movie("The Matrix")
    assert movie.title == "Matrix, The"
    assert movie.user_rating and movie.writers and movie.script_date
    assert client.get_comments(movie)[0].text
    assert client.search("zzzxxyyzznomatch") == []


def test_screenplay_by_url(client):
    script = client.get_script("https://imsdb.com/scripts/Alien.html")
    assert script.movie.title == "Alien"
    assert 100_000 < len(script.text) < 250_000
    assert "User Comments" not in script.text and "Back to IMSDb" not in script.text
    assert script.text == client.get_script(script.movie).text


def test_unavailable(client):
    movie = client.get_movie("The Dark Knight")
    assert movie.genres and not movie.available
    with pytest.raises(imsdb.ScriptUnavailableError):
        client.get_script(movie)
