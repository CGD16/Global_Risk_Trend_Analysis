"""The search page: all published stories, filtered by risk and words in the browser."""

from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from src.publish.imprint import legal_links
from src.publish.render import (
    ACCENT,
    BACKGROUND,
    BRAND,
    CATEGORIES,
    CATEGORY_COLORS,
    HEADER,
    INK,
    SEARCH,
    SURFACE,
    long_date,
    risk_name,
    selected,
    story_anchor,
)
from src.publish.theme import FONT_STACK, site_header, themed
from src.schemas.ranking import RankedArticle, Ranking

SCRIPT_PATH = Path(__file__).with_name("search.js")

STYLE = f"""
*{{box-sizing:border-box}} [hidden]{{display:none !important}}
body{{margin:0;background:{BACKGROUND};color:{INK};font:17px/1.6 {FONT_STACK}}}
.wrap,main,footer{{max-width:960px;margin:0 auto;padding:0 20px}}
.band{{background:{HEADER};color:#fff;padding:52px 0 40px}}
h1{{font-size:clamp(30px,4.6vw,46px);line-height:1.1;letter-spacing:-.025em;margin:0 0 24px;text-wrap:balance}}
.field{{position:relative;display:block}}
.field svg{{position:absolute;left:20px;top:19px;width:22px;height:22px;fill:none;stroke:#566172;stroke-width:2;stroke-linecap:round}}
.field input{{width:100%;height:60px;padding:0 20px 0 56px;font:19px {FONT_STACK};color:{INK};background:{SURFACE};border:0;border-radius:16px}}
.field input::placeholder{{color:#566172;opacity:1}}
.chips{{display:flex;flex-wrap:wrap;gap:8px;border:0;margin:18px 0 0;padding:0}}
.chips label{{position:relative;cursor:pointer}} .chips input{{position:absolute;opacity:0}}
.chips span{{display:flex;align-items:center;gap:8px;padding:7px 16px;border:1px solid #4a5f80;border-radius:20px;font-size:15px;color:#c9d8ec;transition:background .15s,color .15s}}
.chips label:hover span{{border-color:#c9d8ec;color:#fff}}
.chips input:checked+span{{background:{SURFACE};border-color:{SURFACE};color:{INK};font-weight:bold}}
.chips small{{font-size:13px;font-weight:normal;opacity:.75}}
i{{flex:none;display:inline-block;width:10px;height:10px;border-radius:50%}}
.field input:focus-visible,.chips input:focus-visible+span{{outline:3px solid #62b0ff;outline-offset:3px}}
.bar{{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;margin:26px 0 0}}
#count{{margin:0 auto 0 0;font-size:20px;font-weight:bold;letter-spacing:-.01em}}
.bar button{{height:40px;font:15px {FONT_STACK};border-radius:20px;border:1px solid #c3ccd8;background:{SURFACE};color:{INK};padding:0 16px;cursor:pointer}}
.bar button:hover,#open[aria-expanded=true]{{border-color:{ACCENT}}}
.menu{{position:relative;width:340px;max-width:100%}}
#open{{display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%}}
#chosen{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
#open svg{{flex:none;width:14px;height:14px;fill:none;stroke:#566172;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round;transition:transform .15s}}
#open[aria-expanded=true] svg{{transform:rotate(180deg)}}
#risks{{position:absolute;z-index:3;right:0;top:48px;width:420px;max-width:calc(100vw - 40px);max-height:min(460px,65vh);overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;scrollbar-color:#c3ccd8 transparent;margin:0;padding:8px;background:{SURFACE};border:1px solid #c3ccd8;border-radius:16px;box-shadow:0 16px 40px rgba(0,0,0,.28)}}
#risks p{{display:flex;align-items:center;gap:8px;margin:12px 12px 4px;font-size:13px;font-weight:bold;color:#566172}}
#risks label{{position:relative;display:block;cursor:pointer}} #risks input{{position:absolute;opacity:0}}
#risks span{{display:flex;justify-content:space-between;gap:16px;padding:8px 12px;border-radius:10px;font-size:15px;line-height:1.4}}
#risks small{{font-size:13px;line-height:21px;color:#566172;font-variant-numeric:tabular-nums}}
#risks label:hover span{{background:#f2f5fa}}
#risks input:checked+span{{background:{ACCENT};color:#fff}} #risks input:checked+span small{{color:#fff}}
#risks input:focus-visible+span{{outline:2px solid #62b0ff;outline-offset:-2px}}
.day h2{{font-size:15px;font-weight:bold;color:#566172;margin:32px 0 10px}}
.day ul{{list-style:none;margin:0;padding:0;background:{SURFACE};border-radius:16px;overflow:hidden}}
.day li+li{{border-top:1px solid #e1e7ef}}
.day a{{display:grid;grid-template-columns:1fr auto;gap:4px 24px;align-items:center;padding:18px 24px;color:inherit;text-decoration:none;transition:background .15s}}
.day a:hover{{background:#f2f5fa}} .day a:hover b{{text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}}
.day a:focus-visible{{outline:3px solid {ACCENT};outline-offset:-3px;border-radius:16px}}
.bar :focus-visible{{outline:3px solid {ACCENT};outline-offset:2px}}
.day b{{font-size:19px;line-height:1.35;letter-spacing:-.005em;text-wrap:pretty}}
.meta{{font-size:14px;line-height:1.5;color:#566172}} .meta i{{margin-right:8px}}
.score{{grid-row:span 2;text-align:right;font-size:24px;font-weight:bold;line-height:1.1;font-variant-numeric:tabular-nums}}
.score small{{display:block;font-size:12px;font-weight:normal;color:#566172;margin-top:3px}}
#none{{background:{SURFACE};border-radius:16px;padding:36px 24px;margin:32px 0 0;text-align:center;color:#566172}}
footer{{font-size:14px;color:#566172;padding-top:36px;padding-bottom:44px}}
@media(max-width:600px){{.band{{padding:32px 0 26px}} .day a{{padding:16px;column-gap:14px}} .day b{{font-size:17px}} .menu{{width:100%;order:3}} #risks{{width:100%}}}}
@media(prefers-reduced-motion:reduce){{*{{transition:none !important}}}}
"""


