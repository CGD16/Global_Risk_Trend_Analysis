"""Knowledge graph: find out how the stories of a day are connected with other stories.

Run with: uv run --env-file .env python -m src.agents.graph_agent 2026-12-23 [more days]

The model only proposes connections. Code keeps those that can be shown in the articles:
a topic must occur in the story, and cause and effect need a passage that is literally in
the text. The texts are read again from the article pages and are not stored.
"""

import argparse
import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from itertools import batched
from pathlib import Path

from openai import OpenAIError

from src.agents.news_agent import OUTPUT_DIR, _ask, _names, _numbers
from src.llm.client import InvalidModelOutput
from src.schemas.graph import (
    CauseCheck,
    CauseLink,
    Connections,
    DayGraph,
    FoundLink,
    GraphStory,
)
from src.schemas.news import NewsReport, Source, Verification
from src.tools.article import fetch_text

logger = logging.getLogger(__name__)

LOOKBACK_DAYS = 30  # earlier stories a new one is compared with
MAX_CANDIDATES = 10
MAX_TEXTS = 3  # articles read per story
MAX_TEXT_CHARS = 3500
MIN_QUOTE_CHARS = 25
CHECK_BATCH = 15

# Names that would connect almost everything. The prompt excludes them as well.
TOO_GENERAL = frozenset(
    """artificial intelligence|climate change|inflation|war
    |sanctions|congress|parliament|government|christmas|police|un|united nations|eu
    |european union|nato|white house|kremlin|pentagon|trump|trump administration|donald trump
    |biden|putin|zelensky|merz|netanyahu|us|usa|u.s.|united states|america|uk|united kingdom
    |britain|england|germany|deutschland|france|spain|italy|poland|russia|russland|ukraine
    |china|taiwan|japan|india|pakistan|iran|iraq|israel|gaza|syria|turkey|afghanistan|egypt
    |sudan|south sudan|nigeria|kenya|south africa|brazil|mexico|canada|australia|cuba|peru
    |venezuela|europe|africa|asia|middle east|washington|moscow|kyiv|kiev|berlin|london
    |beijing|brussels|paris|new york|texas|florida|ai|ki|x|democrats|republicans
    |sabotage|terrorism|cyberattack|ceasefire|ransomware|zdf|deutschlandfunk|the independent|rfe/rl|afp|dpa|reuters|ap""".replace(
        "\n", ""
    )
    .replace("    ", "")
    .split("|")
)


# One topic for both spellings.
LONG_NAMES = {
    "IMF": "International Monetary Fund",
    "WHO": "World Health Organization",
    "ICE": "Immigration and Customs Enforcement",
}


def plain(text: str) -> str:
    """Lower case, without accents, typographic quotes and repeated spaces."""
    text = "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    )
    text = re.sub(r"[“”„«»\"'‘’‚`]", "'", text).replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip().casefold()


def _stems(words) -> set[str]:
    """Word beginnings, because names differ slightly: Serbian, serbische."""
    return {plain(w)[:4] for w in words if len(w) >= 4}


def candidates(
    story: GraphStory, text: str, others: list[GraphStory]
) -> list[GraphStory]:
    """Return the other stories whose names occur in this one, most similar first."""
    known = _stems(re.findall(r"\w+", f"{story.headline} {text}"))
    seen = {a.url for a in story.articles}
    scored = [(len(_stems(_names(o.headline)) & known), o) for o in others]
    result: list[GraphStory] = []
    for score, other in sorted(scored, key=lambda s: -s[0]):
        urls = {a.url for a in other.articles}
        # Stories that share an article are the same one anyway, see publish/graph.py.
        if score < 2 or urls & seen:
            continue
        seen |= urls
        result.append(other)
        if len(result) == MAX_CANDIDATES:
            break
    return result


def occurrences(text: str, name: str) -> int:
    """Count a name in a text. Short acronyms keep their case: ICE is not ice."""
    if not (len(name) <= 5 and name.isupper()):
        text, name = plain(text), plain(name)
    return len(re.findall(rf"(?<!\w){re.escape(name)}(?!\w)", text))


