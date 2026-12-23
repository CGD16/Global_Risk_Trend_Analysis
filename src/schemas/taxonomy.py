"""Validated contract for the WEF risk taxonomy."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Category = Literal["Economic", "Environmental", "Geopolitical", "Societal", "Technological"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=150)]


class Subcategory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subcategory: Text
    keywords: list[Text] = Field(min_length=3, max_length=5)

    @field_validator("keywords")
    @classmethod
    def unique_keywords(cls, keywords: list[str]) -> list[str]:
        if len({k.casefold() for k in keywords}) != len(keywords):
            raise ValueError("Keywords must be unique")
        return keywords


class CategoryExtraction(BaseModel):
    """Model output for a single category."""

    model_config = ConfigDict(extra="forbid")

    subcategories: list[Subcategory] = Field(min_length=1)


class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_year: int
    categories: dict[Category, list[Subcategory]]
