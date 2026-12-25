import json
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest

from src.agents import news_agent
from src.schemas.news import Article
from src.schemas.research import SearchRequest, SearchResult
from src.tools import tavily
from src.tools.rss import parse_datetime, parse_feed

NOW = datetime(2026, 12, 23, 20, 0, tzinfo=UTC)
START = NOW - timedelta(hours=24)
REAL_SOURCES = news_agent.SOURCES_PATH
# Test publishers, independent of the real list in data/news_sources.json.
SOURCES = {
    "BBC": {"domains": ["bbc.com"], "feeds": ["https://feeds.example/bbc"]},
    "AP": {"domains": ["apnews.com"], "feeds": []},
    "NPR": {"domains": ["npr.org"], "feeds": []},
    "ZDF": {"domains": ["zdfheute.de"], "feeds": []},
    "FT": {"domains": ["ft.com"], "feeds": []},
    "Al Jazeera": {"domains": ["aljazeera.com"], "feeds": []},
}


def article(publisher="BBC", text="", url=None, hours=1, title="Quake hits X"):
    domain = SOURCES[publisher]["domains"][0]
    return Article(
        title=title,
        url=url or f"https://{domain}/news/articles/{abs(hash((publisher, text)))}",
        publisher=publisher,
        published_at=NOW - timedelta(hours=hours),
        text=text,
        teaser=text,
    )


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.bbc.com/news/articles/abc123", "BBC"),
        ("https://www.aljazeera.com/", None),
        ("https://www.aljazeera.com/opinions/2026/12/23/some-column", None),
        ("https://notbbc.com/news/articles/abc", None),
        ("https://bbc.com.evil.example/news/articles/abc", None),
        ("https://www.ft.com/video/98455107", None),
        ("https://fr.bbc.com/news/articles/abc123", None),
        ("https://www.bbc.com/french/news/abc123", None),
        ("https://www.bbc.com/news/release.es.html", None),
        ("https://www.bbc.com/news/release.en.html", "BBC"),
        ("https://www.bbc.com/news/uk/politics/story-1", "BBC"),
    ],
)
def test_only_articles_of_trusted_publishers(url, expected):
    assert news_agent.publisher_of(url, SOURCES) == expected


def test_window_is_exactly_24_hours():
    kept = news_agent._recent([article(hours=h) for h in (0, 23.9, 24.1, -1)], START, NOW)
    assert len(kept) == 2


def test_dates_without_clear_time_are_rejected():
    assert parse_datetime("2026-12-23") is None
    assert parse_datetime("yesterday") is None
    assert parse_datetime("Wed, 23 Dec 2026 10:00:00 GMT").hour == 10


def test_feed_formats_and_html():
    rss = b"""<rss><channel><item><title>A &amp; B</title><link>https://x.org/1</link>
    <description>&lt;p&gt;Text&lt;/p&gt;</description>
    <pubDate>Wed, 23 Dec 2026 10:00:00 GMT</pubDate></item>
    <item><title>No date</title><link>https://x.org/2</link></item></channel></rss>"""
    rdf = b"""<r:RDF xmlns:r="urn:r" xmlns="urn:x" xmlns:dc="urn:d"><item><title>C</title>
    <link>https://x.org/3</link><dc:date>2026-12-23T10:00:00Z</dc:date></item></r:RDF>"""
    assert [(a.title, a.teaser) for a in parse_feed(rss, "BBC")] == [("A & B", "Text")]
    assert [a.title for a in parse_feed(rdf, "DW")] == ["C"]


def test_agency_copies_do_not_count_as_second_source():
    story = " ".join(f"word{i}" for i in range(60))
    ap = article("AP", story)
    assert len(news_agent.independent([ap, article("NPR", story + " extra")])) == 1
    assert len(news_agent.independent([ap, article("NPR", "KYIV (AP) — Other words here")])) == 1
    wire = article("BBC", "KYIV (AFP) — Something else entirely")
    other_wire = article("ZDF", "PARIS (AFP) - Different words about it")
    assert len(news_agent.independent([wire, other_wire])) == 1
    assert len(news_agent.independent([ap, article("BBC", "A separate report")])) == 2


