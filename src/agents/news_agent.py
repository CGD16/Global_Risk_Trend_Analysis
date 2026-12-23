"""Daily news scout: collect, group and fact-check news of the last 24 hours.

Run with: uv run --env-file .env python -m src.agents.news_agent [--categories Economic ...]

Code decides everything that must be reliable (time window, allowed sources, URLs,
two-source rule). The model classifies, groups, summarizes and compares texts.
"""

import argparse
import json
import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from itertools import batched
from pathlib import Path
from urllib.parse import urlsplit

from openai import OpenAIError
from pydantic import BaseModel, ValidationError

from src.agents.taxonomy_agent import load_taxonomy
from src.llm.client import InvalidModelOutput, complete
from src.schemas.news import (
    Article,
    Classification,
    EventGroups,
    Fact,
    Matches,
    NewsEvent,
    NewsReport,
    RemovedSentence,
    Source,
    Summary,
    UnconfirmedEvent,
    Verification,
)
from src.schemas.research import SearchRequest
from src.schemas.taxonomy import Category, Taxonomy
from src.tools.article import fetch_text
from src.tools.rss import fetch_feed
from src.tools.search import SearchTool, SearchToolError
from src.tools.tavily import TavilySearchTool

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SOURCES_PATH = ROOT / "data" / "news_sources.json"
PROMPT_DIR = ROOT / "prompts"
OUTPUT_DIR = ROOT / "dist" / "news"

RISKS_PER_SEARCH = 3  # 33 risks -> 12 searches
MAX_FOLLOW_UPS = 4  # searches per category for a second source
FULL_TEXT_CHARS = 1200  # shorter texts are only teasers
MAX_EVENTS = 8  # confirmed events per category
BATCH_SIZE = 25
MAX_ARTICLES_PER_CATEGORY = 80
MAX_SOURCES_PER_EVENT = 5
MAX_SOURCE_CHARS = 4000

# Opinion and paid content are kept apart from news; videos have no usable text.
NOT_NEWS = re.compile(
    r"/(opinions?|commentisfree|kommentare?|meinung|sponsored|advertorial|paid|partner-content|videos?|podcasts?)\b",
    re.IGNORECASE,
)

# "Dozens" cannot be checked against a figure, so it must not appear in a headline.
VAGUE_QUANTITY = re.compile(
    r"\b(dozens|scores|hundreds|thousands|millions)\b", re.IGNORECASE
)

Sources = dict[str, dict[str, list[str]]]


# --- Rules that must not depend on the model ---


