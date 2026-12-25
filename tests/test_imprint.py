import subprocess
from datetime import date

import pytest

from src.publish import deploy, imprint, privacy, site
from src.publish.render import render_page, render_text
from src.schemas.ranking import Ranking
from tests.test_publish import ranking, story

DETAILS = {
    "IMPRINT_NAME": "Erika <Muster>",
    "IMPRINT_STREET": "Beispielweg 1",
    "IMPRINT_CITY": "12345 Musterstadt",
    "IMPRINT_EMAIL": "erika@example.org",
}


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ITERATIONS", 10)
    for name in DETAILS:
        monkeypatch.delenv(name, raising=False)
    news = tmp_path / "news"
    news.mkdir()
    content: Ranking = ranking(story("Secret story"))
    (news / "2026-12-23_ranking.json").write_text(content.model_dump_json())
    return news, tmp_path / "site", tmp_path / "remote.git"


def test_only_the_legal_pages_are_public(folders, monkeypatch):
    news, out, remote = folders
    for name, value in DETAILS.items():
        monkeypatch.setenv(name, value)
    site.build_site(news, out)
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    assert deploy.deploy("correct-horse-battery", out, str(remote)) == 5

    def published(name):
        command = ["git", "--git-dir", str(remote), "show", f"gh-pages:{name}"]
        return subprocess.run(
            command, check=True, capture_output=True, text=True
        ).stdout

    page = published("impressum.html")
    assert "Beispielweg 1" in page and "Erika &lt;Muster&gt;" in page
    policy = published("datenschutz.html")
    assert "Art. 15 DSGVO" in policy and "Erika &lt;Muster&gt;" in policy
    assert "erika@example.org" in policy
    for name in ("index.html", "2026-12-23.html", "search.html"):
        assert "Secret story" not in published(name)
        assert 'href="impressum.html"' in published(name)
        assert 'href="datenschutz.html"' in published(name)
        assert 'href="impressum.html"' in (out / name).read_text()
        assert 'href="datenschutz.html"' in (out / name).read_text()


def test_incomplete_details_are_not_published(folders, monkeypatch, caplog):
    news, out, _ = folders
    monkeypatch.setenv("IMPRINT_NAME", "Erika")
    site.build_site(news, out)
    assert not (out / "impressum.html").exists()
    assert not (out / "datenschutz.html").exists()
    assert "Impressum" not in (out / "index.html").read_text()
    assert "IMPRINT_STREET" in caplog.text and "Erika" not in caplog.text


def test_email_links_to_the_imprint(folders, monkeypatch):
    for name, value in DETAILS.items():
        monkeypatch.setenv(name, value)
    args = (ranking(story("Top")), date(2026, 12, 23), "")
    for file in (imprint.FILE_NAME, privacy.FILE_NAME):
        url = f"https://news.example/{file}"
        assert url in render_page(*args, email=True, site_url="https://news.example/")
        assert url in render_text(*args, "https://news.example/")
