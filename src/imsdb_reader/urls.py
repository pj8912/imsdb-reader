"""Normalize the site's relative links before httpx sees them."""

import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from .exceptions import InvalidURLError

BASE = "https://imsdb.com/"


def site_url(link: str, base: str = BASE) -> str:
    """Only produce HTTPS URLs on the canonical IMSDb host."""
    link = link.strip()
    if not link or "\\" in link or any(ord(c) < 32 for c in link):
        raise InvalidURLError(f"Invalid IMSDb link: {link!r}")
    # A few detail links contain a literal '?' in the filename. It must be
    # escaped before URL parsing, or the server receives a truncated path.
    link = re.sub(r"\?(?=[^/?#]*\.html(?:#.*)?$)", "%3F", link, flags=re.IGNORECASE)
    try:
        parsed = urlsplit(urljoin(base, link))
    except ValueError as exc:
        raise InvalidURLError(f"Invalid IMSDb link: {link!r}") from exc
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in (
        "imsdb.com",
        "www.imsdb.com",
    ):
        raise InvalidURLError(f"Only IMSDb URLs are supported: {link!r}")
    path = quote(parsed.path, safe="/%,:!$&'()*+;=@")
    return BASE + path.lstrip("/") + ("?" + parsed.query if parsed.query else "")


def is_detail(url: str) -> bool:
    return bool(
        re.fullmatch(
            r"/Movie Scripts/[^/\\]+ Script\.html", unquote(urlsplit(url).path), re.IGNORECASE
        )
    )


def is_screenplay(url: str) -> bool:
    return bool(re.fullmatch(r"/scripts/[^/\\]+\.html", unquote(urlsplit(url).path), re.IGNORECASE))


def target_url(link: str) -> str:
    url = site_url(link)
    if not (is_detail(url) or is_screenplay(url)):
        raise InvalidURLError(f"Expected an IMSDb movie or screenplay URL: {link!r}")
    return url
