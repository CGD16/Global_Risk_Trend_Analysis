"""Publish the website on GitHub Pages, encrypted with a password.

Run with: uv run --env-file .env python -m src.publish.deploy

GitHub Pages is public. Only encrypted pages leave this computer; the browser of the
reader decrypts them after the password was entered.
"""

import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from src.publish.imprint import FILE_NAME as IMPRINT
from src.publish.imprint import legal_links
from src.publish.privacy import FILE_NAME as PRIVACY
from src.publish.site import ROOT, SITE_DIR
from src.publish.subscribers import signup_form

BRANCH = "gh-pages"
TEMPLATE = Path(__file__).with_name("locked.html")
ITERATIONS = 600_000
MIN_PASSWORD = 16


class DeployError(Exception):
    """The website was not published."""


def password_from_environment() -> str | None:
    """Return None if no password is set, so that publishing stays optional."""
    password = os.getenv("SITE_PASSWORD", "").strip()
    if not password:
        return None
    # Anyone can download the encrypted pages and try passwords without a limit.
    if len(password) < MIN_PASSWORD:
        raise DeployError(f"SITE_PASSWORD needs at least {MIN_PASSWORD} characters")
    return password


def derive_key(password: str, salt: bytes) -> bytes:
    kdf = PBKDF2HMAC(hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    return kdf.derive(password.encode())


def lock(page: str, password: str) -> str:
    """Return a page that asks for the password and contains only encrypted content."""
    salt, iv = os.urandom(16), os.urandom(12)
    data = AESGCM(derive_key(password, salt)).encrypt(iv, page.encode(), None)
    locked = {
        name: base64.b64encode(value).decode()
        for name, value in (("salt", salt), ("iv", iv), ("data", data))
    }
    content = json.dumps(locked | {"iterations": ITERATIONS})
    page = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", content)
    page = page.replace("__SIGNUP__", signup_form())
    return page.replace("__IMPRINT__", f"<p>{legal_links()}</p>")


def git(folder: Path, *arguments: str) -> str:
    """Run git without the settings from .env and without asking for input."""
    environment = {
        name: os.environ[name]
        for name in ("PATH", "HOME", "SSH_AUTH_SOCK", "GH_TOKEN")
        if name in os.environ
    } | {"GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}
    try:
        result = subprocess.run(
            ["git", *arguments],
            check=False,
            cwd=folder,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeployError(f"git did not run: {type(exc).__name__}") from None
    if result.returncode:
        raise DeployError(f"git {arguments[0]} failed: {result.stderr.strip()[-400:]}")
    return result.stdout.strip()


def push_folder(folder: Path, branch: str, remote: str, message: str) -> None:
    """Replace the branch by one commit without history that holds only this folder."""
    git(folder, "init", "--quiet", f"--initial-branch={branch}")
    git(folder, "add", "--all")
    git(
        folder,
        *("-c", "user.name=Global Risk Trends"),
        *("-c", "user.email=website@global-risk-trends.invalid"),
        *("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"),
        *("commit", "--quiet", "--message", message),
        
    )
    git(folder, "push", "--quiet", "--force", remote, f"{branch}:{branch}")


def deploy(password: str, site_dir: Path = SITE_DIR, remote: str = "") -> int:
    """Replace the published website; return the number of pages."""
    pages = sorted(site_dir.glob("*.html"))
    if site_dir / "index.html" not in pages:
        raise DeployError("The website has not been built yet")
    remote = remote or git(ROOT, "remote", "get-url", "origin")
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        for page in pages:
            content = page.read_text(encoding="utf-8")
            if page.name not in (IMPRINT, PRIVACY):  # everyone must be able to read these
                content = lock(content, password)
            (folder / page.name).write_text(content, encoding="utf-8")
        (folder / ".nojekyll").touch()
        push_folder(folder, BRANCH, remote, "Update website")
    return len(pages)


def main() -> None:
    try:
        password = password_from_environment()
        if not password:
            raise DeployError("Missing in .env: SITE_PASSWORD")
        print(f"{deploy(password)} pages sent to GitHub Pages")
    except DeployError as exc:
        raise SystemExit(f"Upload failed: {exc}") from None


if __name__ == "__main__":
    main()
