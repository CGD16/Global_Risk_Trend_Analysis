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
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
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
MAX_SEARCHES = 32  # paid searches per run, shared by all steps
MIN_EVENTS = 3  # below this, a category is searched more broadly
FULL_TEXT_CHARS = 1200  # shorter texts are only teasers
MAX_EVENTS = 8  # confirmed events per category
BATCH_SIZE = 25
MAX_ARTICLES_PER_CATEGORY = 80
MAX_SOURCES_PER_EVENT = 5
MAX_CANDIDATES = 10  # loaded articles compared with one event
MAX_FOLLOW_UPS = 5  # open events of the previous day compared per category
MAX_SOURCE_CHARS = 4000

# Opinion and paid content are kept apart from news; videos have no usable text.
NOT_NEWS = re.compile(
    r"/(opinions?|commentisfree|kommentare?|meinung|sponsored|advertorial|paid|partner-content|expert-insights|videos?|podcasts?)\b",
    re.IGNORECASE,
)

# Readers must be able to read the sources, so only English and German editions are used:
# no fr.example.org, example.org/es/..., wto.org/french/... or ecb.europa.eu/....it.html.
LANGUAGE_CODES = "ar|bg|bn|cs|da|el|es|et|fa|fi|fr|ga|hr|hu|it|ja|ko|lt|lv|mg|mt|nl|pl|pt|ro|ru|sk|sl|sr|sv|sw|tr|ur|zh"
OTHER_LANGUAGE = re.compile(
    rf"^(?:{LANGUAGE_CODES})\.|/(?:{LANGUAGE_CODES}|french|spanish)/|\.(?:{LANGUAGE_CODES})\.html$",
    re.IGNORECASE,
)

# "Dozens" cannot be checked against a figure, so it must not appear in a headline.
VAGUE_QUANTITY = re.compile(
    r"\b(dozens|scores|hundreds|thousands|millions)\b", re.IGNORECASE
)

# Broad terms for categories that have too few confirmed events after the precise search.
BROAD_SEARCH: dict[Category, str] = {
    "Economic": "global economy news",
    "Environmental": "climate disaster news",
    "Geopolitical": "geopolitics breaking",
    "Societal": "society trends",
    "Technological": "AI tech news",
}

Sources = dict[str, dict]
Group = tuple[str, list[Article]]
ONE_SOURCE = "Only one independent source"


@dataclass
class Run:
    """State shared by all steps of one run."""

    tool: SearchTool
    sources: Sources
    start: datetime
    end: datetime
    articles: list[Article]
    searches_left: int
    used: set[str] = field(default_factory=set)  # URLs that already belong to an event
    open_events: list[UnconfirmedEvent] = field(default_factory=list)  # previous day

    def search(self, query: str, sources: Sources | None = None) -> list[Article]:
        if self.searches_left <= 0:
            return []
        self.searches_left -= 1
        found = _search(self.tool, query, sources or self.sources, self.start, self.end)
        known = {a.url.split("?")[0] for a in self.articles}
        self.articles += [a for a in found if a.url.split("?")[0] not in known]
        return found


# --- Rules that must not depend on the model ---


