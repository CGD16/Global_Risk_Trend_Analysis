import json
from datetime import UTC, date, datetime

import pytest

from src import daily
from src.agents import graph_agent
from src.publish import graph as view
from src.publish import standings, state
from src.schemas.graph import (
    CauseCheck,
    CauseLink,
    Connections,
    DayGraph,
    FoundLink,
    GraphStory,
)
from src.schemas.news import NewsReport, Source, Verification
from tests.test_standings import history_of

DAY = date(2026, 12, 23)
TEXT = (
    "Nitro-Chem cannot raise its output. The Polish firm lost its supplier because the "
    "Serbian factory near Belgrade was destroyed."
)
QUOTE = "lost its supplier because the Serbian  factory near Belgrade was destroyed"


def story(number, headline, url=None, day="2026-12-23", confirmed=True, topics=()):
    return GraphStory(
        id=f"{day}-{number}",
        category="Economic",
        subcategory="Inflation",
        headline=headline,
        confirmed=confirmed,
        topics=list(topics),
        articles=[
            Source(
                source_name="ZDF",
                url=url or f"https://a.example/{day}-{number}",
                published_at=datetime.fromisoformat(day).replace(tzinfo=UTC),
            )
        ],
    )


FACTORY = story(1, "Attack on Serbian factory near Belgrade")
POLISH = story(2, "Polish firm Nitro-Chem cannot raise TNT output")


def link(**changes):
    values = {
        "id": 1,
        "relation": "caused_by",
        "quote": QUOTE,
        "sentence": "The loss of the factory cut off a supplier.",
    }
    return FoundLink(**values | changes)


def test_a_cause_needs_a_literal_passage_about_the_other_story():
    texts = {"https://a.example/x": TEXT}
    assert graph_agent.evidence_for(link(), FACTORY, texts) == "https://a.example/x"
    for changes in (
        {"quote": "because the Serbian factory near Belgrade exploded yesterday"},
        {"quote": "Serbian factory"},  # too short to prove anything
        {"quote": "Nitro-Chem cannot raise its output."},  # not about the factory
        {"sentence": "The loss of 40 factories cut off a supplier."},
    ):
        assert graph_agent.evidence_for(link(**changes), FACTORY, texts) is None


def test_topics_must_occur_and_must_not_be_too_general():
    names = ["El Nino", "Trump", "Nvidia", "Ebola", "nvidia"]
    assert graph_agent.valid_topics(
        names, "El Niño brings drought", "Trump and Nvidia"
    ) == ["El Nino"]  # Nvidia is only a passing mention
    assert graph_agent.valid_topics(["Nvidia"], "Chips", "Nvidia. NVIDIA") == ["Nvidia"]
    assert graph_agent.valid_topics(["ICE"], "Arctic ice melts", "ice ice") == []
    assert graph_agent.valid_topics(["IMF"], "IMF lends", "") == [
        "International Monetary Fund"
    ]


def test_same_topic_is_not_the_same_story():
    same = graph_agent.same_story
    hit = "Paycenter financial service provider hit by cyberattack"
    assert same(
        hit, "Paycenter financial service provider suffers cyberattack in Germany"
    )
    drought = "El Niño-linked drought devastates farmers in southern Mozambique"
    assert not same(drought, "UN agency predicts exceptional El Niño", proposed=True)


def replies(monkeypatch, **by_prompt):
    monkeypatch.setattr(
        graph_agent, "_ask", lambda name, payload, *a: by_prompt[name](payload)
    )


def checks(*issues):
    return Verification(
        checks=[
            {"id": i, "supported_by": [1], "contradicted_by": [], "issue": issue}
            for i, issue in issues
        ]
    )


def test_unconfirmed_headlines_are_checked_and_missing_answers_count_as_no(monkeypatch):
    stories = [FACTORY] + [
        story(n, f"Headline {n}", confirmed=False) for n in (2, 3, 4)
    ]
    replies(monkeypatch, news_verify=lambda p: checks((1, "none"), (2, "privacy")))
    kept = graph_agent.without_violations(stories)
    assert [s.id for s in kept] == [FACTORY.id, "2026-12-23-2"]


