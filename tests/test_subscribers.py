import sys

import httpx
import pytest

from src import daily, server
from src.publish import subscribers
from src.publish.deploy import lock
from src.publish.site import render_index
from src.publish.subscribers import SubscriberError, with_subscribers
from tests.test_publish import ranking, story

FORM = "https://forms.example/serve/abc?a=1&b=2"
FILE = [("Anna", "anna@example.org"), ("Ben", "ben@example.org")]


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv("SIGNUP_URL", FORM)
    monkeypatch.setenv("BREVO_API_KEY", "secret-key")
    monkeypatch.setenv("BREVO_LIST_ID", "7")
    monkeypatch.setattr(subscribers.time, "sleep", lambda _: None)


@pytest.fixture
def api(monkeypatch):
    """Answer with the given responses, one after the other."""
    answers, calls = [], []

    def get(url, **options):
        calls.append((url, options))
        return answers.pop(0)

    monkeypatch.setattr(subscribers.httpx, "get", get)
    return answers, calls


def contacts(*items):
    return httpx.Response(200, json={"contacts": list(items), "count": len(items)})


def contact(email, blocked=False, **more):
    return {"email": email, "emailBlacklisted": blocked, "attributes": {}} | more


def test_field_is_in_the_header_and_on_the_password_page(monkeypatch):
    action = 'action="https://forms.example/serve/abc?a=1&amp;b=2" method="post"'
    header = render_index([]).split("</header>")[0]
    assert action in header
    assert 'type="email" name="EMAIL" required' in header
    page = lock("page", "password")
    assert action in page.split("</header>")[0]
    # The password must never be sent with the sign-up form, which comes first.
    assert '$("unlock").addEventListener' in page and '<form id="unlock">' in page
    for value in ("", "javascript:alert(1)"):
        monkeypatch.setenv("SIGNUP_URL", value)
        assert 'class="signup"' not in render_index([])
        page = lock("page", "password")
        assert 'class="signup"' not in page and "__SIGNUP__" not in page


def test_list_is_merged_without_duplicates_and_blocked_contacts(api):
    answers, calls = api
    answers.append(
        contacts(
            contact("ANNA@example.org"),
            contact("ben@example.org", blocked=True),
            contact("cleo@example.org"),
            contact("dan@example.org", listUnsubscribed=[7]),
            contact("evil@example.org\nBcc: x@example.org"),
            contact("ünal@example.org"),
        )
    )
    assert with_subscribers(FILE) == [FILE[0], ("", "cleo@example.org")]
    assert calls[0][0].endswith("/lists/7/contacts")
    assert calls[0][1]["headers"] == {"api-key": "secret-key"}


def test_all_pages_are_read(api, monkeypatch):
    monkeypatch.setattr(subscribers, "PAGE_SIZE", 1)
    answers, calls = api
    answers += [contacts(contact("a@example.org")), contacts()]
    assert with_subscribers([]) == [("", "a@example.org")]
    assert [c[1]["params"]["offset"] for c in calls] == [0, 1]


def test_only_temporary_errors_are_repeated(api):
    answers, calls = api
    answers += [httpx.Response(503), contacts(contact("a@example.org"))]
    assert with_subscribers([]) == [("", "a@example.org")]
    answers.append(httpx.Response(401))
    with pytest.raises(SubscriberError, match="401") as error:
        with_subscribers([])
    assert "secret-key" not in str(error.value)
    assert len(calls) == 3


def test_without_settings_nothing_is_requested(api, monkeypatch):
    monkeypatch.delenv("BREVO_API_KEY")
    with pytest.raises(SubscriberError, match="needed"):
        with_subscribers(FILE)
    monkeypatch.delenv("BREVO_LIST_ID")
    assert with_subscribers(FILE) == FILE
    assert api[1] == []


@pytest.mark.parametrize("works", [True, False])
def test_daily_run_sends_to_subscribers(api, monkeypatch, tmp_path, works):
    api[0].append(contacts(contact("cleo@example.org")) if works else httpx.Response(401))
    sent = []
    monkeypatch.setattr(sys, "argv", ["daily", "--send"])
    monkeypatch.setattr(daily.MailConfig, "from_environment", lambda: None)
    monkeypatch.setattr(daily, "load_recipients", lambda: FILE)
    monkeypatch.setattr(daily, "create_ranking", lambda *_: ranking(story("Top")))
    monkeypatch.setattr(daily, "build_site", lambda: None)
    monkeypatch.setattr(daily, "upload_site", lambda: None)
    monkeypatch.setattr(
        daily, "send_newsletter", lambda r, d, people, *_: sent.extend(people) or (1, 0)
    )
    if works:
        daily.main()
        assert sent == [*FILE, ("", "cleo@example.org")]
    else:
        with pytest.raises(SystemExit):  # visible as a failed run
            daily.main()
        assert sent == FILE


def test_setup_refuses_a_button_without_a_list(monkeypatch):
    for name in server.SECRETS:
        monkeypatch.setenv(name, "x")
    monkeypatch.delenv("BREVO_LIST_ID")
    monkeypatch.setattr(server, "gh", lambda *_, **__: pytest.fail("stored something"))
    with pytest.raises(server.ServerError, match="all or none"):
        server.setup()
