"""Read the text of a public article page, respecting robots.txt. Nothing is stored."""

import re
from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "news-research/0.1"
MAX_BYTES = 5_000_000


class _Paragraphs(HTMLParser):
    """Collect the text of <p> elements outside of navigation and similar blocks."""

    SKIP = frozenset(
        {"script", "style", "nav", "footer", "aside", "form", "figure", "noscript"}
    )

    def __init__(self) -> None:
        super().__init__()
        self.skip = 0
        self.inside = False
        self.paragraphs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "p":
            self.inside = True
            self.paragraphs.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "p":
            self.inside = False

    def handle_data(self, data: str) -> None:
        if self.inside and not self.skip:
            self.paragraphs[-1] += data


def extract_text(page: str) -> str:
    parser = _Paragraphs()
    parser.feed(page)
    cleaned = (re.sub(r"\s+", " ", p).strip() for p in parser.paragraphs)
    # Very short paragraphs are captions, buttons or bylines.
    return "\n".join(dict.fromkeys(p for p in cleaned if len(p) >= 40))


@lru_cache(maxsize=100)
def _robots(origin: str) -> RobotFileParser:
    robots = RobotFileParser()
    try:
        response = httpx.get(
            f"{origin}/robots.txt",
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
    except httpx.HTTPError:
        robots.disallow_all = True
        return robots
    if response.status_code == 200:
        robots.parse(response.text.splitlines())
    elif response.status_code in (404, 410):
        robots.allow_all = True
    else:
        robots.disallow_all = True
    return robots


def fetch_text(url: str) -> str:
    """Return the article text, or an empty string if it is not allowed or not available."""
    parts = urlsplit(url)
    if not _robots(f"{parts.scheme}://{parts.netloc}").can_fetch(USER_AGENT, url):
        return ""
    try:
        response = httpx.get(
            url, timeout=15.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
    except httpx.HTTPError:
        return ""
    same_site = response.url.host.removeprefix("www.") == (
        parts.hostname or ""
    ).removeprefix("www.")
    is_page = "text/html" in response.headers.get("content-type", "")
    if (
        response.status_code != 200
        or not same_site
        or not is_page
        or len(response.content) > MAX_BYTES
    ):
        return ""
    return extract_text(response.text)
