"""Contracts for the knowledge graph: stories of one day and how they are connected."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from src.schemas.news import Sentence, Source, Strict
from src.schemas.taxonomy import Category

Topic = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]

# --- Model output ---


class FoundLink(Strict):
    id: int
    relation: Literal["caused_by", "led_to", "same_event"]
    quote: str
    sentence: str


class Connections(Strict):
    topics: list[Topic] = Field(max_length=5)
    links: list[FoundLink] = Field(max_length=8)


class CauseCheck(Strict):
    about_cause: bool
    about_effect: bool
    states_causation: bool
    sentence_correct: bool


# --- Stored result ---


class GraphStory(Strict):
    id: str  # day and number, e.g. 2026-12-23-4
    category: Category
    subcategory: str
    headline: str
    confirmed: bool
    topics: list[str] = Field(default_factory=list)
    articles: list[Source]


class CauseLink(Strict):
    cause: str  # story ids
    effect: str
    sentence: Sentence  # own words, shown to the readers
    quote: str  # literally in the article; for checks only, never published
    evidence_url: str


class DayGraph(Strict):
    stories: list[GraphStory]
    causes: list[CauseLink] = Field(default_factory=list)
    same: list[tuple[str, str]] = Field(default_factory=list)
