"""The legal notice (Impressum); it stays readable without the password."""

import logging
import os
from html import escape

FILE_NAME = "impressum.html"
SETTINGS = ("IMPRINT_NAME", "IMPRINT_STREET", "IMPRINT_CITY", "IMPRINT_EMAIL")

logger = logging.getLogger(__name__)


def imprint_from_environment() -> dict[str, str] | None:
    """Return the details, or None unless all are set: half an imprint is not published."""
    values = {name: os.getenv(name, "").strip() for name in SETTINGS}
    missing = [name for name, value in values.items() if not value]
    if missing and len(missing) < len(SETTINGS):
        logger.warning("No imprint, missing in .env: %s", ", ".join(missing))
    return None if missing else values


def imprint_link(site_url: str = "", style: str = "") -> str:
    """Return the link for a footer, or nothing without an imprint."""
    if not imprint_from_environment():
        return ""
    address = f"{site_url.rstrip('/')}/{FILE_NAME}" if site_url else FILE_NAME
    attribute = f' style="{style}"' if style else ""
    return f'<a href="{escape(address)}"{attribute}>Impressum</a>'


def imprint_content(details: dict[str, str]) -> str:
    name, street, city, email = (escape(details[key]) for key in SETTINGS)
    address = f"{name}<br>{street}<br>{city}"
    return f"""<h1>Impressum</h1>
<h2>Angaben gemäß § 5 DDG</h2><p>{address}</p>
<h2>Kontakt</h2><p>E-Mail: <a href="mailto:{email}">{email}</a></p>
<h2>Verantwortlich für den Inhalt gemäß § 18 Abs. 2 MStV</h2><p>{address}</p>
<h2>Hinweis</h2><p>Die Texte werden automatisch mit KI aus öffentlichen Nachrichtenquellen erstellt und können Fehler enthalten. Hinweise auf Fehler bitte an die genannte E-Mail-Adresse. Dies ist ein unabhängiges Projekt ohne Verbindung zum World Economic Forum.</p>"""
