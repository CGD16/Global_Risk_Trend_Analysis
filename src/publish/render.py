"""Render one daily ranking as HTML and plain text.

The same boxes are used for the web page and the email, so the markup is limited to
tables and inline styles, which email programs support.
"""

import json
import re
from datetime import date
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import urlencode

from src.publish.imprint import FILE_NAME, imprint_from_environment, legal_links
from src.publish.privacy import FILE_NAME as PRIVACY
from src.publish.theme import FONT_STACK, site_header, themed
from src.schemas.ranking import RankedArticle, Ranking

BRAND = "Global Risk Trends"
SEARCH = "search.html"
# Category colours as printed in the WEF Global Risks Report 2026. They are used for areas
# only: orange text on white would be too hard to read.
CATEGORY_COLORS = {
    "Economic": "#0a81c4",
    "Environmental": "#008550",
    "Geopolitical": "#e87e23",
    "Societal": "#e63229",
    "Technological": "#922372",
}
CATEGORIES = tuple(CATEGORY_COLORS)
ACCENT = "#005eb8"
BACKGROUND = "#edf1f7"
SURFACE = "#ffffff"
HEADER = "#0b1f3a"
INK = "#16202e"
FONT = f"font-family:{FONT_STACK};"
TEXT = f"{FONT}font-size:17px;line-height:1.65;color:{INK};"
MUTED = f"{FONT}font-size:14px;line-height:1.5;color:#566172;"
CRITERIA = (
    ("systemic_impact", "Systemic impact", 35),
    ("novelty_escalation", "Novelty", 25),
    ("urgency", "Urgency", 20),
    ("source_reliability", "Sources", 20),
)
CATEGORY_SENTENCES = 4
WEF_RANKS_PATH = Path(__file__).resolve().parents[2] / "data" / "wef_ranks_2026.json"


@lru_cache
def wef_ranks() -> dict[str, dict]:
    """Short names and ranks as printed in the report (figure 10)."""
    return json.loads(WEF_RANKS_PATH.read_text(encoding="utf-8"))


def story_anchor(position: int) -> str:
    """The id of a story on the page of its day, counted in the order of selected()."""
    return f"story-{position + 1}"


def search_query(article: RankedArticle) -> str:
    """The part after # that shows all stories about the same risk on the search page."""
    return urlencode({"risk": risk_name(article.subcategory)})


def risk_name(risk: str) -> str:
    """Short name of a subcategory, without the examples in brackets."""
    return wef_ranks().get(risk, {}).get("short", risk)


def selected(ranking: Ranking) -> list[RankedArticle]:
    return [a for a in ranking.ranked_articles if a.include_in_newsletter]


def long_date(day: date) -> str:
    return f"{day:%A}, {day:%B} {day.day}, {day.year}"


def split_summary(summary: str) -> list[tuple[str, list[int]]]:
    """Split "Text. [1][2] More. [1]" into sentences with their source numbers."""
    return [
        (text.strip(), [int(n) for n in re.findall(r"\d+", marks)])
        for text, marks in re.findall(
            r"(.+?)\s*((?:\[\d+\])+)(?=\s|$)", summary, re.DOTALL
        )
    ]


def _link(url: str, label: str, style: str) -> str:
    if not url.startswith(("https://", "http://")):
        return label
    return f'<a href="{escape(url, quote=True)}" style="{style}">{label}</a>'


def _sentence(text: str, numbers: list[int], article: RankedArticle) -> str:
    marks = "".join(
        _link(
            article.sources[n - 1].url,
            f"[{n}]",
            f"color:{ACCENT};text-decoration:none;",
        )
        for n in numbers
        if 1 <= n <= len(article.sources)
    )
    return f'{escape(text)}&nbsp;<span style="font-size:13px;">{marks}</span>'


def _box(title: str, content: str, anchor: str, color: str = ACCENT) -> str:
    return f"""
<table role="presentation" id="{anchor}" width="100%" cellpadding="0" cellspacing="0"
 style="border:2px solid {color};border-radius:16px;background:{SURFACE};margin:0 0 24px;"><tr><td class="box" style="padding:26px 30px 28px;">
<h2 style="{FONT}font-size:15px;line-height:1.3;color:{INK};margin:0;"><span style="display:inline-block;width:12px;height:12px;border-radius:6px;background:{color};margin-right:8px;"></span>{escape(title)}</h2>
{content}
</td></tr></table>"""