def summarize(monkeypatch, headline, shared, details, checks):
    """`checks` holds (supported_by, contradicted_by, issue) for the headline and each sentence."""
    replies = {
        "news_summary": {"headline": headline, "shared": shared, "details": details},
        "news_verify": {
            "checks": [
                {"id": i, "supported_by": s, "contradicted_by": c, "issue": issue}
                for i, (s, c, issue) in enumerate(checks, start=1)
            ]
        },
    }
    monkeypatch.setattr(
        news_agent, "_ask", lambda name, payload, schema, n: schema.model_validate(replies[name])
    )
    return news_agent.write_checked_summary(
        "Quake", [article("BBC", "20 dead"), article("AP", "At least 20 killed")]
    )


def test_unsupported_contradicted_and_wrong_numbers_are_dropped(monkeypatch):
    title, facts, removed = summarize(
        monkeypatch,
        "Quake hits X",
        ["Quake killed 20.", "Quake killed 99."],
        ["Disputed.", "Mr X is guilty.", "Not checked."],
        [
            ([1, 2], [], "none"),
            ([1, 2], [], "none"),
            ([1, 2], [], "none"),
            ([1], [2], "none"),
            ([1, 2], [], "presumption_of_guilt"),
        ],
    )
    assert title == "Quake hits X"
    assert [(f.text, f.sources, f.confirmed) for f in facts] == [
        ("Quake killed 20.", ["BBC", "AP"], True)
    ]
    assert [r.reason for r in removed] == [
        "not supported by a source",
        "contradicted by AP",
        "presumption_of_guilt",
        "not checked",
    ]


@pytest.mark.parametrize("check", [([1], [], "none"), ([1, 2], [], "opinion"), ([1], [2], "none")])
def test_unconfirmed_headline_is_replaced(monkeypatch, check):
    title, facts, _ = summarize(
        monkeypatch, "Bold claim", ["Quake killed 20."], [], [check, ([1, 2], [], "none")]
    )
    assert title == "Quake killed 20"
    assert [f.text for f in facts] == ["Quake killed 20."]


class FakeTool:
    def __init__(self, results):
        self.results, self.requests = results, []

    def search(self, request):
        self.requests.append(request)
        return self.results


def run_pipeline(monkeypatch, tmp_path, results, match_ids):
    """One BBC article in the feed; searches return `results`."""
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(SOURCES))
    monkeypatch.setattr(news_agent, "SOURCES_PATH", path)
    bbc = article("BBC", "20 dead in X")
    monkeypatch.setattr(
        news_agent, "fetch_feed", lambda url, name: [bbc] if name == "BBC" else []
    )

    monkeypatch.setattr(news_agent, "fetch_text", lambda url: "")

    def ask(name, payload, schema, max_tokens):
        reply = {
            "news_classify": lambda: {
                "items": [{"id": a["id"], "risk": 1} for a in payload["articles"]]
            },
            "news_cluster": lambda: {"events": [{"headline": "Quake hits X", "ids": [1, 99]}]},
            "news_match": lambda: {"ids": match_ids},
            "news_summary": lambda: {"headline": "Quake hits X", "shared": ["20 died in X."], "details": []},
            "news_verify": lambda: {
                "checks": [
                    {"id": i, "supported_by": [1, 2], "contradicted_by": [], "issue": "none"}
                    for i in (1, 2)
                ]
            },
        }[name]()
        return schema.model_validate(reply)

    monkeypatch.setattr(news_agent, "_ask", ask)
    tool = FakeTool([])
    original = news_agent.find_second_source

    def follow_up(*args):
        tool.results = results
        return original(*args)

    monkeypatch.setattr(news_agent, "find_second_source", follow_up)
    return news_agent.scout_news(tool, ["Environmental"], NOW), tool


def ap_result(published_at):
    return SearchResult(
        title="Quake",
        url="https://apnews.com/article/quake-1",
        published_at=published_at,
        text="At least 20 killed",
    )


def test_second_source_confirms_event(monkeypatch, tmp_path):
    report, tool = run_pipeline(monkeypatch, tmp_path, [ap_result(NOW - timedelta(hours=2))], [1])
    assert [s.source_name for s in report.events[0].sources] == ["AP", "BBC"]
    assert report.events[0].summary == "20 died in X. [1][2]"
    assert report.unconfirmed == []
    # Two category searches, one follow-up, then the broad search as there is only one event.
    assert [r.query for r in tool.requests][3:] == ["climate disaster news"]
    assert tool.requests[0].news and "apnews.com" in tool.requests[0].domains


