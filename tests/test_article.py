import httpx
import pytest

from src.agents import news_agent
from src.tools import article

LONG = "This paragraph is long enough to count as article text."
PAGE = f"""<html><nav><p>{LONG} Menu</p></nav><p>{LONG}</p><p>Share</p><p>{LONG}</p>
<script>var x = "<p>{LONG} Script</p>"</script><p>Second <b>part</b> &amp; many more words in this one.</p>"""


def serve(monkeypatch, robots, status=200, final_url=None):
    article._robots.cache_clear()
    requested = []

    def get(url, **kwargs):
        requested.append(url)
        if url.endswith("robots.txt"):
            return httpx.Response(status, text=robots, request=httpx.Request("GET", url))
        request = httpx.Request("GET", final_url or url)
        return httpx.Response(200, html=PAGE, request=request)

    monkeypatch.setattr(article.httpx, "get", get)
    return requested


def test_text_without_menus_scripts_and_duplicates(monkeypatch):
    serve(monkeypatch, "User-agent: *\nDisallow: /private/")
    text = article.fetch_text("https://example.org/news/1")
    assert text == f"{LONG}\nSecond part & many more words in this one."


@pytest.mark.parametrize(
    ("robots", "status"), [("User-agent: *\nDisallow: /news/", 200), ("", 403), ("", 500)]
)
def test_forbidden_pages_are_not_requested(monkeypatch, robots, status):
    requested = serve(monkeypatch, robots, status)
    assert article.fetch_text("https://example.org/news/1") == ""
    assert len(requested) == 1


def test_redirect_to_another_site_is_ignored(monkeypatch):
    serve(monkeypatch, "", final_url="https://consent.example.com/")
    assert article.fetch_text("https://example.org/news/1") == ""


def test_teaser_is_kept_if_page_has_no_text(monkeypatch):
    from test_news import article as make

    monkeypatch.setattr(news_agent, "fetch_text", lambda url: "")
    assert news_agent.with_full_text([make("BBC", "Teaser")])[0].text == "Teaser"
    monkeypatch.setattr(news_agent, "fetch_text", lambda url: "Longer full text")
    assert news_agent.with_full_text([make("BBC", "Teaser")])[0].text == "Longer full text"
