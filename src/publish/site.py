"""Build the static website: one tile per day, newest first, and one page per day.

Run with: uv run python -m src.publish.site
"""

from datetime import date
from html import escape
from pathlib import Path

from src.agents.graph_agent import load_graphs
from src.publish.imprint import (
    FILE_NAME,
    imprint_content,
    imprint_from_environment,
    legal_links,
)
from src.publish.privacy import FILE_NAME as PRIVACY
from src.publish.privacy import privacy_content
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
    render_page,
    selected,
)
from src.publish.search import render_search
from src.publish.standings import (
    TREND_STYLE,
    History,
    load_standings,
    render_top,
    render_trends,
)
from src.publish.theme import FONT_STACK, site_header, themed
from src.schemas.graph import DayGraph
from src.schemas.ranking import Ranking

ROOT = Path(__file__).resolve().parents[2]
NEWS_DIR = ROOT / "dist" / "news"
SITE_DIR = ROOT / "dist" / "site"

STYLE = f"""
*{{box-sizing:border-box}}
body{{margin:0;background:{BACKGROUND};color:{INK};font:17px/1.6 {FONT_STACK}}}
main,footer,.wrap{{max-width:1120px;margin:0 auto;padding:0 20px}}
.band{{background:{HEADER};color:#fff;padding:56px 0 112px}}
h1{{font-size:clamp(32px,5.2vw,52px);line-height:1.08;letter-spacing:-.025em;max-width:19ch;margin:0 0 16px;text-wrap:balance}}
.intro{{max-width:60ch;color:#c9d8ec;margin:0}}
main{{margin-top:-64px}}
@media(min-width:900px){{.hero{{display:grid;grid-template-columns:1fr 440px;gap:48px;align-items:start}}}}
.top{{background:{SURFACE};color:{INK};border-radius:16px;padding:18px 22px 16px;margin:0}}
@media(max-width:899px){{.top{{margin-top:32px}}}}
.top h2{{font-size:17px;margin:0 0 8px}} .top a{{font-size:14px;color:{ACCENT}}}
{TREND_STYLE}
main h2.part,#trends>h2{{font-size:clamp(24px,3vw,32px);line-height:1.2;letter-spacing:-.02em;margin:52px 0 10px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:22px;list-style:none;margin:0;padding:0}}
.tile{{display:flex;flex-direction:column;height:100%;background:{SURFACE};border:2px solid {ACCENT};border-radius:16px;padding:24px 26px;color:inherit;text-decoration:none}}
.tile:hover h2{{color:{ACCENT}}}
.tile:focus-visible{{outline:3px solid {ACCENT};outline-offset:3px}}
.tile time{{font-size:14px;color:#566172}}
.tile h2{{font-size:22px;line-height:1.25;letter-spacing:-.01em;margin:8px 0 14px;text-wrap:balance}}
.tile ul{{list-style:none;margin:0 0 18px;padding:0;font-size:16px;line-height:1.45;color:#3c4858}}
.tile li{{position:relative;padding:9px 0 9px 23px;border-top:1px solid #e1e7ef}}
.tile li i{{position:absolute;left:0;top:15px;width:11px;height:11px;border-radius:50%}}
.meta{{margin-top:auto;font-size:14px;color:#566172}} .meta b{{color:{ACCENT}}}
.cat{{display:inline-block;margin:6px 14px 0 0;white-space:nowrap}} .cat i{{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px}}
@media(min-width:760px){{.latest{{grid-column:1/-1}} .latest .tile{{padding:32px 36px}} .latest h2{{font-size:32px;max-width:32ch}}}}
footer{{color:#566172;font-size:14px;padding-top:40px;padding-bottom:44px}} footer p{{max-width:75ch}}
"""


def load_rankings(folder: Path) -> list[tuple[date, Ranking]]:
    """Return all days that have at least one selected story, newest first."""
    days = []
    for path in folder.glob("????-??-??_ranking.json"):
        ranking = Ranking.model_validate_json(path.read_text(encoding="utf-8"))
        if selected(ranking):
            days.append((date.fromisoformat(path.name[:10]), ranking))
    return sorted(days, key=lambda item: item[0], reverse=True)


