"""League table of the 33 WEF risks: how present and how important was each one today?

Points (0-100) are the average of two values:
- dominance: articles about the risk, compared with the most reported risk of the day (= 100)
- importance: highest risk score of a confirmed story about it, 0 without one
"""

import json
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from pathlib import Path

from src.agents.taxonomy_agent import load_taxonomy
from src.publish.graph import (
    GRAPH_CONTROLS,
    GRAPH_DETAIL,
    GRAPH_STYLE,
    graph_data,
)
from src.publish.graph import SCRIPT_PATH as GRAPH_SCRIPT
from src.publish.render import (
    ACCENT,
    CATEGORY_COLORS,
    INK,
    SURFACE,
    long_date,
    wef_ranks,
)
from src.publish.theme import FONT_STACK
from src.schemas.graph import DayGraph
from src.schemas.news import NewsReport
from src.schemas.ranking import Ranking

TOP_ROWS = 8

# Comparison of the latest table: distance in days and accepted deviation.
PERIODS = {"day": (1, 0), "week": (7, 1), "month": (30, 3), "year": (365, 7)}
SCRIPT_PATH = Path(__file__).with_name("trends.js")

VIEWS = {
    "table": "Table",
    "categories": "Categories",
    "heatmap": "Heatmap",
    "graph": "Knowledge graph",
    "slope": "News vs. WEF report",
    "bump": "Rank over time",
}

TABLE_STYLE = """
.risks{width:100%;border-collapse:collapse;font-size:14px;line-height:1.35}
.risks th{font-size:12px;font-weight:normal;color:#566172;text-align:right;padding:4px 0 6px 10px}
.risks td{border-top:1px solid #e1e7ef;padding:7px 0 7px 10px;text-align:right;font-variant-numeric:tabular-nums}
.risks th:first-child,.risks td:first-child{padding-left:0;text-align:left;width:26px}
.risks .risk{text-align:left}
.risks i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px}
.up{color:#007a45}.down{color:#c4261d}.same{color:#566172}.risks .move{white-space:nowrap}
"""


TREND_STYLE = f"""{TABLE_STYLE}
.vs-row{{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center}}
.lead{{max-width:65ch;margin:0 0 20px}} .date{{margin:0 0 6px;font-size:14px;color:#566172}}
.card{{background:{SURFACE};border:2px solid {ACCENT};border-radius:16px;padding:22px 26px;margin:0 0 24px}}
.scroll{{overflow-x:auto}} [hidden]{{display:none!important}}
#controls{{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:flex-end;margin:0 0 14px;font-size:15px}}
fieldset{{border:0;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:6px}} legend{{font-size:14px;color:#566172;padding:0 0 6px}}
fieldset input{{position:absolute;opacity:0}} fieldset label{{position:relative;cursor:pointer}}
fieldset span{{display:block;padding:7px 15px;border-radius:20px;background:{SURFACE};border:1px solid #c3ccd8}}
fieldset input:checked+span{{background:{ACCENT};border-color:{ACCENT};color:#fff}}
fieldset input:focus-visible+span{{outline:3px solid {ACCENT};outline-offset:2px}}
select{{font:inherit;padding:6px 10px;border-radius:8px;border:1px solid #c3ccd8;background:{SURFACE};color:{INK}}}
#legend{{font-size:14px;margin:0 0 10px}} #legend span{{display:inline-block;margin-right:16px}} #legend svg{{vertical-align:-3px;margin-right:4px}}
#chart svg{{display:block;font-family:{FONT_STACK}}} #chart .series{{transition:opacity .15s}} #chart .cell:hover{{stroke:{INK};stroke-width:1.5}}
#tip{{position:fixed;z-index:5;pointer-events:none;background:#0b1f3a;border:1px solid #c3ccd8;color:#fff;font-size:13px;line-height:1.45;padding:8px 12px;border-radius:8px;max-width:300px}}
.note{{font-size:14px;color:#566172;max-width:75ch;margin:0 0 40px}}
{GRAPH_STYLE}
.card .risks{{font-size:15px}} @media(max-width:600px){{.card{{padding:16px 14px}}}}
"""


