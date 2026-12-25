import smtplib
import time
from datetime import UTC, date, datetime

import pytest

from src import daily
from src.publish import mailer, site, welcome
from src.publish.render import (
    ACCENT,
    CATEGORY_COLORS,
    render_page,
    render_text,
    split_summary,
)
from src.publish.theme import COLORS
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


def test_each_category_has_its_own_colour():
    top, debt = story("Top story"), story("Debt story", "Economic")
    page = render_page(ranking(top, debt), DAY, email=True)
    index = site.render_index([(DAY, ranking(top, debt))])
    assert len(set(CATEGORY_COLORS.values())) == 5
    assert all(f"border:2px solid {c}" in page for c in CATEGORY_COLORS.values())
    assert 'background:var(--economic)"></i>Economic' in index
    assert "</i>Societal" not in index
    assert 'aria-label="Economic:"></i>Debt story' in index


def test_every_sentence_links_to_its_sources():
    assert split_summary("A fact. [1][2] Another one. [2]") == [
        ("A fact.", [1, 2]),
        ("Another one.", [2]),
    ]
    page = render_page(ranking(story("Top story")), DAY, email=True)
    assert (
        f'href="https://b.example/2" style="color:{ACCENT};text-decoration:none;">[2]</a>'
        in page
    )


def test_name_in_the_email_links_to_the_start_page():
    day = ranking(story("Top story"))
    page = render_page(day, DAY, email=True, site_url="https://news.example/site/")
    assert 'href="https://news.example/site/index.html"' in page
    assert 'href="https://news.example/site/2026-12-23.html"' in page
    assert "index.html" not in render_page(day, DAY, email=True)  # no address, no dead link


def test_dark_mode_is_for_the_website_only():
    day = ranking(story("Top story"))
    email = render_page(day, DAY, email=True)
    assert "var(--" not in email and "<script" not in email and "<button" not in email
    for page in (render_page(day, DAY), site.render_index([(DAY, day)])):
        body = page.split("</style>")[-1]
        assert page.count('class="theme"') == 1 and "prefers-color-scheme:dark" in page
        assert "localStorage" in page and '"?theme="' in page  # shared by all pages
        # No fixed light colour is left, or it would shine in the dark. White is only text.
        assert "background:#fff" not in body
        assert not [v[0] for name, v in COLORS.items() if name != "surface" and v[0] in body]


def test_untrusted_text_and_links_are_escaped():
    bad = story('<script>alert("x")</script>', url="javascript:alert(1)")
    page = render_page(ranking(bad), DAY) + site.render_index([(DAY, ranking(bad))])
    assert "<script>alert" not in page and "<b>fact" not in page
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


def test_short_network_problem_only_delays_the_newsletter(monkeypatch, tmp_path):
    server, waits = FakeServer(), []
    results = [TimeoutError(), smtplib.SMTPServerDisconnected(), server]

    def connect(config):
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(mailer, "_connect", connect)
    monkeypatch.setattr(mailer.time, "sleep", waits.append)
    args = (ranking(story("Top story")), DAY, [("", "a@example.org")], CONFIG)
    assert mailer.send_newsletter(*args, tmp_path / "sent.log") == (1, 0)
    assert waits == [30, 60] and len(server.messages) == 1


@pytest.mark.parametrize(
    ("error", "tries"),
    [(smtplib.SMTPAuthenticationError(535, b"wrong"), 1), (TimeoutError(), 5)],
)
def test_wrong_password_is_not_repeated(monkeypatch, tmp_path, error, tries):
    calls = []

    def connect(config):
        calls.append(config)
        raise error

    monkeypatch.setattr(mailer, "_connect", connect)
    monkeypatch.setattr(mailer.time, "sleep", lambda seconds: None)
    args = (ranking(story("Top story")), DAY, [("", "a@example.org")], CONFIG)
    with pytest.raises(type(error)):
        mailer.send_newsletter(*args, tmp_path / "sent.log")
    assert len(calls) == tries


def test_new_members_get_the_latest_issue_once(monkeypatch, tmp_path):
    server = FakeServer()
    monkeypatch.setattr(mailer, "_connect", lambda config: server)
    monkeypatch.setattr(welcome.MailConfig, "from_environment", lambda: CONFIG)
    people = [("", "old@example.org"), ("Anna", "Anna@example.org")]
    monkeypatch.setattr(welcome, "load_recipients", lambda: people)
    assert welcome.welcome(tmp_path) == (0, 0)  # no issue yet
    for day, title in (("2026-12-22", "Older"), ("2026-12-23", "Newest")):
        (tmp_path / f"{day}_ranking.json").write_text(ranking(story(title)).model_dump_json())
    (tmp_path / "2026-12-20_sent.log").write_text("OLD@example.org\n")
    assert welcome.welcome(tmp_path) == (1, 0)
    assert "Anna@example.org" in server.messages[0]["To"]
    assert server.messages[0]["Subject"].startswith("Newest")
    assert welcome.welcome(tmp_path) == (0, 0)
    # The daily run of the same issue does not send it again.
    args = (ranking(story("Newest")), DAY, people[1:], CONFIG)
    assert mailer.send_newsletter(*args, tmp_path / "2026-12-23_sent.log") == (0, 0)


def test_half_typed_addresses_are_not_used(tmp_path):
    path = tmp_path / "recipients.txt"
    path.write_text("anna@exam")
    start = time.monotonic()
    welcome.wait_until_saved(path, 0.3)
    assert time.monotonic() - start >= 0.2


def test_missing_settings_are_named_without_values(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("SMTP_PASSWORD", "top-secret")
    monkeypatch.delenv("SMTP_USER", raising=False)
    with pytest.raises(mailer.MailConfigError) as error:
        mailer.MailConfig.from_environment()
    assert "SMTP_USER" in str(error.value) and "top-secret" not in str(error.value)


def test_sender_can_differ_from_the_login(monkeypatch):
    for name, value in {
        "SMTP_HOST": "smtp.example.org",
        "SMTP_USER": "login@relay.example",
        "SMTP_PASSWORD": "top-secret",
        "SMTP_FROM": "news@example.org",
    }.items():
        monkeypatch.setenv(name, value)
    config = mailer.MailConfig.from_environment()
    args = (ranking(story("Top story")), DAY, "Anna", "anna@example.org")
    message = mailer.build_message(*args, config)
    assert "news@example.org" in message["From"]
    assert "login@relay.example" not in message.as_string()
    assert "me@example.org" in mailer.build_message(*args, CONFIG)["From"]


def test_waiting_time():
    assert daily.seconds_until("05:00", datetime(2026, 12, 23, 4, 40)) == 1200
    assert daily.seconds_until("05:00", datetime(2026, 12, 23, 9, 0)) == 0


def test_text_version_contains_sources():
    assert "[2] UN News: https://b.example/2" in render_text(
        ranking(story("Top story")), DAY
    )


def test_stories_name_their_subcategory():
    item = story("Flood", category="Environmental")
    item.subcategory = "Extreme weather events (floods, heatwaves, etc.)"
    page = render_page(ranking(item), DAY, email=True)
    assert "Environmental &middot; Extreme weather events &middot; 2 independent" in page
    assert "Risk score 60/100 | Extreme weather events\n" in render_text(
        ranking(item), DAY
    )