def valid_topics(names: list[str], headline: str, text: str) -> list[str]:
    """Keep names that are in the headline or more than a passing mention in the text."""
    kept = {}
    for name in names:
        key = plain(name)
        if len(key) < 3 or key in TOO_GENERAL:
            continue
        if occurrences(headline, name) or occurrences(text, name) >= 2:
            name = LONG_NAMES.get(name, name)
            kept.setdefault(plain(name), name)
    return list(kept.values())


def evidence_for(
    link: FoundLink, other: GraphStory, texts: dict[str, str]
) -> str | None:
    """Return the URL of the article that contains the quote, or None if it is no proof."""
    quote = plain(link.quote)
    if len(quote) < MIN_QUOTE_CHARS or len(link.sentence) < 5:
        return None
    if not _stems(re.findall(r"\w+", link.quote)) & _stems(_names(other.headline)):
        return None  # the passage does not speak about the other story
    if not _numbers(link.sentence) <= _numbers(link.quote):
        return None
    return next((url for url, text in texts.items() if quote in plain(text)), None)


def _confirmed(cause: GraphStory, effect: GraphStory, link: FoundLink) -> bool:
    """Second pass: does the passage really say that one event led to the other?"""
    payload = {
        "cause": cause.headline,
        "effect": effect.headline,
        "passage": link.quote,
        "sentence": link.sentence,
    }
    check = _ask("graph_check", payload, CauseCheck, 200)
    return all(check.model_dump().values())


def similarity(a: str, b: str) -> tuple[int, float]:
    """Return the number of shared words of two headlines and their share of the shorter."""
    first, second = (_stems(re.findall(r"\w+", text)) for text in (a, b))
    shared = len(first & second)
    return shared, shared / (min(len(first), len(second)) or 1)


def same_story(a: str, b: str, proposed: bool = False) -> bool:
    """Compare headlines. The model alone merges too much, e.g. everything about El Niño."""
    shared, share = similarity(a, b)
    return (
        (shared >= 3 and share >= 0.5) if proposed else (shared >= 4 and share >= 0.75)
    )


def without_violations(stories: list[GraphStory]) -> list[GraphStory]:
    """Drop unconfirmed stories whose headline breaks an editorial principle.

    Confirmed headlines were checked by the news agent. A headline without a result is
    dropped as well.
    """
    allowed = {s.id for s in stories if s.confirmed}
    for batch in batched([s for s in stories if not s.confirmed], CHECK_BATCH):
        payload = {
            "sentences": [
                {"id": i, "text": s.headline} for i, s in enumerate(batch, start=1)
            ],
            "sources": [],
        }
        try:
            checks = _ask("news_verify", payload, Verification, 1500).checks
        except InvalidModelOutput:
            logger.warning("%d headlines could not be checked", len(batch))
            continue
        issues: dict[int, set[str]] = {}
        for check in checks:
            issues.setdefault(check.id, set()).add(check.issue)
        allowed |= {
            s.id for i, s in enumerate(batch, start=1) if issues.get(i) == {"none"}
        }
    return [s for s in stories if s.id in allowed]


def stories_of(report: NewsReport, day: date) -> list[GraphStory]:
    found = [(e, True) for e in report.events] + [
        (e, False) for e in report.unconfirmed
    ]
    return [
        GraphStory(
            id=f"{day.isoformat()}-{number}",
            category=event.category,
            subcategory=event.subcategory,
            headline=event.headline,
            confirmed=confirmed,
            articles=event.sources,
        )
        for number, (event, confirmed) in enumerate(found, start=1)
        if event.sources
    ]


def _read(articles: list[Source]) -> dict[str, str]:
    """Return the readable texts by URL, only in memory."""
    with ThreadPoolExecutor(max_workers=5) as pool:
        texts = pool.map(lambda a: fetch_text(a.url)[:MAX_TEXT_CHARS], articles)
        return {a.url: text for a, text in zip(articles, texts, strict=True) if text}


