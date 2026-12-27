"""Daily run: collect, score, publish the website and send the newsletter.

Run with: uv run --env-file .env python -m src.daily [--send] [--send-at 05:00]

Without --send nothing is mailed. Steps that are already done today are not repeated.
"""

import argparse
import logging
import smtplib
import time
from datetime import date, datetime
from pathlib import Path

from openai import OpenAIError

from src.agents.eval_agent import rank
from src.agents.graph_agent import create_graph
from src.agents.news_agent import load_previous, scout_news
from src.publish.deploy import DeployError, deploy, password_from_environment
from src.publish.mailer import MailConfig, load_recipients, send_newsletter
from src.publish.render import selected
from src.publish.site import NEWS_DIR, SITE_DIR, build_site
from src.publish.subscribers import SubscriberError, with_subscribers
from src.schemas.ranking import Ranking
from src.tools.search import SearchToolError
from src.tools.tavily import TavilySearchTool

logger = logging.getLogger(__name__)


def create_ranking(folder: Path, day: str) -> Ranking:
    path = folder / f"{day}_ranking.json"
    if path.exists():
        logger.info("Using the existing briefing of %s", day)
        return Ranking.model_validate_json(path.read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    report = scout_news(
        TavilySearchTool.from_environment(),
        previous=load_previous(folder, date.fromisoformat(day)),
    )
    (folder / f"{day}.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    ranking = rank(report)
    path.write_text(ranking.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return ranking


def seconds_until(clock: str, now: datetime) -> float:
    """Return the seconds until HH:MM today, or 0 if that time has passed."""
    hour, minute = map(int, clock.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return max(0.0, (target - now).total_seconds())


def upload_site() -> None:
    """Publish the encrypted website if configured; a failure never stops the newsletter."""
    try:
        if password := password_from_environment():
            logger.info("Website: %d pages published", deploy(password))
    except DeployError as exc:
        logger.error("Website not published: %s", exc)


def update_graph(day: date) -> None:
    """Connect the stories and publish the website again; a failure only affects the graph."""
    try:
        if not create_graph(NEWS_DIR, day):
            return
        build_site()
    except (ValueError, OpenAIError, OSError) as exc:
        logger.error("Knowledge graph not updated: %s", type(exc).__name__)
        return
    upload_site()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create and send the daily briefing.")
    parser.add_argument(
        "--send", action="store_true", help="send the newsletter by email"
    )
    parser.add_argument(
        "--send-at", metavar="HH:MM", help="wait until this time before sending"
    )
    parser.add_argument(
        "--graph",
        choices=["after", "skip", "only"],
        default="after",
        help="create the knowledge graph after everything else, not at all, or only that",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    today = datetime.now().date()
    if args.graph == "only":
        update_graph(today)
        return
    try:
        # Find missing mail settings before the long run, not after it.
        mail = (MailConfig.from_environment(), load_recipients()) if args.send else None
        ranking = create_ranking(NEWS_DIR, today.isoformat())
        build_site()
        logger.info("Website updated: %s", SITE_DIR / "index.html")
        upload_site()
        if not mail:
            if args.graph == "after":
                update_graph(today)
            return
        if not selected(ranking):
            raise SystemExit("No confirmed story today, nothing was sent.")
        if args.send_at:
            time.sleep(seconds_until(args.send_at, datetime.now()))
        config, recipients = mail
        try:
            recipients = load_recipients()  # members may have joined or left meanwhile
        except ValueError as exc:
            logger.warning("Using the earlier recipients: %s", exc)
        incomplete = False
        try:
            recipients = with_subscribers(recipients)
        except SubscriberError as exc:
            # The others still get their issue; the run is marked as failed at the end.
            logger.error("Sending to recipients.txt only: %s", exc)
            incomplete = True
        sent, failed = send_newsletter(
            ranking,
            today,
            recipients,
            config,
            NEWS_DIR / f"{today.isoformat()}_sent.log",
        )
    except (
        ValueError,
        SearchToolError,
        OpenAIError,
        smtplib.SMTPException,
        OSError,
    ) as exc:
        # SMTP errors can quote addresses or server replies, so only their type is shown.
        detail = exc if isinstance(exc, ValueError | SearchToolError) else ""
        raise SystemExit(f"Daily run failed: {type(exc).__name__} {detail}") from None
    logger.info("Newsletter: %d sent, %d failed", sent, failed)
    if args.graph == "after":
        update_graph(today)
    if failed or incomplete:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
