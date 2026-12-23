import json

import pytest

from src.agents import taxonomy_agent
from src.llm.client import InvalidModelOutput
from src.tools import report_source

NAMES = {
    "Societal": ["Inequality (wealth, \nincome)", "Infectious diseases"],
    "Technological": ["Cyber insecurity"],
    "Geopolitical": ["Intra-state violence"],
    "Environmental": ["Pollution"],
    "Economic": ["Inflation"],
}


def section(category):
    return category.upper() + "\n" + "\n".join(f"{n} A definition." for n in NAMES[category])


FOOTER = f"\n{report_source.TABLE_CAPTION}\nGlobal Risks Report 2026"
PAGES = [
    "Contents\nECONOMIC\nnot the table",
    "Appendix A\n" + section("Societal") + FOOTER,
    "\n".join(section(c) for c in list(NAMES)[1:]) + FOOTER,
]


def answer(category, names=None):
    names = NAMES[category] if names is None else names
    return json.dumps(
        {"subcategories": [{"subcategory": n, "keywords": ["a1", "b1", "c1"]} for n in names]}
    )


@pytest.fixture
def fake_report(monkeypatch):
    monkeypatch.setattr(taxonomy_agent, "EXPECTED_RISKS", 6)
    monkeypatch.setattr(report_source, "load_pdf", lambda refresh=False: b"x")
    monkeypatch.setattr(report_source, "extract_pages", lambda data: PAGES)


def fake_model(monkeypatch, reply):
    monkeypatch.setattr(
        taxonomy_agent,
        "complete",
        lambda system, prompt, **k: (reply(json.loads(prompt)["category"]), None),
    )


def test_sections_are_split_by_category_without_footer():
    sections = report_source.risk_sections(PAGES)
    assert tuple(sections) == report_source.CATEGORIES
    assert sections["Economic"] == "Inflation A definition."
    assert "Global Risks Report" not in sections["Societal"]


def test_missing_table_is_rejected():
    with pytest.raises(report_source.ReportSourceError):
        report_source.risk_sections(PAGES[:2])


def test_build_save_and_load(monkeypatch, fake_report, tmp_path):
    fake_model(monkeypatch, lambda c: f"```json\n{answer(c)}\n```")
    taxonomy = taxonomy_agent.build_taxonomy()
    assert taxonomy.categories["Societal"][0].subcategory == "Inequality (wealth, income)"
    path = tmp_path / "data" / "taxonomy.json"
    taxonomy_agent.save_taxonomy(taxonomy, path)
    assert taxonomy_agent.load_taxonomy(path) == taxonomy


@pytest.mark.parametrize(
    ("societal", "message"),
    [
        (["Inequality (wealth, income)", "Invented risk"], "Not in the report"),
        (["Infectious diseases"], "Expected 6"),
        (["Infectious diseases", "Infectious diseases"], "Expected 6"),
        ([], "Invalid taxonomy JSON"),
    ],
)
def test_wrong_extraction_is_rejected(monkeypatch, fake_report, societal, message):
    fake_model(monkeypatch, lambda c: answer(c, societal if c == "Societal" else None))
    with pytest.raises(InvalidModelOutput, match=message):
        taxonomy_agent.build_taxonomy()


def test_non_json_is_rejected(monkeypatch, fake_report):
    fake_model(monkeypatch, lambda c: "not JSON")
    with pytest.raises(InvalidModelOutput):
        taxonomy_agent.build_taxonomy()


def test_existing_taxonomy_is_not_overwritten(monkeypatch, tmp_path):
    path = tmp_path / "taxonomy.json"
    path.write_text("reviewed")
    monkeypatch.setattr(taxonomy_agent, "TAXONOMY_PATH", path)
    monkeypatch.setattr("sys.argv", ["taxonomy_agent"])
    taxonomy_agent.main()
    assert path.read_text() == "reviewed"


def test_dropped_parentheses_are_restored(monkeypatch, fake_report):
    names = ["Inequality", "Infectious diseases"]
    fake_model(monkeypatch, lambda c: answer(c, names if c == "Societal" else None))
    items = taxonomy_agent.build_taxonomy().categories["Societal"]
    assert items[0].subcategory == "Inequality (wealth, income)"
