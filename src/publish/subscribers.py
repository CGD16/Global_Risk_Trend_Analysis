"""Readers who signed up on the website; Brevo stores their addresses in a contact list.

The website is static and cannot save anything itself. Its sign-up field sends the address
to a form hosted by Brevo, and before each issue the current list is read through the
Brevo API.
"""

import os
import re
import time
from html import escape

import httpx

SETTINGS = ("SIGNUP_URL", "BREVO_API_KEY", "BREVO_LIST_ID")
API_URL = "https://api.brevo.com/v3/contacts/lists/{}/contacts"
PAGE_SIZE = 500  # maximum of the API
MAX_PAGES = 20
RETRY_AFTER = (5, 20)
ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
# Addresses come from strangers: one that cannot be sent must not stop the newsletter.
ADDRESS = re.compile(rf"{ATOM}(\.{ATOM})*@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


class SubscriberError(ValueError):
    """The list was not read; messages never contain addresses or the key."""


def signup_form() -> str:
    """Return the email field for the header, or nothing without a form at Brevo.

    Brevo answers in a new tab. EMAIL is the field of the Brevo form; email_address_check
    is its trap for bots and must stay empty.
    """
    url = os.getenv("SIGNUP_URL", "").strip()
    if not url.startswith("https://"):
        return ""
    return (
        f'<form class="signup" action="{escape(url)}" method="post" target="_blank" '
        'rel="noopener noreferrer">'
        '<input type="email" name="EMAIL" required autocomplete="email" '
        'placeholder="Your email address" '
        'aria-label="Email address for the daily newsletter">'
        '<input type="text" name="email_address_check" value="" hidden '
        'tabindex="-1" autocomplete="off" aria-hidden="true">'
        '<input type="hidden" name="locale" value="en">'
        '<button title="Get the newsletter by email every day">Subscribe</button></form>'
    )


def _get(url: str, key: str, offset: int) -> list[dict]:
    for wait in (*RETRY_AFTER, None):
        try:
            response = httpx.get(
                url,
                params={"limit": PAGE_SIZE, "offset": offset, "sort": "asc"},
                headers={"api-key": key},
                timeout=30,
            )
            status = response.status_code
            if status == 200:
                return response.json().get("contacts") or []
            reason = f"HTTP {status}"
            if status == 401:
                reason += ", check BREVO_API_KEY and the authorized IPs in Brevo"
            temporary = status == 429 or status >= 500
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            reason, temporary = type(exc).__name__, True
        if wait is None or not temporary:
            raise SubscriberError(f"Subscribers not loaded ({reason})")
        time.sleep(wait)
    raise AssertionError("unreachable")


def with_subscribers(recipients: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Add everyone on the Brevo list and leave out everyone who unsubscribed there."""
    key = os.getenv("BREVO_API_KEY", "").strip()
    list_id = os.getenv("BREVO_LIST_ID", "").strip()
    if not key and not list_id:
        return recipients
    if not key or not list_id.isdecimal():
        raise SubscriberError("BREVO_API_KEY and a numeric BREVO_LIST_ID are needed")
    people = {address.lower(): (name, address) for name, address in recipients}
    blocked = set()
    for page in range(MAX_PAGES):
        contacts = _get(API_URL.format(list_id), key, page * PAGE_SIZE)
        for contact in contacts:
            address = contact.get("email") or ""
            if contact.get("emailBlacklisted") or int(list_id) in (
                contact.get("listUnsubscribed") or []
            ):
                blocked.add(address.lower())
            elif ADDRESS.fullmatch(address):
                people.setdefault(address.lower(), ("", address))
        if len(contacts) < PAGE_SIZE:
            return [p for address, p in people.items() if address not in blocked]
    raise SubscriberError("Subscribers not loaded (list is too long)")