@dataclass(frozen=True)
class Standing:
    rank: int
    risk: str
    category: str
    points: int
    articles: int
    stories: int
    top_score: int


History = list[tuple[date, list[Standing]]]


def standings(report: NewsReport, ranking: Ranking) -> list[Standing]:
    most = max(report.coverage.values(), default=0) or 1
    rows = []
    for category, items in load_taxonomy().categories.items():
        for item in items:
            risk = item.subcategory
            scores = [
                a.total_score for a in ranking.ranked_articles if a.subcategory == risk
            ]
            articles = report.coverage.get(risk, 0)
            top = max(scores, default=0)
            points = round((100 * articles / most + top) / 2)
            rows.append((points, articles, risk, category, len(scores), top))
    rows.sort(key=lambda r: (-r[0], -r[1], r[2]))
    result: list[Standing] = []
    for place, (points, articles, risk, category, stories, top) in enumerate(rows, 1):
        # Equal results share a rank, so risks without news do not move at random.
        last = result[-1] if result else None
        tied = last and (last.points, last.articles) == (points, articles)
        rank = last.rank if tied else place
        result.append(Standing(rank, risk, category, points, articles, stories, top))
    return result


def load_standings(folder: Path) -> History:
    """Return the table of every day with recorded coverage, oldest first."""
    history: History = []
    for path in sorted(folder.glob("????-??-??.json")):
        ranking_path = path.with_name(f"{path.stem}_ranking.json")
        report = NewsReport.model_validate_json(path.read_text(encoding="utf-8"))
        if not report.coverage or not ranking_path.exists():
            continue
        ranking = Ranking.model_validate_json(ranking_path.read_text(encoding="utf-8"))
        history.append((date.fromisoformat(path.stem), standings(report, ranking)))
    return history


def changes(history: History, period: str) -> tuple[date, dict[str, int]] | None:
    """Return the day compared with and the places gained by each risk since then.

    A missing day is replaced by the nearest one within a small tolerance, but the day
    before must be exact.
    """
    latest, table = history[-1]
    days, tolerance = PERIODS[period]
    target = latest - timedelta(days=days)
    candidates = [
        (abs((day - target).days), day, old)
        for day, old in history[:-1]
        if abs((day - target).days) <= tolerance
    ]
    if not candidates:
        return None
    _, day, old = min(candidates, key=lambda c: c[:2])
    before = {s.risk: s.rank for s in old}
    return day, {s.risk: before[s.risk] - s.rank for s in table}


def _move(change: int) -> str:
    if change == 0:
        return '<span class="same" aria-label="unchanged">&ndash;</span>'
    if change > 0:
        return f'<span class="up">&#9650; +{change}</span>'
    return f'<span class="down">&#9660; &minus;{-change}</span>'


def _name(row: Standing) -> str:
    return (
        f'<i style="background:{CATEGORY_COLORS[row.category]}" role="img"'
        f' aria-label="{row.category}:"></i>{escape(wef_ranks()[row.risk]["short"])}'
    )


def _moves(history: History) -> dict[str, str]:
    """Return one table cell per risk that holds the change for every period."""
    cells = {row.risk: "" for row in history[-1][1]}
    for period in PERIODS:
        compared = changes(history, period)
        for risk in cells:
            text = _move(compared[1][risk]) if compared else "n/a"
            hidden = "" if period == "day" else " hidden"
            cells[risk] += f'<span data-vs="{period}"{hidden}>{text}</span>'
    return {risk: f'<td class="move">{cell}</td>' for risk, cell in cells.items()}


def _comparison(history: History) -> str:
    """The choice of the period, with the day that is really compared."""
    options = notes = ""
    for period, (days, _) in PERIODS.items():
        compared = changes(history, period)
        # Periods without data can be seen but not chosen yet.
        disabled = "" if compared or period == "day" else " disabled"
        options += f'<option value="{period}"{disabled}>vs. {period}</option>'
        start = history[0][0] + timedelta(days=days)
        text = (
            f"Compared with {long_date(compared[0])}"
            if compared
            else f"Comparison possible from {long_date(start)}"
        )
        hidden = "" if period == "day" else " hidden"
        notes += f'<span data-vs="{period}"{hidden}>{text}</span>'
    return (
        f'<p class="date vs-row"><select class="vs" aria-label="Compare with">{options}</select>'
        f" {notes}</p>"
    )


