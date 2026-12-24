import importlib
import subprocess

import pytest

from src import server
from src.llm import client
from src.publish import deploy, state
from src.publish.deploy import DeployError

KEY = "k" * 40


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(deploy, "ITERATIONS", 10)


@pytest.fixture
def remote(tmp_path):
    path = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(path)], check=True)
    return str(path)


@pytest.fixture
def news(tmp_path):
    folder = tmp_path / "news"
    folder.mkdir()
    (folder / "2026-12-23.json").write_text("{}")
    (folder / "2026-12-23_sent.log").write_text("anna@example.org\n")
    (folder / "2026-12-23_Economic.json").write_text("partial run")
    return folder


def test_history_survives_a_new_computer_and_is_encrypted(news, remote, tmp_path):
    assert b"anna@example.org" not in state.pack(news, KEY)
    state.save(KEY, news, remote)
    target = tmp_path / "server"
    assert state.load(KEY, target, remote) == 2
    assert (target / "2026-12-23_sent.log").read_text() == "anna@example.org\n"
    with pytest.raises(DeployError, match="does not fit"):
        state.load("x" * 40, target, remote)


def test_missing_history_stops_the_run(tmp_path, remote):
    with pytest.raises(DeployError, match="No saved history"):
        state.load(KEY, tmp_path / "server", remote)


def test_older_copy_cannot_replace_the_history(news, remote, tmp_path):
    state.save(KEY, news, remote)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(DeployError, match="2 saved files are missing"):
        state.save(KEY, empty, remote)


def test_state_key_must_be_long(monkeypatch):
    monkeypatch.setenv("STATE_KEY", "short")
    with pytest.raises(DeployError, match="at least 32"):
        state.key_from_environment()


@pytest.fixture
def gh_calls(monkeypatch, tmp_path):
    calls = []

    def run(command, **options):
        calls.append((command, options["input"]))
        return subprocess.CompletedProcess(command, 0, "", "")

    recipients = tmp_path / "recipients.txt"
    recipients.write_text("Anna <anna@example.org>\n")
    monkeypatch.setattr(server.subprocess, "run", run)
    monkeypatch.setattr(server, "RECIPIENTS_PATH", recipients)
    monkeypatch.setattr(server, "load_recipients", lambda: [("Anna", "a@example.org")])
    return calls


def test_setup_passes_values_only_by_stdin(gh_calls, monkeypatch):
    for name in server.SECRETS:
        monkeypatch.setenv(name, f"value-of-{name}")
    assert server.setup() == 1
    assert len(gh_calls) == len(server.SECRETS) + 1
    for command, value in gh_calls:
        assert value and value not in " ".join(command)


def test_setup_stores_nothing_if_a_setting_is_missing(gh_calls, monkeypatch):
    for name in server.SECRETS:
        monkeypatch.setenv(name, "x")
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(server.ServerError, match="GEMINI_API_KEY"):
        server.setup()
    assert gh_calls == []


@pytest.fixture
def reload_client(monkeypatch):
    yield lambda: importlib.reload(client)
    monkeypatch.undo()
    importlib.reload(client)


def test_gemini_is_used_only_if_chosen(reload_client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert "google" not in reload_client().BASE_URL
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_MODEL", "")  # an unset variable on GitHub is empty
    gemini = reload_client()
    assert "googleapis.com" in gemini.BASE_URL
    assert gemini.MODEL.startswith("gemini-")
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ValueError, match="GEMINI_API_KEY is missing"):
        gemini.get_client()


def test_requests_are_spread_over_the_minute(monkeypatch):
    clock, waits = [100.0], []
    monkeypatch.setattr(client, "SECONDS_PER_REQUEST", 6.0)
    monkeypatch.setattr(client, "_next_request", 0.0)
    monkeypatch.setattr(client.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(client.time, "sleep", waits.append)
    client._wait_for_turn()
    client._wait_for_turn()
    assert waits == [6.0]
