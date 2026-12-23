"""Validated contracts for the daily news collection."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.schemas.taxonomy import Category

Headline = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]
Sentence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=800)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Article(Strict):
    title: str
    url: str
    publisher: str
    published_at: datetime
    teaser: str = ""
    text: str = ""


# --- Model outputs ---


class Classified(Strict):
    id: int
    risk: int


class Classification(Strict):
    items: list[Classified]


class EventGroup(Strict):
    headline: Headline
    ids: list[int]


class EventGroups(Strict):
    events: list[EventGroup] = Field(max_length=20)


class Matches(Strict):
    ids: list[int]


class Summary(Strict):
    headline: Headline
    shared: list[Sentence] = Field(min_length=1, max_length=3)
    details: list[Sentence] = Field(max_length=7)


# Editorial principles a sentence can violate, see docs/editorial_principles.md.
Issue = Literal["none", "opinion", "advertising", "privacy", "presumption_of_guilt", "discrimination"]


class Check(Strict):
    id: int
    supported_by: list[int]
    contradicted_by: list[int]
    issue: Issue


class Verification(Strict):
    checks: list[Check]


# --- Stored result ---


class Source(Strict):
    source_name: str
    url: str
    published_at: datetime


class Fact(Strict):
    text: str
    sources: list[str]
    confirmed: bool  # stated by at least two independent sources


class RemovedSentence(Strict):
    """Kept for transparency, so every editorial decision can be reviewed."""

    text: str
    reason: str


class NewsEvent(Strict):
    category: Category
    subcategory: str
    headline: str
    summary: str  # every sentence ends with source numbers, e.g. [1][2]
    facts: list[Fact]
    removed: list[RemovedSentence]
    sources: list[Source]
    published_at: datetime


class UnconfirmedEvent(Strict):
    category: Category
    subcategory: str
    headline: str
    reason: str
    sources: list[Source]


class NewsReport(Strict):
    window_start: datetime
    window_end: datetime
    events: list[NewsEvent]
    unconfirmed: list[UnconfirmedEvent]
    # For the long-term comparison: relevant articles per risk before any targeted extra
    # search, and all collected articles per publisher.
    coverage: dict[str, int] = Field(default_factory=dict)
    publishers: dict[str, int] = Field(default_factory=dict)