def _tile(day: date, ranking: Ranking, latest: bool) -> str:
    articles = selected(ranking)
    top, others = articles[0], articles[1:4]
    more = "".join(
        f'<li><i style="background:{CATEGORY_COLORS[a.category]}" role="img"'
        f' aria-label="{a.category}:"></i>{escape(a.headline)}</li>'
        for a in others
    )
    covered = [c for c in CATEGORIES if any(a.category == c for a in articles)]
    legend = "".join(
        f'<span class="cat"><i style="background:{CATEGORY_COLORS[c]}"></i>{c}</span>'
        for c in covered
    )
    stories = "1 story" if len(articles) == 1 else f"{len(articles)} stories"
    return f"""<li{' class="latest" id="latest"' if latest else ""}><a class="tile" style="border-color:{CATEGORY_COLORS[top.category]}" href="{day.isoformat()}.html">
<time datetime="{day.isoformat()}">{long_date(day)}</time>
<h2>{escape(top.headline)}</h2>
<ul>{more}</ul>
<div class="meta"><b>&#9650; {top.total_score}/100</b> top risk score &middot; {stories}<br>{legend}</div>
</a></li>"""


def render_index(
    days: list[tuple[date, Ranking]],
    history: History = (),
    graphs: dict[date, DayGraph] | None = None,
) -> str:
    """The start page: risk table, latest briefing, charts, earlier briefings."""
    tiles = [_tile(day, r, latest=i == 0) for i, (day, r) in enumerate(days)]
    content = (
        f'<ul class="grid">{tiles[0]}</ul>'
        if days
        else '<p class="tile">No briefing has been published yet.</p>'
    )
    links = [("#latest", "Latest briefing")] if days else []
    if history:
        links.append(("#trends", "Risks and charts"))
    content += render_trends(history, graphs)
    if tiles[1:]:
        links.append(("#earlier", "Earlier briefings"))
        earlier = "\n".join(tiles[1:])
        content += f'<h2 class="part" id="earlier">Earlier briefings</h2><ul class="grid">{earlier}</ul>'
    if days:
        links.append((SEARCH, "Search"))
    return themed(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{BRAND}: daily briefings</title>
<style>{STYLE}</style></head><body>
{site_header(BRAND, links)}
<section class="band"><div class="wrap hero"><div><h1>What changed the world's risks today</h1>
<p class="intro">One briefing per day, sorted into the five risk categories of the WEF Global Risks Report. Every story in the briefings is confirmed by at least two independent sources.</p></div>{render_top(history)}</div></section>
<main>{content}</main>
<footer><p>Produced automatically with AI from public news sources. This is an independent project and not affiliated with the World Economic Forum.</p><p>{legal_links()}</p></footer>
</body></html>
""")


def render_legal(title: str, content: str) -> str:
    """A German page that everyone can read: legal notice or privacy policy."""
    return themed(f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{BRAND}: {title}</title>
<style>{STYLE} main.imprint{{margin:0 auto;padding-top:44px;padding-bottom:60px}} .imprint h1{{margin:0;font-size:34px}} .imprint h2{{margin:28px 0 6px;font-size:20px}} .imprint p{{margin:0 0 12px;max-width:70ch}} .imprint a{{color:{ACCENT}}}</style></head><body>
{site_header(BRAND, [("index.html", "All briefings")])}
<main class="imprint">{content}</main>
<footer><p>{legal_links()}</p></footer>
</body></html>
""")


def build_site(news_dir: Path = NEWS_DIR, site_dir: Path = SITE_DIR) -> int:
    days = load_rankings(news_dir)
    site_dir.mkdir(parents=True, exist_ok=True)
    for day, ranking in days:
        (site_dir / f"{day.isoformat()}.html").write_text(
            render_page(ranking, day), encoding="utf-8"
        )
    (site_dir / "index.html").write_text(
        render_index(days, load_standings(news_dir), load_graphs(news_dir)), encoding="utf-8"
    )
    (site_dir / SEARCH).write_text(render_search(days), encoding="utf-8")
    if details := imprint_from_environment():
        for file, title, content in (
            (FILE_NAME, "Impressum", imprint_content(details)),
            (PRIVACY, "Datenschutzerklärung", privacy_content(details)),
        ):
            (site_dir / file).write_text(render_legal(title, content), encoding="utf-8")
    else:
        for file in (FILE_NAME, PRIVACY):
            (site_dir / file).unlink(missing_ok=True)
    return len(days)


if __name__ == "__main__":
    print(f"{build_site()} briefings published to {SITE_DIR / 'index.html'}")
