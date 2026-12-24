import base64
import json
import re
import subprocess

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src import daily
from src.publish import deploy as module
from src.publish.deploy import DeployError, deploy, lock, password_from_environment

PASSWORD = "correct-horse-battery"
PAGE = "<html><body>Secret headline äöü ▲</body></html>"


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(module, "ITERATIONS", 10)


@pytest.fixture
def site(tmp_path):
    folder = tmp_path / "site"
    folder.mkdir()
    for name in ("index.html", "2026-12-23.html"):
        (folder / name).write_text(PAGE, encoding="utf-8")
    return folder


@pytest.fixture
def remote(tmp_path):
    path = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(path)], check=True)
    return path


def show(remote, *arguments):
    command = ["git", "--git-dir", str(remote), *arguments]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def unlock(page, password):
    found = re.search(r'id="locked">(.*?)</script>', page)
    locked = json.loads(found[1])
    salt, iv, data = (base64.b64decode(locked[key]) for key in ("salt", "iv", "data"))
    return AESGCM(module.derive_key(password, salt)).decrypt(iv, data, None).decode()


def test_page_opens_only_with_the_password():
    locked = lock(PAGE, PASSWORD)
    assert "Secret headline" not in locked and PASSWORD not in locked
    assert unlock(locked, PASSWORD) == PAGE
    with pytest.raises(InvalidTag):
        unlock(locked, "wrong-password-123")
    assert lock(PAGE, PASSWORD) != locked  # new salt and iv every time


def test_publishes_only_encrypted_pages_without_history(site, remote):
    (site / "notes.txt").write_text("private", encoding="utf-8")
    assert deploy(PASSWORD, site, str(remote)) == 2
    assert deploy(PASSWORD, site, str(remote)) == 2
    names = show(remote, "ls-tree", "--name-only", "gh-pages").split()
    assert names == [".nojekyll", "2026-12-23.html", "index.html"]
    assert show(remote, "rev-list", "--count", "gh-pages").strip() == "1"
    for name in names[1:]:
        content = show(remote, "show", f"gh-pages:{name}")
        assert "Secret headline" not in content
        assert unlock(content, PASSWORD) == PAGE


def test_nothing_is_published_without_a_website(tmp_path, remote):
    with pytest.raises(DeployError, match="not been built"):
        deploy(PASSWORD, tmp_path, str(remote))


def test_git_does_not_see_other_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("SMTP_PASSWORD", "mail-secret")
    seen = {}

    def run(command, **options):
        seen.update(options["env"])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module.subprocess, "run", run)
    module.git(tmp_path, "status")
    assert "SMTP_PASSWORD" not in seen


def test_password_is_optional_but_must_be_long(monkeypatch):
    monkeypatch.delenv("SITE_PASSWORD", raising=False)
    assert password_from_environment() is None
    monkeypatch.setenv("SITE_PASSWORD", "short")
    with pytest.raises(DeployError, match="at least 16"):
        password_from_environment()


def test_a_failed_upload_does_not_stop_the_daily_run(monkeypatch, caplog):
    def fail(*_):
        raise DeployError("no network")

    monkeypatch.setattr(daily, "password_from_environment", lambda: PASSWORD)
    monkeypatch.setattr(daily, "deploy", fail)
    daily.upload_site()
    assert "no network" in caplog.text