def _story(day: date, position: int, article: RankedArticle) -> str:
    risk = escape(risk_name(article.subcategory), quote=True)
    sources = ", ".join(escape(s.source_name) for s in article.sources)
    return f"""<li data-category="{article.category}" data-risk="{risk}"><a href="{day.isoformat()}.html#{story_anchor(position)}">
<b>{escape(article.headline)}</b><span class="score">{article.total_score}<small>risk score</small></span>
<span class="meta"><i style="background:{CATEGORY_COLORS[article.category]}"></i>{article.category} &middot; {risk} &middot; {sources}</span></a></li>"""


def _day(day: date, ranking: Ranking) -> str:
    stories = "\n".join(_story(day, i, a) for i, a in enumerate(selected(ranking)))
    return f"""<section class="day"><h2><time datetime="{day.isoformat()}">{long_date(day)}</time></h2>
<ul>{stories}</ul></section>"""


def _chips(articles: list[RankedArticle]) -> str:
    """One button per category that has stories."""
    counts = Counter(a.category for a in articles)
    chips = f"""<label><input type="radio" name="category" value="" checked><span>All <small>{len(articles)}</small></span></label>"""
    for name in CATEGORIES:
        if counts[name]:
            chips += (
                f'<label><input type="radio" name="category" value="{name}"><span>'
                f'<i style="background:{CATEGORY_COLORS[name]}"></i>{name} '
                f"<small>{counts[name]}</small></span></label>"
            )
    return chips


def _risks(articles: list[RankedArticle]) -> str:
    """The risks that have stories, grouped by category."""
    risks = Counter((a.category, risk_name(a.subcategory)) for a in articles)
    result = """<label><input type="radio" name="risk" value="" checked><span>All risks</span></label>"""
    for category in CATEGORIES:
        options = ""
        for (group, name), count in sorted(risks.items()):
            if group == category:
                label = escape(name, quote=True)
                options += (
                    f'<label><input type="radio" name="risk" value="{label}">'
                    f"<span>{label} <small>{count}</small></span></label>"
                )
        if options:
            result += (
                f'<div role="group" aria-label="{category}" data-category="{category}">'
                f'<p aria-hidden="true"><i style="background:{CATEGORY_COLORS[category]}"></i>'
                f"{category}</p>{options}</div>"
            )
    return result


def render_search(days: list[tuple[date, Ranking]]) -> str:
    articles = [a for _, ranking in days for a in selected(ranking)]
    results = "\n".join(_day(day, ranking) for day, ranking in days)
    return themed(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{BRAND}: search</title>
<style>{STYLE}</style></head><body>
{site_header(BRAND, [("index.html", "All briefings"), ("index.html#trends", "Risks and charts"), (SEARCH, "Search")])}
<form id="search"><section class="band"><div class="wrap"><h1>Search all briefings</h1>
<div id="filters" hidden><label class="field"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/></svg>
<input type="search" name="q" autocomplete="off" aria-label="Search headlines, risks and sources" placeholder="Headline, risk or source"></label>
<fieldset class="chips" aria-label="Category">{_chips(articles)}</fieldset></div></div></section>
<main><div class="bar" id="bar" hidden><p id="count" role="status"></p>
<button type="reset" id="clear">Clear filters</button>
<div class="menu"><button type="button" id="open" aria-expanded="false" aria-controls="risks" aria-label="Risk: All risks"><span id="chosen">All risks</span><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg></button>
<fieldset id="risks" aria-label="Risk" hidden>{_risks(articles)}</fieldset></div></div>
<div id="stories">{results}</div>
<p id="none" hidden>No story fits. Try fewer words or another risk.</p></main></form>
<footer><p>{legal_links()}</p></footer>
<script>{SCRIPT_PATH.read_text(encoding="utf-8")}</script>
</body></html>
""")
