"""Send the latest issue to new members, so they do not have to wait until 5:00.

Run with: uv run --env-file .env python -m src.publish.welcome [--settle 60]

A member is new if the address is in recipients.txt or on the
Brevo list, but in none of the delivery logs.
"""

import argparse
import smtplib
import time
from pathlib import Path

from src.publish.mailer import (
    RECIPIENTS_PATH,
    MailConfig,
    load_recipients,
    send_newsletter,
)
from src.publish.site import NEWS_DIR, load_rankings
from src.publish.subscribers import with_subscribers


def new_members(
    recipients: list[tuple[str, str]], folder: Path
) -> list[tuple[str, str]]:
    known = {
        address.lower()
        for log in folder.glob("*_sent.log")
        for address in log.read_text(encoding="utf-8").splitlines()
    }
    return [
        (name, address) for name, address in recipients if address.lower() not in known
    ]


def wait_until_saved(path: Path, seconds: float) -> None:
    """Return once the file was left alone, so no half-typed address is used."""
    while path.exists() and (age := time.time() - path.stat().st_mtime) < seconds:
        time.sleep(max(0.1, min(seconds, seconds - age)))


def welcome(folder: Path = NEWS_DIR) -> tuple[int, int]:
    """Send the newest issue to all new members; return (sent, failed)."""
    members = new_members(with_subscribers(load_recipients()), folder)
    rankings = load_rankings(folder)
    if not members or not rankings:
        return 0, 0
    day, ranking = rankings[0]
    log = folder / f"{day.isoformat()}_sent.log"
    return send_newsletter(ranking, day, members, MailConfig.from_environment(), log)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Send the latest issue to new members."
    )
    parser.add_argument(
        "--settle", type=float, default=0, metavar="SECONDS",
        help="wait until recipients.txt was not changed for this time",
    )  # fmt: skip
    args = parser.parse_args()
    wait_until_saved(RECIPIENTS_PATH, args.settle)
    try:
        sent, failed = welcome()
    except (ValueError, smtplib.SMTPException, OSError) as exc:
        # SMTP errors can quote addresses or server replies, so only their type is shown.
        detail = exc if isinstance(exc, ValueError) else ""
        raise SystemExit(
            f"Welcome email failed: {type(exc).__name__} {detail}"
        ) from None
    print(f"New members: {sent} sent, {failed} failed")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
