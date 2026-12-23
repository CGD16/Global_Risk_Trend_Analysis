import json
from datetime import date

from src.publish import site, standings
from src.schemas.news import NewsReport
from tests.test_publish import NOW, ranking, story

DEBT, CYBER = "Debt (public, corporate, household)", "Cyber insecurity"


def report(**coverage):
    names = {"debt": DEBT, "cyber": CYBER}
    return NewsReport(
        window_start=NOW,
        window_end=NOW,
        events=[],
        unconfirmed=[],
        coverage={names[k]: n for k, n in coverage.items()},
    )


def scored(risk, score):
    article = story("Story", "Economic")
    article.subcategory, article.total_score = risk, score
    return ranking(article)


def test_points_combine_dominance_and_importance():
    table = standings.standings(report(debt=2, cyber=8), scored(DEBT, 80))
    assert [(s.rank, s.risk, s.points) for s in table[:2]] == [
        (1, DEBT, 52),  # (25 + 80) / 2
        (2, CYBER, 50),  # (100 + 0) / 2
    ]
    assert len(table) == 33
    assert {s.rank for s in table[2:]} == {3}  # no news: shared rank


def history_of(days):
    """`days` maps the date to the articles about (debt, cyber)."""
    return [
        (date.fromisoformat(d), standings.standings(report(debt=a, cyber=b), ranking()))
        for d, (a, b) in days.items()
    ]


def test_history_skips_days_without_coverage(tmp_path):
    for day, coverage in (("2026-12-22", {}), ("2026-12-23", {"debt": 1})):
        (tmp_path / f"{day}.json").write_text(report(**coverage).model_dump_json())
        (tmp_path / f"{day}_ranking.json").write_text(ranking().model_dump_json())
    assert [d for d, _ in standings.load_standings(tmp_path)] == [date(2026, 12, 23)]


def test_change_for_every_period():
    history = history_of(
        {
            "2025-12-24": (9, 1),
            "2026-11-25": (9, 1),  # two days off a month: accepted
            "2026-12-16": (1, 9),
            "2026-12-21": (9, 1),
            "2026-12-23": (1, 9),
        }
    )
    assert standings.changes(history, "day") is None  # December 22 is missing
    assert standings.changes(history, "week")[1][CYBER] == 0
    day, moved = standings.changes(history, "month")
    assert (day, moved[CYBER], moved[DEBT]) == (date(2026, 11, 25), 1, -1)
    assert standings.changes(history, "year")[0] == date(2025, 12, 24)
    page = standings.render_top(history)
    assert "&#9650; +1" in page and "&#9660; &minus;1" in page
    assert (
        "disabled" not in page and "Compared with Wednesday, December 16, 2026" in page
    )


def test_periods_without_data_cannot_be_chosen_yet():
    page = standings.render_top(
        history_of({"2026-12-23": (1, 9), "2026-12-24": (9, 1)})
    )
    assert page.count(" disabled") == 3
    assert "Comparison possible from Wednesday, December 30, 2026" in page


def test_start_page_combines_table_briefings_and_charts():
    history = history_of({"2026-12-23": (1, 9)})
    day = ranking(story("Story"))
    page = site.render_index(
        [(date(2026, 12, 23), day), (date(2026, 12, 22), day)], history
    )
    parts = [
        'class="top"',
        'class="latest"',
        'id="trends"',
        "Earlier briefings",
        "2026-12-22.html",
    ]
    positions = [page.index(p) for p in parts]
    assert positions == sorted(positions)
    assert page.count('class="move"') == 33 + standings.TOP_ROWS
    assert standings.render_top([]) == standings.render_trends([]) == ""


def test_charts_have_complete_data_and_every_view():
    table = standings.standings(report(debt=2, cyber=8), scored(DEBT, 80))
    data = json.loads(standings.chart_data([(date(2026, 12, 23), table)]))
    assert len(data["risks"]) == len(data["days"][0]["articles"]) == 33
    for horizon in ("two_years", "ten_years"):  # ranks as printed in the report
        assert sorted(r[horizon] for r in data["risks"]) == list(range(1, 34))
    page = standings.render_trends([(date(2026, 12, 23), table)])
    assert all(f'value="{view}"' in page for view in standings.VIEWS)
