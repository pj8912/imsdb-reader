"""Pure HTML parsers. No function here performs network requests."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup, Tag

from .exceptions import ParseError
from .models import Comment, LatestComment, Movie, MovieSummary
from .urls import is_detail, is_screenplay, site_url

_DETAIL_LINK = re.compile(r"/Movie(?:%20| )Scripts/", re.IGNORECASE)
_RATING = re.compile(r"(\d+(?:\.\d+)?)\s*(?:out\s+of|/)\s*10\b", re.IGNORECASE)


def decode(data: bytes) -> str:
    # The server sometimes declares UTF-8 for old, Windows-1252 encoded pages.
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _clean(text: str) -> str:
    return " ".join(text.split())


def _rating(text: str) -> float | None:
    match = _RATING.search(text)
    return float(match[1]) if match else None


def _writers(lines: Iterable[str]) -> list[str]:
    text = ",".join(lines)
    text = re.sub(r"^Written by\s*:?\s*", "", text.strip(), flags=re.IGNORECASE)
    return [_clean(name) for name in text.split(",") if name.strip()]


def _detail_link(container: Tag) -> Tag | None:
    for link in container.find_all("a", href=_DETAIL_LINK):
        if is_detail(site_url(link["href"])):
            return link
    return None


def listing(html: str, *, allow_empty: bool = False) -> list[MovieSummary]:
    """Catalog, search, author, alphabetical, and genre pages share this markup."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for paragraph in soup.find_all("p"):
        link = _detail_link(paragraph)
        if not link:
            continue
        title = _clean(link.get_text())
        suffix = " ".join(s.get_text() for s in link.next_siblings)
        draft = re.match(r"^\s*\((.*?)\)", suffix, flags=re.DOTALL)
        credit = paragraph.find("i")
        rows.append(
            MovieSummary(
                title=title,
                url=site_url(link["href"]),
                draft=(_clean(draft[1]) or None) if draft else None,
                writers=_writers(credit.stripped_strings) if credit else [],
            )
        )
    if not rows:
        headings = [_clean(h.get_text()).lower() for h in soup.find_all("h1")]
        if not (
            allow_empty
            and any(h.startswith(("search results", "scripts written by")) for h in headings)
        ):
            raise ParseError("Expected an IMSDb movie listing.")
    return rows


def home(html: str) -> BeautifulSoup:
    # Homepage tables omit closing tags on several links, rows and cells.
    return BeautifulSoup(html, "html5lib")


def categories(soup: BeautifulSoup, kind: str) -> dict[str, str]:
    result = {}
    for link in soup.find_all("a", href=re.compile(rf"/{kind}/", re.IGNORECASE)):
        url = site_url(link["href"])
        name = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        if name:
            result[name] = url
    if not result:
        raise ParseError(f"Missing {kind} navigation on IMSDb.")
    return result


def _section(soup: BeautifulSoup, title: str, css: str | None = None) -> Tag:
    section = soup.select_one(css) if css else None
    if section is None:
        label = soup.find(string=re.compile(rf"^\s*{re.escape(title)}\s*$", re.IGNORECASE))
        section = label.find_parent("table") if label else None
    if not section:
        raise ParseError(f"Missing {title!r} on the IMSDb homepage.")
    return section


def featured(soup: BeautifulSoup, *, newest: bool) -> list[MovieSummary]:
    section = (
        _section(soup, "Newest releases", "table.newest-releases")
        if newest
        else _section(soup, "Last added", "table.latest-scripts")
    )
    rows = []
    for link in section.find_all("a", href=_DETAIL_LINK):
        cell = link.find_parent("td")
        if not cell:
            continue
        lines = list(cell.stripped_strings)
        year = re.search(r"\((\d{4})\)", cell.get_text())
        credits = next(
            (i for i, line in enumerate(lines) if line.lower().startswith("written by")), None
        )
        rows.append(
            MovieSummary(
                title=_clean(link.get_text()),
                url=site_url(link["href"]),
                writers=_writers(lines[credits:]) if credits is not None else [],
                release_year=int(year[1]) if year else None,
            )
        )
    if not rows:
        raise ParseError("Expected featured movies on the IMSDb homepage.")
    return rows