def connect(stories: list[GraphStory], earlier: list[GraphStory]) -> DayGraph:
    """Add topics to the stories and link them with each other and with earlier ones."""
    graph = DayGraph(stories=stories)
    all_texts = _read(
        list({a.url: a for s in stories for a in s.articles[:MAX_TEXTS]}.values())
    )
    logger.info("%d stories, %d articles readable", len(stories), len(all_texts))
    failed = 0
    for number, story in enumerate(stories):
        graph.same += [
            (story.id, other.id)
            for other in stories[:number] + earlier
            if same_story(story.headline, other.headline)
        ]
        texts = {a.url: all_texts[a.url] for a in story.articles if a.url in all_texts}
        text = "\n".join(texts.values())
        others = candidates(
            story, text, [s for s in stories if s is not story] + earlier
        )
        payload = {
            "story": {"headline": story.headline, "texts": list(texts.values())},
            "other_stories": [
                {"id": i, "headline": o.headline} for i, o in enumerate(others, start=1)
            ],
        }
        try:
            found = _ask("graph_links", payload, Connections, 1200)
            story.topics = valid_topics(found.topics, story.headline, text)
            for link in found.links:
                if not 1 <= link.id <= len(others):
                    continue
                other = others[link.id - 1]
                if link.relation == "same_event":
                    if same_story(story.headline, other.headline, proposed=True):
                        graph.same.append((story.id, other.id))
                    continue
                url = evidence_for(link, other, texts)
                cause, effect = (
                    (other, story) if link.relation == "caused_by" else (story, other)
                )
                if not url or not _confirmed(cause, effect, link):
                    continue
                graph.causes.append(
                    CauseLink(
                        cause=cause.id,
                        effect=effect.id,
                        sentence=link.sentence,
                        quote=link.quote,
                        evidence_url=url,
                    )
                )
        except ValueError:  # invalid model output: the story just stays unconnected
            failed += 1
    if failed:
        logger.warning("%d of %d stories could not be compared", failed, len(stories))
    if stories and failed == len(stories):
        raise InvalidModelOutput("No story could be compared")
    return graph


def load_graphs(folder: Path) -> dict[date, DayGraph]:
    """Return the stored graphs, oldest first; files that cannot be read are left out."""
    graphs = {}
    for path in sorted(folder.glob("????-??-??_graph.json")):
        try:
            graphs[date.fromisoformat(path.name[:10])] = DayGraph.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except ValueError:
            logger.warning("Ignoring the unreadable file %s", path.name)
    return graphs


def create_graph(folder: Path, day: date) -> bool:
    """Create the graph of a day; return False if it exists or there is no news."""
    path = folder / f"{day.isoformat()}_graph.json"
    news = folder / f"{day.isoformat()}.json"
    if path.exists() or not news.exists():
        return False
    report = NewsReport.model_validate_json(news.read_text(encoding="utf-8"))
    earlier = [
        story
        for other, graph in reversed(load_graphs(folder).items())
        if day - timedelta(days=LOOKBACK_DAYS) <= other < day
        for story in graph.stories
    ]
    found = stories_of(report, day)
    stories = without_violations(found)
    logger.info("%d headlines left out", len(found) - len(stories))
    graph = connect(stories, earlier)
    path.write_text(graph.model_dump_json(indent=2) + "\n", encoding="utf-8")
    logger.info(
        "Knowledge graph of %s: %d stories, %d causes",
        day, len(graph.stories), len(graph.causes),
    )  # fmt: skip
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the knowledge graph of days.")
    parser.add_argument(
        "days", nargs="+", type=date.fromisoformat, metavar="YYYY-MM-DD"
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        for day in sorted(args.days):
            if not create_graph(OUTPUT_DIR, day):
                logger.info("%s: nothing to do", day)
    except (ValueError, OpenAIError, OSError) as exc:
        raise SystemExit(f"Knowledge graph failed: {type(exc).__name__}") from None


if __name__ == "__main__":
    main()
