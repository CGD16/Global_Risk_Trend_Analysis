"""Prepare the knowledge graph for the start page; graph.js draws it."""

import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from src.agents.graph_agent import occurrences, plain
from src.schemas.graph import DayGraph
from src.schemas.news import Source

SCRIPT_PATH = Path(__file__).with_name("graph.js")

GRAPH_STYLE = """
#graph-controls{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:flex-end;font-size:14px;margin:0 0 10px}
#graph-controls label{display:block;color:#566172} #graph-controls input[type=date],#graph-controls select{display:block;margin-top:4px;font:inherit;padding:6px 10px;border-radius:8px;border:1px solid #c3ccd8;background:#ffffff;color:#16202e}
.range{position:relative;flex:1 1 220px;height:34px} .range::before{content:"";position:absolute;left:0;right:0;top:15px;height:4px;border-radius:2px;background:#d5deea}
.range input{position:absolute;inset:0;width:100%;height:34px;margin:0;background:none;pointer-events:none;-webkit-appearance:none;appearance:none}
.range input::-webkit-slider-runnable-track{background:none} .range input::-moz-range-track{background:none}
.range input::-webkit-slider-thumb{pointer-events:auto;-webkit-appearance:none;width:20px;height:20px;border:0;border-radius:50%;background:#005eb8;cursor:grab}
.range input::-moz-range-thumb{pointer-events:auto;width:20px;height:20px;border:0;border-radius:50%;background:#005eb8;cursor:grab}
.range input:focus-visible{outline:2px solid #005eb8;outline-offset:2px;border-radius:8px}
#graph-info{font-size:14px;color:#566172;margin:0 0 8px} #graph-key{font-size:13px;color:#566172;margin:8px 0 0}
#chart .node{cursor:pointer} #chart .node:focus{outline:none} #chart .node:focus-visible .ring{stroke:#16202e}
#detail{border-top:1px solid #e1e7ef;margin-top:14px;padding-top:14px;font-size:15px} #detail h3{margin:0 0 4px;font-size:18px;line-height:1.3} #detail p{margin:0 0 8px} #detail ul{margin:0 0 10px;padding-left:20px} #detail li{margin:0 0 6px}
#detail a{color:#005eb8} #detail button{font:inherit;color:#005eb8;background:none;border:0;padding:0;text-align:left;text-decoration:underline;cursor:pointer}
"""

GRAPH_CONTROLS = """<div id="graph-box" hidden><div id="graph-controls">
<label>From <input type="date" id="from"></label><label>To <input type="date" id="to"></label>
<div class="range"><input type="range" id="from-range" aria-label="Start date"><input type="range" id="to-range" aria-label="End date"></div>
<label>Group by <select id="group"><option value="day">day</option><option value="week">week</option><option value="month">month</option><option value="year">year</option></select></label>
</div><p id="graph-info" role="status"></p></div>"""

GRAPH_DETAIL = """<div id="graph-after" hidden><p id="graph-key">Every point is an article. Filled: from a confirmed story. Outlined: unconfirmed, often a single source. Labels are topics that occur in several stories. Arrows lead from cause to effect. Thin lines join articles about the same story.</p>
<div id="detail" aria-live="polite" hidden></div></div>"""


def _merge(graphs: dict[date, DayGraph]) -> dict[str, str]:
    """Map every story to its first version: same article or recognised as the same event."""
    parent = {s.id: s.id for g in graphs.values() for s in g.stories}

    def root(story: str) -> str:
        while parent[story] != story:
            parent[story] = parent[parent[story]]
            story = parent[story]
        return story

    first: dict[str, str] = {}
    pairs = [pair for g in graphs.values() for pair in g.same]
    for graph in graphs.values():
        for story in graph.stories:
            for article in story.articles:
                pairs.append((story.id, first.setdefault(article.url, story.id)))
    for a, b in pairs:
        if a in parent and b in parent:
            parent[root(a)] = root(b)
    return {story: root(story) for story in parent}


def _topics(graphs: dict[date, DayGraph], merged: dict[str, str]) -> dict[str, set]:
    """Return the stories of every topic that occurs in at least two of them."""
    names: dict[str, Counter] = defaultdict(Counter)
    members: dict[str, set[str]] = defaultdict(set)
    stories = [s for g in graphs.values() for s in g.stories]
    for story in stories:
        for name in story.topics:
            names[plain(name)][name] += 1
            members[plain(name)].add(merged[story.id])
    # The first word finds the few headlines in which the whole name can occur.
    by_word: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for story in stories:
        for word in re.findall(r"\w+", plain(story.headline)):
            by_word[word].add((merged[story.id], story.headline))
    result: dict[str, set[str]] = {}
    seen: set[frozenset[str]] = set()
    # Shorter names first, so of several names for the same stories the simplest stays.
    for key in sorted(names, key=lambda k: (len(k), k)):
        name = names[key].most_common(1)[0][0]
        words = re.findall(r"\w+", key)
        possible = by_word[words[0]] if words else ()
        found = members[key] | {s for s, text in possible if occurrences(text, name)}
        if len(found) >= 2 and frozenset(found) not in seen:
            seen.add(frozenset(found))
            result[name] = found
    return result


def graph_data(graphs: dict[date, DayGraph]) -> str:
    """Return the JSON for graph.js with all connected articles, safe to embed."""
    merged = _merge(graphs)
    topics = _topics(graphs, merged)
    causes = {}
    for graph in graphs.values():
        for link in graph.causes:
            if link.cause not in merged or link.effect not in merged:
                continue
            pair = merged[link.cause], merged[link.effect]
            if pair[0] != pair[1]:
                causes.setdefault(pair, link)
    connected = {s for members in topics.values() for s in members}
    connected |= {s for pair in causes for s in pair}

    articles: dict[str, dict] = {}
    confirmed: set[str] = set()
    every_url: dict[str, str] = {}  # date of every article, also of unconnected ones
    for graph in graphs.values():
        for story in graph.stories:
            key = merged[story.id]
            if story.confirmed:
                confirmed.add(key)
            for article in story.articles:
                if not article.url.startswith(("https://", "http://")):
                    continue
                every_url[article.url] = article.published_at.date().isoformat()
                if key in connected:
                    articles[article.url] = _article(article, story, key)
    numbers = {key: n for n, key in enumerate(sorted(connected))}
    loose = Counter(day for url, day in every_url.items() if url not in articles)
    data = {
        "articles": [
            a | {"story": numbers[a["story"]], "ok": a["story"] in confirmed}
            for a in articles.values()
        ],
        "topics": [
            {"name": name, "stories": sorted(numbers[s] for s in members)}
            for name, members in topics.items()
        ],
        "causes": [
            {
                "from": numbers[cause],
                "to": numbers[effect],
                "text": link.sentence,
                "url": link.evidence_url,
            }
            for (cause, effect), link in causes.items()
        ],
        "loose": loose,  # articles without a connection per day
    }
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def _article(article: Source, story, key: str) -> dict:
    return {
        "url": article.url,
        "title": story.headline,
        "source": article.source_name,
        "date": article.published_at.date().isoformat(),
        "category": story.category,
        "story": key,
    }
