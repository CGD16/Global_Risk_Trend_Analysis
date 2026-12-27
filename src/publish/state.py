"""Keep the news history between server runs, encrypted in the branch "state".

Run with: uv run --env-file .env python -m src.publish.state load|save

The history contains the delivery logs with email addresses and the repository is public.
It is therefore encrypted with STATE_KEY, which the readers of the website do not know.
"""

import argparse
import io
import os
import re
import tarfile
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.publish.deploy import DeployError, derive_key, git, push_folder
from src.publish.site import NEWS_DIR, ROOT

BRANCH = "state"
FILE_NAME = "news.bin"
MIN_KEY = 32
HISTORY_FILE = re.compile(r"\d{4}-\d{2}-\d{2}(\.json|_ranking\.json|_graph\.json|_sent\.log)")


def key_from_environment() -> str:
    key = os.getenv("STATE_KEY", "").strip()
    if len(key) < MIN_KEY:
        raise DeployError(f"STATE_KEY needs at least {MIN_KEY} characters")
    return key


def pack(folder: Path, key: str) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path in sorted(folder.iterdir()):
            if HISTORY_FILE.fullmatch(path.name):
                archive.add(path, path.name)
    salt, iv = os.urandom(16), os.urandom(12)
    data = AESGCM(derive_key(key, salt)).encrypt(iv, buffer.getvalue(), None)
    return salt + iv + data


def unpack(data: bytes, key: str) -> dict[str, bytes]:
    try:
        content = AESGCM(derive_key(key, data[:16])).decrypt(
            data[16:28], data[28:], None
        )
    except (InvalidTag, ValueError):
        raise DeployError("The saved history does not fit STATE_KEY") from None
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as archive:
        return {
            member.name: archive.extractfile(member).read()
            for member in archive
            if member.isfile() and HISTORY_FILE.fullmatch(member.name)
        }


def download(key: str, remote: str) -> dict[str, bytes] | None:
    """Return the saved files, or None if nothing was saved yet."""
    if not git(ROOT, "ls-remote", "--heads", remote, f"refs/heads/{BRANCH}"):
        return None
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name, "state")
        git(
            Path(name), "clone", "--quiet", "--depth=1", f"--branch={BRANCH}",
            remote, str(folder),
        )  # fmt: skip
        return unpack((folder / FILE_NAME).read_bytes(), key)


def load(key: str, folder: Path = NEWS_DIR, remote: str = "") -> int:
    """Write the saved files to the folder; return their number."""
    files = download(key, remote or git(ROOT, "remote", "get-url", "origin"))
    if files is None:
        # Without the delivery log, a run could send an issue twice.
        raise DeployError("No saved history yet, run the command with save first")
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_bytes(content)
    return len(files)


def save(key: str, folder: Path = NEWS_DIR, remote: str = "") -> None:
    """Replace the saved history, but never by one that lacks saved days."""
    remote = remote or git(ROOT, "remote", "get-url", "origin")
    if missing := {
        name for name in download(key, remote) or {} if not (folder / name).exists()
    }:
        raise DeployError(f"{len(missing)} saved files are missing here, load first")
    with tempfile.TemporaryDirectory() as name:
        Path(name, FILE_NAME).write_bytes(pack(folder, key))
        push_folder(Path(name), BRANCH, remote, "Update state")


def main() -> None:
    parser = argparse.ArgumentParser(description="Load or save the news history.")
    parser.add_argument("action", choices=["load", "save"])
    args = parser.parse_args()
    try:
        key = key_from_environment()
        if args.action == "load":
            print(f"{load(key)} files loaded")
        else:
            save(key)
            print("History saved")
    except DeployError as exc:
        raise SystemExit(f"History not available: {exc}") from None


if __name__ == "__main__":
    main()