def publisher_of(url: str, sources: Sources) -> str | None:
    """Return the trusted publisher of a URL, or None if it is not an article we accept."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if len(parts.path.strip("/")) < 8 or NOT_NEWS.search(
        parts.path
    ):  # also drops home pages
        return None
    for name, config in sources.items():
        if any(host == d or host.endswith("." + d) for d in config["domains"]):
            return name
    return None


def origin_of(article: Article) -> str:
    """Return who originally reported it: reprinted agency copy is not a second source."""
    dateline = re.search(r"\((Reuters|AP|AFP|dpa|PA)\)\s*[-–—]", article.text[:1500])
    return dateline.group(1) if dateline else article.publisher


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.casefold())
    return {tuple(words[i : i + 5]) for i in range(len(words) - 4)}


def independent(articles: list[Article]) -> list[Article]:
    """Keep one article per original source; drop texts largely copied from a kept one."""
    kept: list[Article] = []
    # Longest text first, so the most detailed version of each source is used.
    for article in sorted(articles, key=lambda a: len(a.text), reverse=True):
        shingles = _shingles(article.text)
        copied = any(
            shingles and len(shingles & _shingles(k.text)) / len(shingles) > 0.4
            for k in kept
        )
        if not copied and origin_of(article) not in {origin_of(k) for k in kept}:
            kept.append(article)
    return kept


def _numbers(text: str) -> set[str]:
    # Ignore separators: "1,200" (English) equals "1.200" (German).
    return {re.sub(r"[.,]", "", n) for n in re.findall(r"\d+(?:[.,]\d+)*", text)}


def split_sentences(entries: list[str]) -> list[str]:
    """The model sometimes puts several sentences into one entry; each needs its own proof."""
    result = []
    for entry in entries:
        # A lowercase letter, digit or closing mark before the period skips "U.S. Army".
        parts = re.sub(
            r"(?<=[a-z0-9%)\]\"”])(?<!\b[ap]\.m)([.!?][\"”]?)\s+(?=[A-Z\"“])",
            r"\1\n",
            entry,
        )
        parts = re.sub(
            r"\b(Mr|Mrs|Ms|Dr|St|Gen|Lt|Sen|Gov|Prof|No)\.\n", r"\1. ", parts
        )
        # Fragments of the JSON structure are not sentences.
        result += [
            p.strip()
            for p in parts.split("\n")
            if re.search(r"[.!?][\"”]?$", p.strip())
        ]
    return list(dict.fromkeys(result))


# --- Collecting ---


def _search(
    tool: SearchTool,
    query: str,
    sources: Sources,
    start: datetime,
    end: datetime,
) -> list[Article]:
    request = SearchRequest(
        query=query[:200],
        start_date=start.date(),
        end_date=end.date(),
        max_results=20,
        news=True,
        domains=tuple(d for config in sources.values() for d in config["domains"]),
    )
    articles = []
    for result in tool.search(request):
        url = str(result.url)
        publisher = publisher_of(url, sources)
        if publisher and result.published_at:
            articles.append(
                Article(
                    title=result.title,
                    url=url,
                    publisher=publisher,
                    published_at=result.published_at,
                    teaser=result.excerpt or "",
                    text=result.text or result.excerpt or "",
                )
            )
    return _recent(articles, start, end)


def _recent(articles: list[Article], start: datetime, end: datetime) -> list[Article]:
    return [a for a in articles if start <= a.published_at <= end]


def collect(
    taxonomy: Taxonomy,
    tool: SearchTool,
    sources: Sources,
    start: datetime,
    end: datetime,
) -> list[Article]:
    """Read all feeds; search the same publishers by category.

    Single failures are tolerated.
    """
    jobs = [
        (lambda url=url, name=name: _recent(fetch_feed(url, name), start, end))
        for name, config in sources.items()
        for url in config["feeds"]
    ]
    for items in taxonomy.categories.values():
        for group in batched(items, RISKS_PER_SEARCH):
            query = " ".join(item.keywords[0] for item in group)
            jobs.append(lambda query=query: _search(tool, query, sources, start, end))

    def run(job) -> list[Article]:
        try:
            return job()
        except SearchToolError as exc:
            logger.warning("%s", exc)
            return []

    with ThreadPoolExecutor(max_workers=4) as pool:
        found = [article for articles in pool.map(run, jobs) for article in articles]
    if not found:
        raise SearchToolError("No news found")

    # The same URL can come from a feed (teaser) and a search (full text): keep the longer one.
    unique: dict[str, Article] = {}
    for article in found:
        key = article.url.split("?")[0]
        if key not in unique or len(article.text) > len(unique[key].text):
            unique[key] = article
    return list(unique.values())


def with_full_text(articles: list[Article]) -> list[Article]:
    """Replace feed teasers by the text of the article page where that is allowed."""

    def load(article: Article) -> Article:
        if len(article.text) >= FULL_TEXT_CHARS:
            return article
        text = fetch_text(article.url)
        return (
            article.model_copy(update={"text": text})
            if len(text) > len(article.text)
            else article
        )

    with ThreadPoolExecutor(max_workers=MAX_SOURCES_PER_EVENT) as pool:
        return list(pool.map(load, articles))


# --- Model steps ---


def _ask[T: BaseModel](
    prompt: str, payload: dict, schema: type[T], max_tokens: int
) -> T:
    content, _ = complete(
        (PROMPT_DIR / f"{prompt}.txt").read_text(encoding="utf-8").strip(),
        json.dumps(payload, ensure_ascii=False),
        max_tokens=max_tokens,
        schema=schema,
    )
    try:
        return schema.model_validate_json(content)
    except ValidationError as exc:
        raise InvalidModelOutput(f"Invalid output for {prompt}") from exc


def _listing(articles: list[Article]) -> list[dict]:
    return [
        {"id": i, "source": a.publisher, "title": a.title, "teaser": a.teaser[:250]}
        for i, a in enumerate(articles, start=1)
    ]


def _pick(ids: list[int], articles: list[Article]) -> list[Article]:
    return [articles[i - 1] for i in dict.fromkeys(ids) if 1 <= i <= len(articles)]


def classify(
    articles: list[Article], taxonomy: Taxonomy
) -> dict[Category, dict[str, str]]:
    """Return {category: {article url: subcategory}} for relevant articles."""
    risks = [
        (c, item.subcategory)
        for c, items in taxonomy.categories.items()
        for item in items
    ]
    listing = [
        {"id": i, "risk": f"{c}: {name}"} for i, (c, name) in enumerate(risks, start=1)
    ]
    result: dict[Category, dict[str, str]] = {c: {} for c in taxonomy.categories}
    for batch in batched(articles, BATCH_SIZE):
        batch = list(batch)
        payload = {"risks": listing, "articles": _listing(batch)}
        for item in _ask("news_classify", payload, Classification, 1200).items:
            if 1 <= item.risk <= len(risks) and 1 <= item.id <= len(batch):
                category, subcategory = risks[item.risk - 1]
                result[category][batch[item.id - 1].url] = subcategory
    return result


def group_events(articles: list[Article]) -> list[tuple[str, list[Article]]]:
    newest = sorted(articles, key=lambda a: a.published_at, reverse=True)
    if len(newest) > MAX_ARTICLES_PER_CATEGORY:
        logger.warning(
            "Only the newest %d articles are grouped", MAX_ARTICLES_PER_CATEGORY
        )
        newest = newest[:MAX_ARTICLES_PER_CATEGORY]
    groups = _ask("news_cluster", {"articles": _listing(newest)}, EventGroups, 3000)
    events, used = [], set()
    for group in groups.events:
        members = [a for a in _pick(group.ids, newest) if a.url not in used]
        used.update(a.url for a in members)
        if members:
            events.append((group.headline, members))
    return events


def find_second_source(
    headline: str,
    known: list[Article],
    tool: SearchTool,
    sources: Sources,
    start: datetime,
    end: datetime,
) -> list[Article]:
    """Search for the event itself and return all articles that report it."""
    urls = {a.url for a in known}
    candidates = [
        a for a in _search(tool, headline, sources, start, end) if a.url not in urls
    ]
    if not candidates:
        return known
    payload = {
        "event": {"headline": headline, "report": known[0].text[:800]},
        "articles": _listing(candidates),
    }
    return known + _pick(_ask("news_match", payload, Matches, 200).ids, candidates)


def write_checked_summary(
    headline: str, articles: list[Article]
) -> tuple[str | None, list[Fact], list[RemovedSentence]]:
    """Summarize the sources, then keep only sentences that a second pass finds in them.

    The returned headline is None if two sources do not confirm the central event.
    """
    texts = [
        {
            "id": i,
            "source": a.publisher,
            "title": a.title,
            "text": a.text[:MAX_SOURCE_CHARS],
        }
        for i, a in enumerate(articles, start=1)
    ]
    summary = _ask(
        "news_summary", {"headline": headline, "sources": texts}, Summary, 1500
    )
    # The headline is checked like any other sentence.
    shared = split_sentences(summary.shared)
    details = split_sentences(summary.details)
    if not shared:
        raise InvalidModelOutput("Summary without a central statement")
    texts_to_check = list(dict.fromkeys([summary.headline, *shared, *details]))
    sentences = [{"id": i, "text": s} for i, s in enumerate(texts_to_check, start=1)]
    checks = _ask(
        "news_verify", {"sentences": sentences, "sources": texts}, Verification, 2000
    ).checks
    by_id = {check.id: check for check in checks}
    facts, removed = [], []
    for number, sentence in enumerate(texts_to_check, start=1):
        check = by_id.get(number)
        if not check:
            removed.append(RemovedSentence(text=sentence, reason="not checked"))
            continue
        if check.issue != "none":
            removed.append(RemovedSentence(text=sentence, reason=check.issue))
            continue
        if check.contradicted_by:
            names = ", ".join(
                a.publisher for a in _pick(check.contradicted_by, articles)
            )
            removed.append(
                RemovedSentence(text=sentence, reason=f"contradicted by {names}")
            )
            continue
        # A figure must literally occur in a source, whatever the model says.
        support = [
            a
            for a in _pick(check.supported_by, articles)
            if _numbers(sentence) <= _numbers(f"{a.title} {a.text[:MAX_SOURCE_CHARS]}")
        ]
        if support:
            facts.append(
                Fact(
                    text=sentence,
                    sources=[a.publisher for a in support],
                    confirmed=len(support) >= 2,
                )
            )
        else:
            removed.append(
                RemovedSentence(text=sentence, reason="not supported by a source")
            )
    confirmed = {fact.text for fact in facts if fact.confirmed}
    if VAGUE_QUANTITY.search(summary.headline):
        confirmed.discard(summary.headline)
    # The central event is the headline or, if that says too much, the first shared sentence.
    title = next((t for t in (summary.headline, shared[0]) if t in confirmed), None)
    facts = [fact for fact in facts if fact.text != summary.headline]
    title = title.rstrip(".") if title else None
    return title, facts, removed


def cite(facts: list[Fact], articles: list[Article]) -> str:
    """Join the sentences and mark each one with the numbers of its sources."""
    number = {a.publisher: i for i, a in enumerate(articles, start=1)}
    return " ".join(
        fact.text + " " + "".join(f"[{number[name]}]" for name in fact.sources)
        for fact in facts
    )


# --- Pipeline ---


def _sources(articles: list[Article]) -> list[Source]:
    return [
        Source(source_name=a.publisher, url=a.url, published_at=a.published_at)
        for a in articles
    ]


def process_category(
    category: Category,
    articles: list[Article],
    subcategories: dict[str, str],
    tool: SearchTool,
    sources: Sources,
    start: datetime,
    end: datetime,
) -> tuple[list[NewsEvent], list[UnconfirmedEvent]]:
    events: list[NewsEvent] = []
    unconfirmed: list[UnconfirmedEvent] = []
    follow_ups = 0
    # sorted() is stable: the model's importance order is kept within each group.
    groups = sorted(group_events(articles), key=lambda g: len(independent(g[1])) < 2)
    for headline, members in groups:
        if len(events) >= MAX_EVENTS:
            break
        subcategory = Counter(subcategories[a.url] for a in members).most_common(1)[0][
            0
        ]
        reason = "Only one independent source"
        try:
            if len(independent(members)) < 2 and follow_ups < MAX_FOLLOW_UPS:
                follow_ups += 1
                members = find_second_source(
                    headline, members, tool, sources, start, end
                )
            used = independent(members)[:MAX_SOURCES_PER_EVENT]
            if len(used) >= 2:
                # Full texts also reveal copied agency reports, so check independence again.
                used = independent(with_full_text(used))
            if len(used) >= 2:
                title, facts, removed = write_checked_summary(headline, used)
                if title and facts:
                    # Lead with what is confirmed.
                    facts.sort(key=lambda fact: not fact.confirmed)
                    events.append(
                        NewsEvent(
                            category=category,
                            subcategory=subcategory,
                            headline=title,
                            summary=cite(facts, used),
                            facts=facts,
                            removed=removed,
                            sources=_sources(used),
                            published_at=max(a.published_at for a in used),
                        )
                    )
                    continue
                reason = "Central event not confirmed by two sources"
        except (InvalidModelOutput, SearchToolError, OpenAIError) as exc:
            logger.warning("Event skipped (%s)", type(exc).__name__)
            reason = "Check failed"
        unconfirmed.append(
            UnconfirmedEvent(
                category=category,
                subcategory=subcategory,
                headline=headline,
                reason=reason,
                sources=_sources(members),
            )
        )
    return events, unconfirmed


def scout_news(
    tool: SearchTool,
    categories: list[Category] | None = None,
    now: datetime | None = None,
) -> NewsReport:
    end = now or datetime.now(UTC)
    start = end - timedelta(hours=24)
    sources: Sources = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    taxonomy = load_taxonomy()
    if categories:
        taxonomy.categories = {c: taxonomy.categories[c] for c in categories}

    articles = collect(taxonomy, tool, sources, start, end)
    counts = Counter(a.publisher for a in articles)
    logger.info("%d articles: %s", len(articles), dict(counts.most_common()))
    report = NewsReport(window_start=start, window_end=end, events=[], unconfirmed=[])
    for category, subcategories in classify(articles, taxonomy).items():
        relevant = [a for a in articles if a.url in subcategories]
        if not relevant:
            logger.info("%s: no relevant articles", category)
            continue
        events, unconfirmed = process_category(
            category, relevant, subcategories, tool, sources, start, end
        )
        logger.info(
            "%s: %d relevant articles, %d confirmed events, %d unconfirmed",
            category, len(relevant), len(events), len(unconfirmed),
        )  # fmt: skip
        report.events += events
        report.unconfirmed += unconfirmed
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Collect the news of the last 24 hours."
    )
    parser.add_argument(
        "--categories", nargs="+", choices=list(load_taxonomy().categories)
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        report = scout_news(TavilySearchTool.from_environment(), args.categories)
    except (ValueError, SearchToolError, OpenAIError) as exc:
        raise SystemExit(
            f"News collection failed: {type(exc).__name__}: {exc}"
        ) from exc
    suffix = "_" + "_".join(args.categories) if args.categories else ""
    path = OUTPUT_DIR / f"{report.window_end.astimezone():%Y-%m-%d}{suffix}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    print(f"{len(report.events)} confirmed events saved to {path}")


if __name__ == "__main__":
    main()
