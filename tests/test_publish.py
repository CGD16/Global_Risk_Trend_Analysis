from datetime import UTC, date, datetime

import pytest

from src import daily
from src.publish import mailer, site
from src.publish.render import render_page, render_text, split_summary
from src.schemas.news import Source
from src.schemas.ranking import RankedArticle, Ranking, ScoreBreakdown

NOW = datetime(2026, 12, 23, 4, 30, tzinfo=UTC)
DAY = date(2026, 12, 23)
CONFIG = mailer.MailConfig("smtp.example.org", 465, "me@example.org", "top-secret")


def story(headline, category="Geopolitical", url="https://a.example/1", selected=True):
    return RankedArticle(
        headline=headline,
        category=category,
        subcategory="X",
        total_score=60,
        score_breakdown=ScoreBreakdown(
            systemic_impact=20, novelty_escalation=14, urgency=10, source_reliability=16
        ),
        rationale="Reason",
        include_in_newsletter=selected,
        url=url,
        summary="First fact. [1][2] Second <b>fact</b>. [2]",
        sources=[
            Source(source_name=n, url=u, published_at=NOW)
            for n, u in (("ZDF", url), ("UN News", "https://b.example/2"))
        ],
    )


def ranking(*stories):
    return Ranking(
        window_end=NOW,
        scoring_rubric={},
        ranked_articles=list(stories),
        missing_categories=[],
        flagged_unconfirmed=[],
    )


def test_seven_boxes_in_the_agreed_order():
    page = render_page(
        ranking(story("Top story"), story("Debt story", "Economic")), DAY
    )
    ids = ["summary", "top-news", "economic", "environmental", "geopolitical", "societal",
           "technological"]  # fmt: skip
    positions = [page.index(f'id="{i}"') for i in ids]
    assert positions == sorted(positions)
    assert page.count('class="box"') == 7
    assert "Today's top story is from this category" in page
    assert page.count("No story in this category was confirmed") == 3


def test_every_sentence_links_to_its_sources():
    assert split_summary("A fact. [1][2] Another one. [2]") == [
        ("A fact.", [1, 2]),
        ("Another one.", [2]),
    ]
    page = render_page(ranking(story("Top story")), DAY)
    assert (
        'href="https://b.example/2" style="color:#d9400b;text-decoration:none;">[2]</a>'
        in page
    )


def test_untrusted_text_and_links_are_escaped():
    bad = story('<script>alert("x")</script>', url="javascript:alert(1)")
    page = render_page(ranking(bad), DAY) + site.render_index([(DAY, ranking(bad))])
    assert "<script>" not in page and "<b>fact" not in page
    assert 'href="javascript' not in page


def test_site_lists_newest_day_first(tmp_path):
    news, out = tmp_path / "news", tmp_path / "site"
    news.mkdir()
    for day, title in (
        ("2026-12-21", "Older"),
        ("2026-12-23", "Newest"),
        ("2026-12-22", "Middle"),
    ):
        (news / f"{day}_ranking.json").write_text(
            ranking(story(title)).model_dump_json()
        )
    (news / "2026-12-20_ranking.json").write_text(
        ranking(story("Hidden", selected=False)).model_dump_json()
    )
    assert site.build_site(news, out) == 3
    index = (out / "index.html").read_text()
    assert index.index("Newest") < index.index("Middle") < index.index("Older")
    assert "Hidden" not in index
    assert 'href="2026-12-22.html"' in index and (out / "2026-12-22.html").exists()


def test_recipients_file(tmp_path):
    path = tmp_path / "recipients.txt"
    path.write_text(
        "# list\nAnna <anna@example.org>\n\nANNA@example.org\nben@example.org\n"
    )
    assert mailer.load_recipients(path) == [
        ("Anna", "anna@example.org"),
        ("", "ben@example.org"),
    ]
    path.write_text("not an address\n")
    with pytest.raises(mailer.MailConfigError, match="line 1"):
        mailer.load_recipients(path)


class FakeServer:
    def __init__(self):
        self.messages = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        self.messages.append(message)


def test_separate_messages_and_no_second_delivery(monkeypatch, tmp_path):
    server = FakeServer()
    monkeypatch.setattr(mailer, "_connect", lambda config: server)
    people = [("Anna", "anna@example.org"), ("", "ben@example.org")]
    args = (ranking(story("Top story")), DAY, people, CONFIG, tmp_path / "sent.log")
    assert mailer.send_newsletter(*args) == (2, 0)
    assert mailer.send_newsletter(*args) == (0, 0)
    assert len(server.messages) == 2
    first = server.messages[0]
    assert (
        "ben@example.org" not in first.as_string()
        and "top-secret" not in first.as_string()
    )
    assert "Hey Anna," in first.get_body(("html",)).get_content()
    assert "First fact. [1][2]" in first.get_body(("plain",)).get_content()


def test_missing_settings_are_named_without_values(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_PASSWORD", "top-secret")
    monkeypatch.delenv("SMTP_USER", raising=False)
    with pytest.raises(mailer.MailConfigError) as error:
        mailer.MailConfig.from_environment()
    assert "SMTP_USER" in str(error.value) and "top-secret" not in str(error.value)


def test_waiting_time():
    assert daily.seconds_until("05:00", datetime(2026, 12, 23, 4, 40)) == 1200
    assert daily.seconds_until("05:00", datetime(2026, 12, 23, 9, 0)) == 0


def test_text_version_contains_sources():
    assert "[2] UN News: https://b.example/2" in render_text(
        ranking(story("Top story")), DAY
    )
