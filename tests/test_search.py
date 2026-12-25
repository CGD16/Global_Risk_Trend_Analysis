import re
from datetime import date
from html import unescape
from urllib.parse import parse_qs

from src.publish import search, site
from src.publish.render import render_page
from tests.test_publish import DAY, ranking, story

FLOODS = "Extreme weather events (floods, heatwaves, etc.)"


def flood(title="Flood"):
    item = story(title, category="Environmental")
    item.subcategory = FLOODS
    return item


def test_story_line_leads_to_an_existing_filter():
    day = ranking(story("Top"), flood())
    page = render_page(day, DAY)
    query = re.search(r'search\.html#([^"]*)"[^>]*>Extreme weather events</a>', page)[1]
    (value,) = parse_qs(query)["risk"]
    assert value == "Extreme weather events"
    assert f'name="risk" value="{value}">' in search.render_search([(DAY, day)])
    assert "search.html" not in render_page(
        day, DAY, email=True
    )  # emails have no search


def test_search_lists_all_selected_stories_of_all_days():
    older = date(2026, 12, 20)
    days = [
        (DAY, ranking(story("Top"), flood("New flood"))),
        (older, ranking(flood("Old flood"), story("Hidden", selected=False))),
    ]
    page = search.render_search(days)
    assert page.count("<li data-category=") == 3 and "Hidden" not in page
    assert "</i>Environmental <small>2</small>" in page
    assert "Extreme weather events <small>2</small>" in page
    # Every result leads to a place that exists on the page of its day.
    for day, items in days:
        targets = re.findall(rf'href="{day}\.html#(story-\d+)">\s*<b>([^<]+)', page)
        shown = render_page(items, day)
        assert targets
        for anchor, title in targets:
            assert f'id="{anchor}"' in shown
            assert unescape(title) in shown.split(f'id="{anchor}"')[1].split("</h3>")[0]


def test_search_escapes_untrusted_text():
    page = search.render_search([(DAY, ranking(story("<script>alert(1)</script>")))])
    assert "<script>alert(1)" not in page


def test_site_contains_the_search_page(tmp_path):
    news, out = tmp_path / "news", tmp_path / "site"
    news.mkdir()
    (news / "2026-12-23_ranking.json").write_text(ranking(flood()).model_dump_json())
    site.build_site(news, out)
    assert "Flood" in (out / "search.html").read_text()
    assert 'href="search.html"' in (out / "index.html").read_text()
