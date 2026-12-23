"""Read public RSS/RDF news feeds with bounded HTTP requests."""

import html
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import httpx

from src.schemas.news import Article
from src.tools.search import SearchToolError

MAX_BYTES = 5_000_000


def parse_datetime(value: str | None) -> datetime | None:
    """Return an aware datetime, or None if the value has no clear point in time."""
    if not value:
        return None
    for parse in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            parsed = parse(value.strip())
        except (ValueError, TypeError, OverflowError):
            continue
        return parsed if parsed.tzinfo else None
    return None


def _plain(value: str | None) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def parse_feed(content: bytes, publisher: str) -> list[Article]:
    articles = []
    for item in ElementTree.fromstring(content).iter():
        if item.tag.rsplit("}", 1)[-1] != "item":
            continue
        # Ignore XML namespaces so RSS 2.0 and RDF feeds look the same.
        fields = {child.tag.rsplit("}", 1)[-1]: child.text for child in item}
        published = parse_datetime(fields.get("pubDate") or fields.get("date"))
        title, url = _plain(fields.get("title")), (fields.get("link") or "").strip()
        if published and title and url.startswith(("https://", "http://")):
            teaser = _plain(fields.get("description"))
            articles.append(
                Article(
                    title=title,
                    url=url,
                    publisher=publisher,
                    published_at=published,
                    teaser=teaser,
                    text=teaser,
                )
            )
    return articles


def fetch_feed(url: str, publisher: str) -> list[Article]:
    try:
        response = httpx.get(
            url,
            timeout=20.0,
            follow_redirects=True,
            headers={"User-Agent": "news-research/0.1"},
        )
        response.raise_for_status()
        if len(response.content) > MAX_BYTES:
            raise ValueError("Feed too large")
        return parse_feed(response.content, publisher)
    except (httpx.HTTPError, ElementTree.ParseError, ValueError) as exc:
        raise SearchToolError(f"Feed failed: {publisher}") from exc