def _sources(article: RankedArticle) -> str:
    links = " &middot; ".join(
        f"[{i}]&nbsp;"
        + _link(
            s.url, escape(s.source_name), "color:#566172;text-decoration:underline;"
        )
        for i, s in enumerate(article.sources, start=1)
    )
    return f'<p style="{MUTED}margin:14px 0 0;">Sources: {links}</p>'


def _button(article: RankedArticle) -> str:
    label = f"Read more at {escape(article.sources[0].source_name)}"
    link = _link(
        article.url,
        label,
        f"{FONT}display:inline-block;background:{ACCENT};color:#ffffff;font-size:15px;"
        "font-weight:bold;text-decoration:none;padding:11px 22px;border-radius:22px;",
    )
    return f'<p style="margin:20px 0 4px;">{link}</p>'


def _score_bars(article: RankedArticle) -> str:
    rows = ""
    for name, label, maximum in CRITERIA:
        points = getattr(article.score_breakdown, name)
        width = max(1, round(100 * points / maximum))
        rows += f"""<tr>
<td width="130" style="{MUTED}padding:5px 0;">{label}</td>
<td style="padding:5px 12px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#d5deea;border-radius:5px;"><tr><td style="padding:0;">
<table role="presentation" width="{width}%" cellpadding="0" cellspacing="0" style="background:{ACCENT};border-radius:5px;"><tr><td height="10" style="font-size:0;line-height:0;">&nbsp;</td></tr></table></td></tr></table></td>
<td width="50" align="right" style="{MUTED}color:{INK};padding:5px 0;white-space:nowrap;">{points}/{maximum}</td></tr>"""
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background:#f2f5fa;border-radius:12px;margin:14px 0 18px;"><tr><td style="padding:14px 18px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table>'
        "</td></tr></table>"
    )


def _story(article: RankedArticle, full: bool, anchor: str, search: bool) -> str:
    sentences = split_summary(article.summary)
    shown = sentences if full else sentences[:CATEGORY_SENTENCES]
    # Paragraphs of up to three sentences are easier to read than one block.
    size = 3 if full else CATEGORY_SENTENCES
    paragraphs = "".join(
        f'<p style="{TEXT}margin:0 0 14px;">'
        + " ".join(
            _sentence(text, numbers, article) for text, numbers in shown[i : i + size]
        )
        + "</p>"
        for i in range(0, len(shown), size)
    )
    count = len(article.sources)
    risk = escape(risk_name(article.subcategory))
    if search:
        risk = f'<a href="{SEARCH}#{search_query(article)}" style="color:#566172;">{risk}</a>'
    return f"""
<h3 id="{anchor}" style="{FONT}font-size:24px;line-height:1.25;letter-spacing:-0.01em;color:{INK};margin:14px 0 6px;">{escape(article.headline)}</h3>
<p style="{MUTED}margin:0 0 12px;">&#9650; Risk score {article.total_score}/100 &middot; {escape(article.category)} &middot; {risk} &middot; {count} independent sources</p>
{_score_bars(article) if full else ""}{paragraphs}{_sources(article)}{_button(article)}"""


def _summary(
    top: RankedArticle, by_category: dict[str, list[RankedArticle]], name: str
) -> str:
    greeting = f"Hey {escape(name)}," if name else "Good morning,"
    lead = split_summary(top.summary)
    text = f'<p style="{TEXT}font-weight:bold;margin:16px 0 8px;">{greeting}</p>'
    if lead:
        text += f'<p style="{TEXT}margin:0 0 16px;">{_sentence(*lead[0], top)}</p>'
    groups = [("Top News", "top-news", [top])]
    groups += [(c, c.lower(), items) for c, items in by_category.items() if items]
    for title, anchor, items in groups:
        text += (
            '<div style="border-top:1px solid #e1e7ef;padding:14px 0 10px;">'
            f'<p style="{TEXT}font-weight:bold;margin:0 0 6px;">{title}</p>'
        )
        for item in items:
            link = f'<a href="#{anchor}" style="color:{ACCENT};text-decoration:none;">'
            text += f'<p style="{TEXT}margin:0 0 8px;">&#9656; {link}{escape(item.headline)}</a></p>'
        text += "</div>"
    return text


