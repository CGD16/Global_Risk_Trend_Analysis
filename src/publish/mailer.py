"""Send the newsletter by SMTP, one separate message per recipient."""

import fcntl
import logging
import os
import smtplib
import ssl
import time
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from pathlib import Path

from src.publish.render import BRAND, render_page, render_text, selected
from src.schemas.ranking import Ranking

ROOT = Path(__file__).resolve().parents[2]
RECIPIENTS_PATH = ROOT / "recipients.txt"
RETRY_AFTER = (30, 60, 120, 240)  # seconds to wait if the mail server is not reachable

logger = logging.getLogger(__name__)


class MailConfigError(ValueError):
    """The mail settings are incomplete; messages never contain credentials."""


@dataclass(frozen=True)
class MailConfig:
    host: str
    port: int
    user: str
    password: str
    site_url: str = ""
    sender: str = ""  # only needed if the login is not the sender address

    @property
    def from_address(self) -> str:
        return self.sender or self.user

    @classmethod
    def from_environment(cls) -> "MailConfig":
        values = {
            k: os.getenv(k, "").strip()
            for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
        }
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise MailConfigError(f"Missing in .env: {', '.join(missing)}")
        try:
            port = int(os.getenv("SMTP_PORT") or 465)
        except ValueError:
            raise MailConfigError("SMTP_PORT must be a number") from None
        return cls(
            values["SMTP_HOST"],
            port,
            values["SMTP_USER"],
            values["SMTP_PASSWORD"],
            os.getenv("SITE_URL", "").strip(),
            os.getenv("SMTP_FROM", "").strip(),
        )


def load_recipients(path: Path = RECIPIENTS_PATH) -> list[tuple[str, str]]:
    """Read lines such as "Anna <anna@example.org>" or "anna@example.org"."""
    if not path.exists():
        raise MailConfigError(f"{path.name} does not exist")
    recipients: dict[str, tuple[str, str]] = {}
    for number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = line.split("#")[0].strip()
        if not line:
            continue
        name, address = parseaddr(line)
        if address.count("@") != 1 or "." not in address.split("@")[1]:
            raise MailConfigError(f"{path.name}, line {number}: not an email address")
        recipients.setdefault(address.lower(), (name, address))
    if not recipients:
        raise MailConfigError(f"{path.name} is empty")
    return list(recipients.values())


def build_message(
    ranking: Ranking, day: date, name: str, address: str, config: MailConfig
) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = f"{selected(ranking)[0].headline} | {BRAND}"
    message["From"] = formataddr((BRAND, config.from_address))
    message["To"] = formataddr((name, address))
    message["Message-ID"] = make_msgid(domain=config.from_address.split("@")[-1])
    message["List-Unsubscribe"] = f"<mailto:{config.from_address}?subject=unsubscribe>"
    message.set_content(render_text(ranking, day, name, config.site_url))
    message.add_alternative(
        render_page(ranking, day, name, email=True, site_url=config.site_url),
        subtype="html",
    )
    return message


def _connect(config: MailConfig) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if config.port == 465:
        return smtplib.SMTP_SSL(config.host, config.port, timeout=30, context=context)
    server = smtplib.SMTP(config.host, config.port, timeout=30)
    server.starttls(context=context)  # never send the password unencrypted
    return server


def _log_in(config: MailConfig) -> smtplib.SMTP:
    """Connect and log in; repeat after network problems, but not after a refused login."""
    for wait in (*RETRY_AFTER, None):
        server = None
        try:
            server = _connect(config)
            server.login(config.user, config.password)
            return server
        except OSError as exc:  # includes all SMTP errors
            if server:
                server.close()
            refused = isinstance(exc, smtplib.SMTPResponseException)
            if wait is None or (refused and exc.smtp_code >= 500):
                raise
            logger.warning(
                "Mail server not reachable (%s), next try in %d seconds",
                type(exc).__name__,
                wait,
            )
            time.sleep(wait)
    raise AssertionError("unreachable")


def send_newsletter(
    ranking: Ranking,
    day: date,
    recipients: list[tuple[str, str]],
    config: MailConfig,
    log_path: Path,
) -> tuple[int, int]:
    """Send to everyone not yet in the log; return (sent, failed)."""
    # The daily run and the welcome email must not send at the same time, or both could
    # miss the other's log entry and deliver twice.
    with log_path.with_name(".sending.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _send(ranking, day, recipients, config, log_path)


def _send(
    ranking: Ranking,
    day: date,
    recipients: list[tuple[str, str]],
    config: MailConfig,
    log_path: Path,
) -> tuple[int, int]:
    done = (
        set(log_path.read_text(encoding="utf-8").splitlines())
        if log_path.exists()
        else set()
    )
    sent = failed = 0
    with _log_in(config) as server:
        for name, address in recipients:
            if address in done:
                continue
            try:
                server.send_message(build_message(ranking, day, name, address, config))
            except smtplib.SMTPResponseException:
                failed += 1
                continue
            except smtplib.SMTPRecipientsRefused:
                failed += 1
                continue
            # Written after each message, so a restart does not send it twice.
            with log_path.open("a", encoding="utf-8") as log:
                log.write(address + "\n")
            sent += 1
    return sent, failed
