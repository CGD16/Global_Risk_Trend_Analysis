"""Score the confirmed events of a day and select the newsletter stories.

Run with: uv run --env-file .env python -m src.agents.eval_agent [dist/news/2026-12-23.json]

The rubric is fixed in data/scoring_rubric.json, so scores stay comparable between days.
The model judges the content; code adds the source score, the total and the selection.
"""

import argparse
import json
from itertools import batched
from pathlib import Path

from openai import OpenAIError
from pydantic import ValidationError

from src.llm.client import InvalidModelOutput, complete
from src.schemas.news import NewsEvent, NewsReport
from src.schemas.ranking import (
    ModelScore,
    ModelScores,
    RankedArticle,
    Ranking,
    ScoreBreakdown,
)

ROOT = Path(__file__).resolve().parents[2]
RUBRIC_PATH = ROOT / "data" / "scoring_rubric.json"
PROMPT_PATH = ROOT / "prompts" / "news_score.txt"
NEWS_DIR = ROOT / "dist" / "news"

NEWSLETTER_SIZE = 25
MIN_PER_CATEGORY = 3
BATCH_SIZE = 10


def source_reliability(event: NewsEvent) -> int:
    base = 16 if len(event.sources) >= 3 else 12 if len(event.sources) == 2 else 0
    share = sum(fact.confirmed for fact in event.facts) / max(1, len(event.facts))
    return base + round(4 * share)


def score_events(events: list[NewsEvent], rubric: dict) -> list[ModelScore]:
    """Return one model score per event, in the same order."""
    criteria = {name: c for name, c in rubric.items() if name != "source_reliability"}
    result = []
    for batch in batched(events, BATCH_SIZE):
        payload = {
            "rubric": criteria,
            "events": [
                {"id": i, "category": e.category, "headline": e.headline, "summary": e.summary}
                for i, e in enumerate(batch, start=1)
            ],
        }
        content, _ = complete(
            PROMPT_PATH.read_text(encoding="utf-8").strip(),
            json.dumps(payload, ensure_ascii=False),
            max_tokens=2000,
            schema=ModelScores,
        )
        try:
            scores = {s.id: s for s in ModelScores.model_validate_json(content).scores}
        except ValidationError as exc:
            raise InvalidModelOutput("Invalid scores") from exc
        if set(scores) != set(range(1, len(batch) + 1)):
            raise InvalidModelOutput("Scores do not match the events")
        result += [scores[i] for i in range(1, len(batch) + 1)]
    return result


def select(articles: list[RankedArticle], size: int = NEWSLETTER_SIZE) -> None:
    """Mark the best stories of every category, then fill up by score."""
    best: dict[str, list[RankedArticle]] = {}
    for article in articles:  # already sorted by score
        best.setdefault(article.category, []).append(article)
    # First the best story of each category, then the second, then the third.
    chosen = [
        group[place]
        for place in range(MIN_PER_CATEGORY)
        for group in best.values()
        if place < len(group)
    ][:size]
    for article in articles:
        if len(chosen) < size and not any(article is c for c in chosen):
            chosen.append(article)
    for article in chosen:
        article.include_in_newsletter = True


def rank(report: NewsReport) -> Ranking:
    rubric = json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))
    articles = []
    for event, score in zip(report.events, score_events(report.events, rubric), strict=True):
        breakdown = ScoreBreakdown(
            systemic_impact=score.systemic_impact,
            novelty_escalation=score.novelty_escalation,
            urgency=score.urgency,
            source_reliability=source_reliability(event),
        )
        articles.append(
            RankedArticle(
                headline=event.headline,
                category=event.category,
                subcategory=event.subcategory,
                total_score=sum(breakdown.model_dump().values()),
                score_breakdown=breakdown,
                rationale=score.rationale,
                include_in_newsletter=False,
                url=event.sources[0].url,
                summary=event.summary,
                sources=event.sources,
            )
        )
    articles.sort(key=lambda a: a.total_score, reverse=True)
    select(articles)
    covered = {a.category for a in articles}
    return Ranking(
        window_end=report.window_end,
        scoring_rubric={k: f"Max {c['max']} - {c['description']}" for k, c in rubric.items()},
        ranked_articles=articles,
        missing_categories=[
            c
            for c in ("Economic", "Environmental", "Geopolitical", "Societal", "Technological")
            if c not in covered
        ],
        flagged_unconfirmed=report.unconfirmed,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Score and select news events.")
    parser.add_argument("report", nargs="?", type=Path, help="default: newest full report")
    args = parser.parse_args()
    # Full reports are named by date only, e.g. 2026-12-23.json.
    path = args.report or max(NEWS_DIR.glob("????-??-??.json"), default=None)
    if not path or not path.exists():
        raise SystemExit("No news report found. Run src.agents.news_agent first.")
    try:
        ranking = rank(NewsReport.model_validate_json(path.read_text(encoding="utf-8")))
    except (ValueError, OpenAIError) as exc:
        raise SystemExit(f"Scoring failed: {type(exc).__name__}: {exc}") from exc
    target = path.with_name(f"{path.stem}_ranking.json")
    target.write_text(ranking.model_dump_json(indent=2) + "\n", encoding="utf-8")
    selected = sum(a.include_in_newsletter for a in ranking.ranked_articles)
    print(f"{selected} of {len(ranking.ranked_articles)} events selected, saved to {target}")


if __name__ == "__main__":
    main()
