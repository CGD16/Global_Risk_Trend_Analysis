import json
from datetime import UTC, datetime

import pytest

from src.agents import eval_agent
from src.llm.client import InvalidModelOutput
from src.schemas.news import Fact, NewsEvent, NewsReport, Source, UnconfirmedEvent
from src.schemas.ranking import ModelScore

NOW = datetime(2026, 12, 23, 20, 0, tzinfo=UTC)


def event(name, category="Economic", sources=2):
    return NewsEvent(
        category=category,
        subcategory="Debt",
        headline=name,
        summary="Text. [1][2]",
        facts=[Fact(text="A fact", sources=["AP", "BBC"], confirmed=True)],
        removed=[],
        sources=[
            Source(source_name=str(i), url=f"https://x.org/{name}/{i}", published_at=NOW)
            for i in range(sources)
        ],
        published_at=NOW,
    )


def report(events):
    unconfirmed = UnconfirmedEvent(
        category="Societal", subcategory="X", headline="Rumour", reason="one", sources=[]
    )
    return NewsReport(window_start=NOW, window_end=NOW, events=events, unconfirmed=[unconfirmed])


def score_by_name(monkeypatch, scores):
    """`scores` maps the event headline to systemic_impact."""

    def complete(system, prompt, **kwargs):
        events = json.loads(prompt)["events"]
        entries = [
            {
                "id": e["id"], "systemic_impact": scores[e["headline"]],
                "novelty_escalation": 10, "urgency": 5, "rationale": "A reason.",
            }
            for e in events
        ]  # fmt: skip
        return json.dumps({"scores": entries}), None

    monkeypatch.setattr(eval_agent, "complete", complete)


def test_total_is_calculated_and_sorted(monkeypatch):
    score_by_name(monkeypatch, {"Event low": 1, "Event high": 30})
    ranking = eval_agent.rank(report([event("Event low"), event("Event high", sources=3)]))
    first = ranking.ranked_articles[0]
    assert (first.headline, first.total_score) == ("Event high", 30 + 10 + 5 + 20)
    assert ranking.ranked_articles[1].total_score == 1 + 10 + 5 + 16
    assert ranking.missing_categories == [
        "Environmental", "Geopolitical", "Societal", "Technological",
    ]  # fmt: skip
    assert ranking.flagged_unconfirmed[0].headline == "Rumour"


def test_every_category_is_selected_before_filling_up(monkeypatch):
    monkeypatch.setattr(eval_agent.select, "__defaults__", (10,))
    names = {f"Event {i}": 30 - i for i in range(12)}
    score_by_name(monkeypatch, names | {"Weak societal": 0})
    events = [event(n) for n in names] + [event("Weak societal", "Societal")]
    ranking = eval_agent.rank(report(events))
    chosen = [a.headline for a in ranking.ranked_articles if a.include_in_newsletter]
    assert len(chosen) == 10
    assert "Weak societal" in chosen and "Event 8" in chosen and "Event 9" not in chosen


def test_three_stories_per_category_come_before_better_scores(monkeypatch):
    strong = {f"Strong {i}": 35 - i for i in range(25)}
    weak = {f"Weak {i}": i for i in range(4)}
    score_by_name(monkeypatch, strong | weak)
    events = [event(n) for n in strong] + [event(n, "Societal") for n in weak]
    chosen = [a for a in eval_agent.rank(report(events)).ranked_articles if a.include_in_newsletter]
    assert len(chosen) == 25
    assert sum(a.category == "Societal" for a in chosen) == 3


@pytest.mark.parametrize("ids", [[], [2], [1, 2]])
def test_missing_or_invented_scores_are_rejected(monkeypatch, ids):
    entry = {"systemic_impact": 1, "novelty_escalation": 1, "urgency": 1, "rationale": "Reason"}
    content = json.dumps({"scores": [entry | {"id": i} for i in ids]})
    monkeypatch.setattr(eval_agent, "complete", lambda *a, **k: (content, None))
    with pytest.raises(InvalidModelOutput):
        eval_agent.rank(report([event("Event one")]))


def test_rubric_adds_up_to_100_and_matches_the_schema():
    rubric = json.loads(eval_agent.RUBRIC_PATH.read_text())
    assert sum(c["max"] for c in rubric.values()) == 100
    for name in ("systemic_impact", "novelty_escalation", "urgency"):
        limits = ModelScore.model_fields[name].metadata
        assert any(getattr(m, "le", None) == rubric[name]["max"] for m in limits)