def latest_comments(soup: BeautifulSoup) -> list[LatestComment]:
    section = _section(soup, "Latest Comments")
    result = []
    for row in section.find_all("tr"):
        link = _detail_link(row)
        if link:
            result.append(
                LatestComment(
                    _clean(link.get_text()), site_url(link["href"]), _rating(row.get_text(" "))
                )
            )
    return result


def _field(table: Tag, label: str) -> str | None:
    """Read values between consecutive bold labels, omitting ads and the read link."""
    marker = table.find("b", string=re.compile(rf"^\s*{re.escape(label)}\s*:?\s*$", re.IGNORECASE))
    if not marker:
        return None
    parts = []
    star_rating = None
    for node in marker.next_siblings:
        if node.name == "b" or (node.name == "a" and "/scripts/" in node.get("href", "")):
            break
        if node.name == "img":
            stars = re.search(r"/(\d+)-stars?\.", node.get("src", ""))
            if stars:
                star_rating = f"{stars[1]}/10"
        else:
            parts.append(node.get_text(" "))
    text = _clean(" ".join(parts)).lstrip(": ")
    if not text and label == "IMSDb rating":
        return star_rating
    return None if text.lower() in ("", "none available", "not available", "n/a") else text


def movie_page(html: str, url: str) -> tuple[Movie, list[Comment]]:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.script-details")
    if not table or not table.h1:
        raise ParseError(f"Missing movie details at {url}")
    for ad in table.select("script, ins, style"):
        ad.decompose()
    title = re.sub(r"\s+Script$", "", _clean(table.h1.get_text()), flags=re.IGNORECASE)
    if not title:
        raise ParseError(f"Missing movie title at {url}")
    poster = table.select_one("img.avimg[src], img[src*='/posters/']")
    poster_src = poster["src"] if poster else ""
    script_url = None
    for anchor in table.find_all("a", href=re.compile(r"/scripts/", re.IGNORECASE)):
        candidate = site_url(anchor["href"])
        if is_screenplay(candidate):
            script_url = candidate
            break
    movie = Movie(
        title=title,
        url=url,
        writers=[_clean(a.get_text()) for a in table.select("a[href*='writer.php?']")],
        genres=[_clean(a.get_text()) for a in table.select("a[href*='/genre/']")],
        script_date=_field(table, "Script Date"),
        release_date=_field(table, "Movie Release Date"),
        imsdb_opinion=_field(table, "IMSDb opinion"),
        imsdb_rating=_rating(_field(table, "IMSDb rating") or ""),
        user_rating=_rating(_field(table, "Average user rating") or ""),
        poster_url=site_url(poster_src) if poster_src and "no-poster" not in poster_src else None,
        script_url=script_url,
    )
    comments = []
    for review in soup.select("table.script-comments p"):
        if not review.br:
            continue
        author = _clean(review.b.get_text()) if review.b else None
        header = " ".join(s.get_text() for s in review.br.previous_siblings)
        body = "".join("\n" if s.name == "br" else s.get_text() for s in review.br.next_siblings)
        comments.append(Comment(title, url, author, _rating(header), body.strip()))
    return movie, comments


def screenplay(html: str) -> tuple[str, str | None]:
    """Return screenplay text and the detail backlink, excluding the site footer."""
    soup = BeautifulSoup(html, "html.parser")
    container = soup.select_one("td.scrtext")
    if not container:
        raise ParseError("Missing IMSDb screenplay container.")
    link = _detail_link(container)
    backlink = site_url(link["href"]) if link else None
    for unwanted in container.select("script, style, ins, title, noscript"):
        unwanted.decompose()
    for table in container.find_all("table"):
        if table.h1 or table.find("a", href=_DETAIL_LINK):
            table.decompose()
    for br in container.find_all("br"):
        br.replace_with("\n")
    # Some screenplays contain nested pre elements and others have siblings.
    # Each top-level block already includes the contents of its descendants.
    blocks = [pre.get_text() for pre in container.find_all("pre") if not pre.find_parent("pre")]
    text = "\n".join(blocks).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    if not text.strip():
        raise ParseError("IMSDb returned an empty or unrecognized screenplay.")
    return text.strip("\n"), backlink
