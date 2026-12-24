"""Set up the daily run on GitHub Actions from this computer.

Run with: uv run --env-file .env python -m src.server setup|members [--settle 60]

setup stores the settings from .env and the recipients as encrypted GitHub secrets.
members updates only the recipients and lets the server welcome the new ones.
"""

import argparse
import os
import subprocess

from src.publish.imprint import SETTINGS
from src.publish.mailer import RECIPIENTS_PATH, load_recipients
from src.publish.site import ROOT
from src.publish.subscribers import SETTINGS as SIGNUP
from src.publish.welcome import wait_until_saved

WORKFLOW = "daily.yml"
SECRETS = (
    "GEMINI_API_KEY", "TAVILY_API_KEY", "SITE_PASSWORD", "STATE_KEY",
    "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "SITE_URL",
)  # fmt: skip
OPTIONAL = (*SETTINGS, *SIGNUP)  # legal notice, sign-up on the website


class ServerError(Exception):
    """GitHub could not be updated; messages never contain values."""


def gh(*arguments: str, value: str | None = None) -> None:
    """Run the GitHub tool; secret values are passed by stdin, never as arguments."""
    try:
        result = subprocess.run(
            ["gh", *arguments],
            check=False,
            cwd=ROOT,
            input=value or "",
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ServerError(f"gh did not run: {type(exc).__name__}") from None
    if result.returncode:
        raise ServerError(f"gh {' '.join(arguments[:3])} failed")


def upload_recipients() -> int:
    recipients = load_recipients()  # refuses a file with mistakes
    text = RECIPIENTS_PATH.read_text(encoding="utf-8")
    gh("secret", "set", "RECIPIENTS", value=text)
    return len(recipients)


def setup() -> int:
    values = {name: os.getenv(name, "").strip() for name in SECRETS}
    if missing := [name for name, value in values.items() if not value]:
        raise ServerError(f"Missing in .env: {', '.join(missing)}")
    values |= {name: value for name in OPTIONAL if (value := os.getenv(name, "").strip())}
    if 0 < len(set(SIGNUP) & set(values)) < len(SIGNUP):
        # A button without the list would collect readers who never get an email.
        raise ServerError(f"Set all or none of {', '.join(SIGNUP)}")
    for name, value in values.items():
        gh("secret", "set", name, value=value)
    return upload_recipients()


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up the run on GitHub Actions.")
    parser.add_argument("action", choices=["setup", "members"])
    parser.add_argument("--settle", type=float, default=0, metavar="SECONDS")
    args = parser.parse_args()
    try:
        if args.action == "setup":
            print(f"{len(SECRETS)} settings and {setup()} recipients stored")
        else:
            wait_until_saved(RECIPIENTS_PATH, args.settle)
            print(f"{upload_recipients()} recipients stored")
            gh("workflow", "run", WORKFLOW, "-f", "task=welcome")
    except (ServerError, ValueError) as exc:
        raise SystemExit(f"Server not updated: {exc}") from None


if __name__ == "__main__":
    main()