def test_links_are_stored_only_with_proof(monkeypatch):
    monkeypatch.setattr(graph_agent, "fetch_text", lambda url: TEXT)

    def connect(payload):
        if "Nitro-Chem" not in payload["story"]["headline"]:
            return Connections(topics=[], links=[])
        invented = link(quote="Belgrade factory and Nitro-Chem were both attacked")
        return Connections(topics=["Nitro-Chem"], links=[link(), invented, link(id=9)])

    verdict = {"about_cause": True, "about_effect": True, "sentence_correct": True}
    check = CauseCheck(states_causation=False, **verdict)
    replies(monkeypatch, graph_links=connect, graph_check=lambda p: check)
    assert not graph_agent.connect([FACTORY, POLISH.model_copy()], []).causes
    check = CauseCheck(states_causation=True, **verdict)
    graph = graph_agent.connect([FACTORY, POLISH.model_copy()], [])
    assert [(c.cause, c.effect) for c in graph.causes] == [(FACTORY.id, POLISH.id)]
    assert graph.stories[1].topics == ["Nitro-Chem"]


def test_graph_data_merges_stories_and_leaves_out_loose_articles():
    shared = "https://a.example/shared"
    graphs = {
        DAY: DayGraph(
            stories=[
                story(1, "El Niño causes landslide", shared, confirmed=False, topics=["El Niño"]),
                story(2, "Drought after El Nino", topics=["El Nino"]),
                story(3, "Nobody knows <this>"),
                story(4, "Unsafe", "javascript:alert(1)", topics=["El Niño"]),
            ],
            causes=[
                CauseLink(
                    cause="2026-12-23-1",
                    effect="2026-12-23-2",
                    sentence="It <caused> it.",
                    quote="secret passage of the article",
                    evidence_url=shared,
                )
            ],
        ),
        date(2026, 12, 24): DayGraph(
            stories=[
                story(1, "Death toll rises", shared, "2026-12-24"),
                story(2, "Rescue work ends", None, "2026-12-24"),
            ],
            same=[("2026-12-24-2", "2026-12-23-1"), ("2026-12-24-2", "gone")],
        ),
    }  # fmt: skip
    text = view.graph_data(graphs)
    assert "<" not in text and "secret passage" not in text and "javascript" not in text
    data = json.loads(text)
    by_title = {a["title"]: a for a in data["articles"]}
    assert set(by_title) == {
        "Death toll rises",
        "Rescue work ends",
        "Drought after El Nino",
    }
    assert (
        by_title["Death toll rises"]["story"] == by_title["Rescue work ends"]["story"]
    )
    assert by_title["Death toll rises"]["ok"]
    assert len(data["topics"]) == 1 and len(data["causes"]) == 1
    assert data["loose"] == {"2026-12-23": 1}


def test_views_are_in_the_agreed_order_and_work_without_a_graph():
    assert list(standings.VIEWS.values()) == [
        "Table", "Categories", "Heatmap", "Knowledge graph", "News vs. WEF report", "Rank over time",
    ]  # fmt: skip
    page = standings.render_trends(history_of({"2026-12-23": (1, 9)}))
    assert '"articles": []' in page


def test_create_graph_once_per_day(monkeypatch, tmp_path):
    assert not graph_agent.create_graph(tmp_path, DAY)  # no news
    now = datetime(2026, 12, 23, tzinfo=UTC)
    report = NewsReport(window_start=now, window_end=now, events=[], unconfirmed=[])
    (tmp_path / "2026-12-23.json").write_text(report.model_dump_json())
    assert graph_agent.create_graph(tmp_path, DAY)
    assert not graph_agent.create_graph(tmp_path, DAY)
    assert list(graph_agent.load_graphs(tmp_path)) == [DAY]
    (tmp_path / "2026-12-24_graph.json").write_text("broken")
    assert list(graph_agent.load_graphs(tmp_path)) == [DAY]
    assert state.HISTORY_FILE.fullmatch("2026-12-23_graph.json")


@pytest.mark.parametrize("error", [ValueError, OSError])
def test_a_failure_only_affects_the_graph(monkeypatch, error):
    def fail(*args):
        raise error

    monkeypatch.setattr(daily, "create_graph", fail)
    monkeypatch.setattr(daily, "upload_site", lambda: pytest.fail("must not upload"))
    daily.update_graph(DAY)