@pytest.mark.parametrize(
    ("published_at", "ids"),
    [(NOW - timedelta(hours=2), []), (NOW - timedelta(hours=30), [1]), (None, [1])],
)
def test_single_source_event_is_not_published(monkeypatch, tmp_path, published_at, ids):
    report, _ = run_pipeline(monkeypatch, tmp_path, [ap_result(published_at)], ids)
    assert report.events == []
    assert report.unconfirmed[0].reason == "Only one independent source"


def test_broader_steps_and_search_limit(monkeypatch, tmp_path):
    monkeypatch.setitem(SOURCES["ZDF"], "specialist", True)
    _, tool = run_pipeline(monkeypatch, tmp_path, [], [])
    follow_up, broad, specialist = tool.requests[2:]
    assert (follow_up.query, broad.query) == ("Quake hits X", "climate disaster news")
    assert "apnews.com" in broad.domains
    assert (specialist.query, specialist.domains) == (broad.query, ("zdfheute.de",))
    monkeypatch.setattr(news_agent, "MAX_SEARCHES", 2)
    _, tool = run_pipeline(monkeypatch, tmp_path, [], [])
    assert len(tool.requests) == 2


def test_loaded_articles_are_compared_by_names():
    event = article("BBC", "IMF approves loan for Ukraine", title="IMF approves loan for Ukraine")
    german = article("ZDF", "", title="IMF gibt Kredit an Ukraine frei")
    others = [article("AP", "", title="Storm in Texas"), article("BBC", "x", title=event.title)]
    assert news_agent.related("IMF approves loan", [event], [event, german, *others]) == [german]


def test_event_is_not_published_twice(monkeypatch):
    first = article("BBC", "a", title="Quake in Peru kills 20 near Lima")
    second = article("ZDF", "b", title="Peru: 20 Tote bei Beben nahe Lima")
    other = article("AP", "c", title="Storm in Texas")
    run = news_agent.Run(None, SOURCES, START, NOW, [first, second, other], 0, {first.url})
    monkeypatch.setattr(news_agent, "_ask", lambda *a: news_agent.Matches(ids=[1]))
    assert news_agent.already_published("Quake in Peru", [second], run)
    assert not news_agent.already_published("Storm in Texas", [other], run)


def test_tavily_news_mode(monkeypatch):
    def fake_open(request, timeout):
        payload = json.loads(request.data)
        assert payload["topic"] == "news"
        assert payload["time_range"] == "day" and "start_date" not in payload
        assert payload["include_domains"] == ["apnews.com"]
        assert payload["include_raw_content"] == "text"
        item = {
            "title": "T",
            "url": "https://apnews.com/article/1",
            "published_date": "Wed, 23 Dec 2026 10:00:00 GMT",
            "raw_content": "Full",
        }
        return BytesIO(json.dumps({"results": [item]}).encode())

    monkeypatch.setattr(tavily, "urlopen", fake_open)
    request = SearchRequest(
        query="Quake", start_date=START.date(), end_date=NOW.date(), news=True,
        domains=("apnews.com",),
    )  # fmt: skip
    result = tavily.TavilySearchTool("k").search(request)[0]
    assert (result.published_at.hour, result.text) == (10, "Full")
    assert "text" not in result.model_dump()


def test_excluded_publishers_are_not_configured():
    """See docs/source_policy.md: these reserve AI use or text mining."""
    domains = {d for c in json.loads(REAL_SOURCES.read_text()).values() for d in c["domains"]}
    excluded = {"bbc.com", "bbc.co.uk", "ft.com", "theguardian.com", "aljazeera.com", "dw.com",
                "tagesschau.de", "france24.com", "apnews.com", "bloomberg.com", "npr.org",
                "cnbc.com", "techcrunch.com", "nikkei.com", "politico.eu", "politico.com", "sciencedaily.com"}  # fmt: skip
    assert not domains & excluded


def test_event_needs_two_sources_for_its_central_statement(monkeypatch):
    title, facts, _ = summarize(
        monkeypatch,
        "Court stops plan",
        ["A court stopped the plan.", "Groups had sued."],
        [],
        [([1], [], "none"), ([1], [], "none"), ([1, 2], [], "none")],
    )
    assert title is None
    assert [f.confirmed for f in facts] == [False, True]


