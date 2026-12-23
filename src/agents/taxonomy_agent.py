"""One-time setup: extract the WEF risk taxonomy and store it as JSON.

Run with: uv run --env-file .env python -m src.agents.taxonomy_agent [--force]
"""

import argparse
import json
from pathlib import Path

from openai import OpenAIError
from pydantic import ValidationError

from src.llm.client import InvalidModelOutput, complete
from src.schemas.taxonomy import CategoryExtraction, Subcategory, Taxonomy
from src.tools import report_source

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "taxonomy.txt"
TAXONOMY_PATH = ROOT / "data" / "taxonomy_2026.json"
REPORT_YEAR = 2026
EXPECTED_RISKS = 33  # stated in Appendix A of the report


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _extract_category(category: str, source_text: str) -> list[Subcategory]:
    content, _ = complete(
        PROMPT_PATH.read_text(encoding="utf-8").strip(),
        json.dumps({"category": category, "source_text": source_text}, ensure_ascii=False),
        max_tokens=2048,
        schema=CategoryExtraction,
    )
    # Some models wrap the object in a code fence.
    start, end = content.find("{"), content.rfind("}")
    try:
        items = CategoryExtraction.model_validate_json(content[start : end + 1]).subcategories
    except ValidationError as exc:
        raise InvalidModelOutput(f"Invalid taxonomy JSON for {category}") from exc

    source = _normalize(source_text)
    for item in items:
        item.subcategory = _normalize(item.subcategory)
        if item.subcategory not in source:
            raise InvalidModelOutput(f"Not in the report ({category}): {item.subcategory}")
        # Models tend to drop the examples in parentheses that belong to the name.
        rest = source.split(item.subcategory, 1)[1]
        if rest.startswith(" (") and ")" in rest:
            item.subcategory += rest[: rest.index(")") + 1]
    return items


def build_taxonomy(refresh: bool = False) -> Taxonomy:
    """Extract each category with one model call and verify the result against the PDF."""
    pages = report_source.extract_pages(report_source.load_pdf(refresh))
    sections = report_source.risk_sections(pages)
    taxonomy = Taxonomy(
        report_year=REPORT_YEAR,
        categories={name: _extract_category(name, text) for name, text in sections.items()},
    )
    names = [item.subcategory for items in taxonomy.categories.values() for item in items]
    if len(names) != EXPECTED_RISKS or len(set(names)) != EXPECTED_RISKS:
        raise InvalidModelOutput(
            f"Expected {EXPECTED_RISKS} distinct risks, got {len(set(names))} of {len(names)}"
        )
    return taxonomy


def save_taxonomy(taxonomy: Taxonomy, path: Path = TAXONOMY_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(taxonomy.model_dump_json(indent=2) + "\n", encoding="utf-8")


def load_taxonomy(path: Path = TAXONOMY_PATH) -> Taxonomy:
    return Taxonomy.model_validate_json(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the WEF risk taxonomy once.")
    parser.add_argument("--force", action="store_true", help="overwrite the existing taxonomy")
    args = parser.parse_args()
    if TAXONOMY_PATH.exists() and not args.force:
        print(f"{TAXONOMY_PATH} already exists. Use --force to overwrite it.")
        return
    try:
        taxonomy = build_taxonomy()
    except (InvalidModelOutput, report_source.ReportSourceError) as exc:
        raise SystemExit(f"Taxonomy not saved: {exc}") from exc
    except OpenAIError as exc:
        raise SystemExit(f"Taxonomy not saved, model request failed: {type(exc).__name__}") from exc
    save_taxonomy(taxonomy)
    for category, items in taxonomy.categories.items():
        print(f"{category}: {len(items)}")
    print(f"Saved {TAXONOMY_PATH}")


if __name__ == "__main__":
    main()