def publisher_of(url: str, sources: Sources) -> str | None:
    """Return the trusted publisher of a URL, or None if it is not an article we accept."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if len(parts.path.strip("/")) < 8 or NOT_NEWS.search(parts.path):
        return None  # also drops home pages
    if OTHER_LANGUAGE.search(host + parts.path):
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
        (
            lambda url=url, name=name: [
                a
                for a in _recent(fetch_feed(url, name), start, end)
                if not OTHER_LANGUAGE.search(a.url.split("//")[-1])
            ]
        )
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
        (PROMPT_DIR / f"{prompt}.md").read_text(encoding="utf-8").strip(),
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


def _names(text: str) -> set[str]:
    """Names and numbers are mostly spelled alike in English and German."""
    return {w for w in re.findall(r"\b(?:[A-Z]\w{2,}|\d{2,})\b", text)} - {
        "The", "And", "For", "After", "With", "From", "How", "Why", "What", "Die", "Der", "Das",
    }  # fmt: skip


def related(
    headline: str,
    known: list[Article],
    articles: list[Article],
    other_publishers: bool = True,
) -> list[Article]:
    """Return already loaded articles that share at least two names with the event."""
    names = _names(f"{headline} {known[0].title} {known[0].teaser}")
    urls = {a.url for a in known}
    publishers = {a.publisher for a in known} if other_publishers else set()
    scored = [
        (len(names & _names(f"{a.title} {a.teaser}")), a)
        for a in articles
        if a.url not in urls and a.publisher not in publishers
    ]
    scored = sorted((s for s in scored if s[0] >= 2), key=lambda s: s[0], reverse=True)
    return [a for _, a in scored[:MAX_CANDIDATES]]


def add_matches(
    headline: str, known: list[Article], candidates: list[Article]
) -> list[Article]:
    """Add the candidates that report the same event."""
    if not candidates:
        return known
    payload = {
        "event": {"headline": headline, "report": known[0].text[:800]},
        "articles": _listing(candidates),
    }
    return known + _pick(_ask("news_match", payload, Matches, 200).ids, candidates)


def already_published(headline: str, members: list[Article], run: Run) -> bool:
    """Check whether the event is part of the briefing already, also in another category."""
    if any(a.url in run.used for a in members):
        return True
    published = [a for a in run.articles if a.url in run.used]
    candidates = related(headline, members, published, other_publishers=False)
    return len(add_matches(headline, members, candidates)) > len(members)


def find_second_source(headline: str, known: list[Article], run: Run) -> list[Article]:
    """Search for the event itself and return all articles that report it."""
    urls = {a.url for a in known}
    found = [a for a in run.search(headline) if a.url not in urls]
    return add_matches(headline, known, found)


def load_previous(folder: Path, day: date) -> NewsReport | None:
    """Return the report of the day before, or None if there is none that can be read."""
    path = folder / f"{day - timedelta(days=1)}.json"
    try:
        return NewsReport.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning("Previous report not used (%s)", type(exc).__name__)
        return None


def open_events(previous: NewsReport | None, run: Run) -> list[UnconfirmedEvent]:
    """Return events of the previous day that only lacked a second source."""
    if not previous:
        return []
    earliest = run.start - timedelta(hours=24)
    return [
        event
        for event in previous.unconfirmed
        if event.reason == ONE_SOURCE
        and all(
            s.source_name in run.sources and earliest <= s.published_at <= run.end
            for s in event.sources
        )
    ]


def follow_up(category: Category, run: Run) -> list[tuple[UnconfirmedEvent, Group]]:
    """Compare open events of the previous day with the articles of today; needs no search."""
    result = []
    compared = 0
    for event in run.open_events:
        if event.category != category or compared >= MAX_FOLLOW_UPS:
            continue
        # The report keeps no article titles. The headline was written by the model, so it
        # must not pass as the title of a source.
        known = [
            Article(
                title="",
                url=s.url,
                publisher=s.source_name,
                published_at=s.published_at,
            )
            for s in event.sources
        ]
        candidates = [
            a
            for a in related(event.headline, known, run.articles)
            if a.url not in run.used
        ]
        if not candidates:
            continue
        compared += 1
        try:
            matches = add_matches(event.headline, known, candidates)[len(known) :]
        except (InvalidModelOutput, OpenAIError) as exc:
            logger.warning("Open event skipped (%s)", type(exc).__name__)
            continue
        # Without its text, the older article cannot prove anything.
        older = [a for a in with_full_text(known) if a.text] if matches else []
        if older:
            result.append((event, (event.headline, older + matches)))
    return result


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


def confirm(
    category: Category, subcategory: str, headline: str, members: list[Article]
) -> NewsEvent | str:
    """Return the fact-checked event, or the reason why it is not confirmed."""
    used = independent(members)[:MAX_SOURCES_PER_EVENT]
    if len(used) >= 2:
        # Full texts also reveal copied agency reports, so check independence again.
        used = independent(with_full_text(used))
    if len(used) < 2:
        return ONE_SOURCE
    title, facts, removed = write_checked_summary(headline, used)
    if not title or not facts:
        return "Central event not confirmed by two sources"
    facts.sort(key=lambda fact: not fact.confirmed)  # lead with what is confirmed
    return NewsEvent(
        category=category,
        subcategory=subcategory,
        headline=title,
        summary=cite(facts, used),
        facts=facts,
        removed=removed,
        sources=_sources(used),
        published_at=max(a.published_at for a in used),
    )


def process_category(
    category: Category,
    subcategories: dict[str, str],
    taxonomy: Taxonomy,
    run: Run,
    searches: int,
) -> tuple[list[NewsEvent], list[UnconfirmedEvent]]:
    """Confirm events; widen the search step by step while there are fewer than MIN_EVENTS."""
    events: list[NewsEvent] = []
    unconfirmed: list[UnconfirmedEvent] = []
    lowest = run.searches_left - searches  # leave the rest to the other categories

    def attempt(groups: list[Group], search: bool) -> list[Group]:
        """Return the groups that still have only one source."""
        single = []
        for headline, members in groups:
            if len(events) >= MAX_EVENTS:
                break
            try:
                if already_published(headline, members, run):
                    continue
                if len(independent(members)) < 2:
                    if search:
                        members = find_second_source(headline, members, run)
                    else:
                        candidates = related(headline, members, run.articles)
                        members = add_matches(headline, members, candidates)
                    if any(a.url in run.used for a in members):
                        continue
                names = Counter(
                    subcategories[a.url] for a in members if a.url in subcategories
                )
                subcategory = names.most_common(1)[0][0]
                result = confirm(category, subcategory, headline, members)
            except (InvalidModelOutput, SearchToolError, OpenAIError) as exc:
                logger.warning("Event skipped (%s)", type(exc).__name__)
                result = "Check failed"
            if isinstance(result, NewsEvent):
                events.append(result)
                run.used.update(a.url for a in members)
            elif result == ONE_SOURCE:
                single.append((headline, members))
            else:
                unconfirmed.append(_unconfirmed(headline, members, result))
        return single

    def _unconfirmed(
        headline: str, members: list[Article], reason: str
    ) -> UnconfirmedEvent:
        return UnconfirmedEvent(
            category=category,
            subcategory=next(
                subcategories[a.url] for a in members if a.url in subcategories
            ),
            headline=headline,
            reason=reason,
            sources=_sources(members),
        )

    def groups_of(articles: list[Article]) -> list[Group]:
        relevant = [
            a for a in articles if a.url in subcategories and a.url not in run.used
        ]
        # sorted() is stable: the model's importance order is kept within each group.
        return (
            sorted(group_events(relevant), key=lambda g: len(independent(g[1])) < 2)
            if relevant
            else []
        )

    # Step 1: precise. Compare with all loaded articles first, which costs no search.
    single = attempt(groups_of(run.articles), search=False)
    # Events that lacked a second source yesterday may have one today.
    for event, group in follow_up(category, run):
        subcategories |= {a.url: event.subcategory for a in group[1]}
        before = len(events)
        attempt([group], search=False)
        if len(events) > before:
            logger.info("%s: open event of the previous day confirmed", category)
    searched: list[Group] = []
    lookups = 0
    # The two most important open events are always looked up, more only if needed. Two
    # searches are kept for the broader steps.
    while single and run.searches_left > lowest + 2:
        if len(events) >= MIN_EVENTS and lookups >= 2:
            break
        lookups += 1
        searched += attempt([single.pop(0)], search=True)
    # Step 2: broad terms. Step 3: the same with regional and specialist media only.
    specialists = {n: c for n, c in run.sources.items() if c.get("specialist")}
    for step, sources in ((2, run.sources), (3, specialists)):
        if len(events) >= MIN_EVENTS or run.searches_left <= lowest or not sources:
            continue
        known = {a.url for a in run.articles}
        try:
            run.search(BROAD_SEARCH[category], sources)
            new = [a for a in run.articles if a.url not in known]
            subcategories |= classify(new, taxonomy)[category]
            single += attempt(groups_of(new), search=False)
        except (InvalidModelOutput, SearchToolError, OpenAIError) as exc:
            logger.warning("Step %d failed (%s)", step, type(exc).__name__)
            continue
        logger.info(
            "%s, step %d: %d new articles, %d confirmed events",
            category, step, len(new), len(events),
        )  # fmt: skip
    unconfirmed += [_unconfirmed(h, m, ONE_SOURCE) for h, m in searched + single]
    return events, [
        u for u in unconfirmed if not any(s.url in run.used for s in u.sources)
    ]


def count_coverage(classified: dict[Category, dict[str, str]]) -> dict[str, int]:
    """Count the relevant articles of every risk."""
    return dict(
        Counter(risk for risks in classified.values() for risk in risks.values())
    )


def scout_news(
    tool: SearchTool,
    categories: list[Category] | None = None,
    now: datetime | None = None,
    previous: NewsReport | None = None,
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
    first_searches = sum(
        -(-len(items) // RISKS_PER_SEARCH) for items in taxonomy.categories.values()
    )
    run = Run(tool, sources, start, end, articles, MAX_SEARCHES - first_searches)
    run.open_events = open_events(previous, run)
    classified = classify(articles, taxonomy)
    report.coverage = count_coverage(classified)
    report.publishers = dict(counts)
    for position, (category, subcategories) in enumerate(classified.items()):
        searches = run.searches_left // (len(classified) - position)
        relevant = len(subcategories)
        events, unconfirmed = process_category(
            category, subcategories, taxonomy, run, searches
        )
        logger.info(
            "%s: %d relevant articles, %d confirmed events, %d unconfirmed",
            category, relevant, len(events), len(unconfirmed),
        )  # fmt: skip
        if len(events) < MIN_EVENTS:
            logger.warning("%s: fewer than %d confirmed events", category, MIN_EVENTS)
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
        report = scout_news(
            TavilySearchTool.from_environment(),
            args.categories,
            previous=load_previous(OUTPUT_DIR, datetime.now().date()),
        )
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