def test_entries_with_several_sentences_are_split():
    entry = 'The U.S. Army and Mr. Smith left on Dec. 12. "It is over." Two died. Costs rose 3.5% overall. It began at 11 p.m. Kyiv time.'
    assert news_agent.split_sentences([entry, "details: ["]) == [
        "The U.S. Army and Mr. Smith left on Dec. 12.",
        '"It is over."',
        "Two died.",
        "Costs rose 3.5% overall.",
        "It began at 11 p.m. Kyiv time.",
    ]


def test_vague_quantities_are_not_used_in_headlines(monkeypatch):
    title, _, _ = summarize(
        monkeypatch,
        "Quake kills dozens",
        ["Quake killed 20."],
        [],
        [([1, 2], [], "none"), ([1, 2], [], "none")],
    )
    assert title == "Quake killed 20"


def open_report(reason=news_agent.ONE_SOURCE, hours=30, publisher="AP"):
    source = {
        "source_name": publisher,
        "url": "https://apnews.com/article/old-1",
        "published_at": NOW - timedelta(hours=hours),
    }
    return news_agent.NewsReport(
        window_start=START - timedelta(hours=24),
        window_end=START,
        events=[],
        unconfirmed=[
            {
                "category": "Environmental",
                "subcategory": "Pollution (air, soil, water, etc.)",
                "headline": "Quake hits Lima in Peru",
                "reason": reason,
                "sources": [source],
            }
        ],
    )


def follow(monkeypatch, previous, text="20 killed", ids=(1,), title="Lima: Beben in Peru"):
    run = news_agent.Run(None, SOURCES, START, NOW, [article("BBC", "20 dead", title=title)], 0)
    run.open_events = news_agent.open_events(previous, run)
    monkeypatch.setattr(news_agent, "fetch_text", lambda url: text)
    monkeypatch.setattr(news_agent, "_ask", lambda *a: news_agent.Matches(ids=list(ids)))
    return news_agent.follow_up("Environmental", run)


def test_open_event_of_yesterday_gets_its_second_source(monkeypatch):
    ((event, (headline, members)),) = follow(monkeypatch, open_report())
    assert headline == event.headline == "Quake hits Lima in Peru"
    assert [(a.publisher, a.text) for a in members] == [("AP", "20 killed"), ("BBC", "20 dead")]
    assert members[0].title == ""  # our own headline is no evidence


@pytest.mark.parametrize(
    ("report", "change"),
    [
        ({"reason": "Check failed"}, {}),
        ({"hours": 49}, {}),  # older than the day before
        ({"publisher": "Removed source"}, {}),
        ({}, {"text": ""}),  # the older article cannot be read any more
        ({}, {"ids": ()}),
        ({}, {"title": "Storm in Texas"}),
    ],
)
def test_other_open_events_are_not_used(monkeypatch, report, change):
    assert follow(monkeypatch, open_report(**report), **change) == []


def test_confirmed_open_event_is_published(monkeypatch, tmp_path):
    previous = open_report()
    previous.unconfirmed[0].headline = "Quake hits X, BBC reports"
    monkeypatch.setattr(news_agent, "related", lambda h, known, articles, **k: [
        a for a in articles if a.publisher not in {x.publisher for x in known}
    ])  # fmt: skip
    original = news_agent.scout_news
    monkeypatch.setattr(
        news_agent, "scout_news", lambda *a: original(*a, previous=previous)
    )
    fetched = []
    original_follow = news_agent.follow_up

    def follow_up(*args):
        monkeypatch.setattr(
            news_agent, "fetch_text", lambda url: fetched.append(url) or "At least 20 killed"
        )
        return original_follow(*args)

    monkeypatch.setattr(news_agent, "follow_up", follow_up)
    report, _ = run_pipeline(monkeypatch, tmp_path, [], [1])
    assert "https://apnews.com/article/old-1" in fetched
    (event,) = report.events
    assert event.subcategory == "Pollution (air, soil, water, etc.)"
    assert {s.source_name for s in event.sources} == {"AP", "BBC"}
    assert report.unconfirmed == []


def test_previous_report_is_optional(tmp_path):
    day = NOW.date()
    assert news_agent.load_previous(tmp_path, day) is None
    path = tmp_path / "2026-12-22.json"
    path.write_text("{broken")
    assert news_agent.load_previous(tmp_path, day) is None
    path.write_text(open_report().model_dump_json())
    assert len(news_agent.load_previous(tmp_path, day).unconfirmed) == 1
