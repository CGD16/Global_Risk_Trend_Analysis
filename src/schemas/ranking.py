"""Validated contracts for scoring and selecting news events."""

from datetime import datetime

from pydantic import Field

from src.schemas.news import Sentence, Source, Strict, UnconfirmedEvent
from src.schemas.taxonomy import Category


class ModelScore(Strict):
    id: int
    systemic_impact: int = Field(ge=0, le=35)
    novelty_escalation: int = Field(ge=0, le=25)
    urgency: int = Field(ge=0, le=20)
    rationale: Sentence


class ModelScores(Strict):
    scores: list[ModelScore]


class ScoreBreakdown(Strict):
    systemic_impact: int
    novelty_escalation: int
    urgency: int
    source_reliability: int


class RankedArticle(Strict):
    headline: str
    category: Category
    subcategory: str
    total_score: int
    score_breakdown: ScoreBreakdown
    rationale: str
    include_in_newsletter: bool
    url: str
    summary: str
    sources: list[Source]


class Ranking(Strict):
    window_end: datetime
    scoring_rubric: dict[str, str]
    ranked_articles: list[RankedArticle]
    missing_categories: list[Category]  # no confirmed event today
    flagged_unconfirmed: list[UnconfirmedEvent]  # never part of the newsletter