def render_top(history: History) -> str:
    """The first places for the top of the page."""
    if not history:
        return ""
    moves = _moves(history)
    rows = "".join(
        f'<tr><td>{r.rank}</td><td class="risk">{_name(r)}</td>'
        f"<td>{r.points}</td>{moves[r.risk]}</tr>"
        for r in history[-1][1][:TOP_ROWS]
    )
    return f"""<section class="top"><h2>Risk table</h2>{_comparison(history)}
<table class="risks"><thead><tr><th>#</th><th class="risk">Risk</th><th>Points</th><th>Change</th></tr></thead>
<tbody>{rows}</tbody></table>
<p style="margin:12px 0 0"><a href="#trends">All 33 risks and charts</a></p></section>"""


def chart_data(history: History) -> str:
    """Return the JSON for trends.js, safe to embed in a script element."""
    ranks = wef_ranks()
    risks = [
        {"name": item.subcategory, "category": category, **ranks[item.subcategory]}
        for category, items in load_taxonomy().categories.items()
        for item in items
    ]
    days = []
    for day, table in history:
        rows = {s.risk: s for s in table}
        days.append(
            {
                "date": day.isoformat(),
                "articles": [rows[r["name"]].articles for r in risks],
                "points": [rows[r["name"]].points for r in risks],
            }
        )
    data = {"colors": CATEGORY_COLORS, "risks": risks, "days": days}
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def render_trends(
    history: History, graphs: dict[date, DayGraph] | None = None
) -> str:
    """The section with all risks and the charts."""
    if not history:
        return ""
    day, table = history[-1]
    moves = _moves(history)
    rows = "".join(
        f'<tr><td>{r.rank}</td><td class="risk">{_name(r)}</td>'
        f"{moves[r.risk]}<td><b>{r.points}</b></td>"
        f"<td>{r.articles}</td><td>{r.stories}</td><td>{r.top_score or '&ndash;'}</td></tr>"
        for r in table
    )
    content = f"""<p class="date">{long_date(day)}</p>{_comparison(history)}
<div class="scroll"><table class="risks"><thead><tr><th>#</th><th class="risk">Risk</th><th>Change</th><th>Points</th><th>Articles</th><th>Confirmed stories</th><th>Top score</th></tr></thead>
<tbody>{rows}</tbody></table></div>"""
    views = "".join(
        f'<label><input type="radio" name="view" value="{key}"{" checked" if key == "table" else ""}>'
        f"<span>{title}</span></label>"
        for key, title in VIEWS.items()
    )
    return f"""<section id="trends"><h2>Which risks lead the news?</h2>
<p class="lead">All 33 risks of the WEF Global Risks Report, ranked every day by how much is reported about them and how serious the confirmed stories are.</p>
<form id="controls" hidden><fieldset><legend>Choose a view</legend>{views}</fieldset>
<label id="period-box">Per <select id="period"><option value="day">day</option><option value="week">week</option><option value="month">month</option></select></label>
<label id="horizon-box">Report outlook <select id="horizon"><option value="two_years">2 years</option><option value="ten_years">10 years</option></select></label></form>
<div class="card"><p id="text" class="date"></p>{GRAPH_CONTROLS}<div id="legend"></div>
<div id="chart" class="scroll" hidden></div>{GRAPH_DETAIL}<div id="table">{content}</div></div>
<p class="note">Points are the average of two values from 0 to 100: the number of articles compared with the most reported risk of the day, and the highest risk score of a confirmed story. Risks with equal results share a rank. The table measures attention in the news sources used here, not the actual likelihood or severity of a risk. The report ranks come from an expert survey, so a difference does not mean that the report was wrong.</p>
</section><div id="tip" role="status" hidden></div>
<script type="application/json" id="data">{chart_data(history)}</script>
<script type="application/json" id="graph-data">{graph_data(graphs or {})}</script>
<script>{GRAPH_SCRIPT.read_text(encoding="utf-8")}{SCRIPT_PATH.read_text(encoding="utf-8")}</script>
"""