def _body(ranking: Ranking, day: date, name: str, search: bool) -> str:
    articles = selected(ranking)
    anchors = {id(a): story_anchor(i) for i, a in enumerate(articles)}
    top, rest = articles[0], articles[1:]
    by_category = {c: [a for a in rest if a.category == c] for c in CATEGORIES}
    boxes = _box(
        f"Summary: {long_date(day)}", _summary(top, by_category, name), "summary"
    )
    boxes += _box(
        "Top News",
        _story(top, True, anchors[id(top)], search),
        "top-news",
        CATEGORY_COLORS[top.category],
    )
    for category, items in by_category.items():
        if items:
            divider = (
                '<div style="border-top:1px solid #e1e7ef;margin:22px 0 0;"></div>'
            )
            content = divider.join(
                _story(a, False, anchors[id(a)], search) for a in items
            )
        else:
            reason = (
                "Today's top story is from this category, see Top News."
                if top.category == category
                else "No story in this category was confirmed by two independent sources today."
            )
            content = f'<p style="{TEXT}margin:16px 0 0;">{reason}</p>'
        boxes += _box(category, content, category.lower(), CATEGORY_COLORS[category])
    return boxes


FOOTER = (
    "This briefing is produced automatically with AI from public news sources. Every story is "
    "reported by at least two independent sources, and the numbers show which source supports "
    "each sentence. A sentence with one number rests on a single source. Automated checks can "
    "miss errors, so please follow the links for important decisions."
)


def render_page(
    ranking: Ranking, day: date, name: str = "", email: bool = False, site_url: str = ""
) -> str:
    """Return the complete document, as an email or as the page of one day."""
    if email:
        # Links to the website need its public address; without one the name is plain text.
        home = site_url.rstrip("/")
        web = f"{home}/{day.isoformat()}.html" if home else ""
        brand = f'<span style="color:#62b0ff;">&#9650;</span> {BRAND}'
        if home:
            brand = _link(
                f"{home}/index.html", brand, "color:#ffffff;text-decoration:none;"
            )
        top = _link(web, "View in browser", "color:#c9d8ec;") if web else ""
        header = f"""<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{HEADER};"><tr><td align="center" style="padding:18px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:720px;text-align:left;"><tr>
<td style="{FONT}font-size:19px;font-weight:bold;color:#ffffff;">{brand}</td>
<td align="right" style="{MUTED}">{top}</td></tr></table></td></tr></table>"""
        contact = "Found a mistake or want to unsubscribe? Just reply to this email."
        legal = legal_links(home, "color:#566172;") if home else ""
    else:
        header = site_header(
            BRAND,
            [
                ("index.html", "All briefings"),
                ("index.html#trends", "Risks and charts"),
                (SEARCH, "Search"),
            ],
        )
        contact = "Found a mistake? Please reply to the newsletter email."
        legal = legal_links(style="color:#566172;")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{BRAND}: {long_date(day)}</title>
<style>@media (max-width:600px){{.box{{padding:18px 16px !important}}.page{{padding:20px 10px !important}}}}
a:focus-visible{{outline:2px solid {ACCENT};outline-offset:2px}}</style></head>
<body style="margin:0;padding:0;background:{BACKGROUND};">
{header}
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BACKGROUND};"><tr><td align="center" class="page" style="padding:28px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:720px;text-align:left;"><tr><td>
{_body(ranking, day, name, search=not email)}
<p style="{MUTED}margin:0 0 10px;">{FOOTER}</p>
<p style="{MUTED}margin:0;">{contact} {legal}</p>
</td></tr></table></td></tr></table></body></html>
"""
    return page if email else themed(page)


def render_text(
    ranking: Ranking, day: date, name: str = "", site_url: str = ""
) -> str:
    """Plain-text version for email programs that do not show HTML."""
    lines = [
        f"{BRAND}: {long_date(day)}",
        "",
        f"Hey {name}," if name else "Good morning,",
    ]
    for index, article in enumerate(selected(ranking)):
        title = "TOP NEWS" if index == 0 else article.category.upper()
        sentences = split_summary(article.summary)
        shown = sentences if index == 0 else sentences[:CATEGORY_SENTENCES]
        lines += [
            "",
            f"{title} | Risk score {article.total_score}/100 | {risk_name(article.subcategory)}",
            article.headline,
            "",
        ]
        lines += [
            f"{text} {''.join(f'[{n}]' for n in numbers)}" for text, numbers in shown
        ]
        lines += [
            f"[{i}] {s.source_name}: {s.url}" for i, s in enumerate(article.sources, 1)
        ]
    lines += [
        "",
        FOOTER,
        "Found a mistake or want to unsubscribe? Just reply to this email.",
    ]
    if site_url and imprint_from_environment():
        base = site_url.rstrip("/")
        lines += [f"Impressum: {base}/{FILE_NAME}", f"Datenschutz: {base}/{PRIVACY}"]
    return "\n".join(lines) + "\n"
