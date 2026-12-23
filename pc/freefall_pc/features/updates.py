"""Check for updates (issue 35): find, download and prove a newer Jump Master.

This module registers no hooks and does nothing in a task worker. The desktop
app runs it on its own, only when the person presses "Check for updates" or
"Install <version>", and once a day (there is no setting for that):

    runtime\\python.exe -I -B -m freefall_pc.features.updates check
    runtime\\python.exe -I -B -m freefall_pc.features.updates download --to DIR
    runtime\\python.exe -I -B -m freefall_pc.features.updates keys

Each prints one JSON object on stdout. The feed (this repository's GitHub
releases) and the trusted keys come from freefall.update, where they are
constants. Nothing here takes a feed, a key or a version from the command
line, a setting or the environment.

An update is offered only when the release's manifest is signed by a pinned
key, its version is strictly newer than VERSION, its Windows installer is
JumpMaster-Setup-x64.msi and no larger than MAX_INSTALLER_BYTES; a download
is kept only when its size and SHA-256 match the signed manifest. The app
hashes the file again just before it hands it to Windows Installer.
"""

from __future__ import annotations

import argparse
import json
import stat
import sys
from pathlib import Path

from freefall import update

VERSION = "0.5.33"  # this build; pc/VERSION and pc/features/Updates.cs say the same (pc/tests/test_updates.py)
PLATFORM = "windows-x64"
INSTALLER = "JumpMaster-Setup-x64.msi"
MAX_INSTALLER_BYTES = 1 << 30  # 1 GiB; a manifest asking for more is refused before anything is downloaded


def notes_url(version: str) -> str:
    """The release page, built from the pinned feed, never taken from an answer."""
    return f"https://github.com/{update.FEED_REPO}/releases/tag/v{version}"


def _error(text: str) -> dict:
    from freefall_pc.events import app_words  # the engine's messages say Freefall
    return {"status": "error", "current": VERSION, "error": app_words(text)}


def pinned_keys(feed: update.Feed | None = None) -> int:
    """How many update keys this build trusts. 0: updates are not set up."""
    return len(update.load_keys((feed or update.default_feed()).keys_file))


def check(feed: update.Feed | None = None) -> dict:
    """Ask the feed once. Status: not_set_up | up_to_date | available | no_build | error."""
    try:
        out = update.check(VERSION, PLATFORM, feed, max_bytes=MAX_INSTALLER_BYTES, name=INSTALLER)
    except update.UpdateError as exc:
        return _error(str(exc))
    status = out["status"]
    if status == "no_key":
        # Fail closed: no pinned key, so nothing was asked and nothing is offered.
        return {"status": "not_set_up", "current": VERSION}
    if status == "available":
        return {
            "status": "available",
            "current": VERSION,
            "version": out["version"],
            "notes_url": notes_url(out["version"]),
            "size": out["asset"]["size"],
        }
    return {k: out[k] for k in ("status", "version") if k in out} | {"current": VERSION}


def download(to_dir: str | Path, feed: update.Feed | None = None) -> dict:
    """Check again, then download the installer into `to_dir`, an empty folder the
    app made for this download. Keeps the file only when it matches the signed
    manifest. Status: downloaded | not_set_up | error."""
    folder = Path(to_dir)
    try:
        if (not folder.is_absolute() or not folder.is_dir() or folder.is_symlink()
                or getattr(folder.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or any(folder.iterdir())):
            return _error("The download folder is not an empty folder of its own, so nothing was downloaded.")
    except OSError:
        return _error("The download folder could not be read, so nothing was downloaded.")
    try:
        if pinned_keys(feed) == 0:
            return {"status": "not_set_up", "current": VERSION}
        out = update.download(VERSION, folder, PLATFORM, feed, max_bytes=MAX_INSTALLER_BYTES, name=INSTALLER)
    except update.UpdateError as exc:
        return _error(str(exc))
    path = Path(out["path"])
    if out["asset"]["name"] != INSTALLER or path.parent != folder:
        try:
            path.unlink()
        except OSError:
            pass
        return _error("The download is not where it was asked to go, so it was refused.")
    return {
        "status": "downloaded",
        "current": VERSION,
        "version": out["version"],
        "path": str(path),
        "size": out["asset"]["size"],
        "sha256": out["asset"]["sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="freefall_pc.features.updates")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("keys")
    d = sub.add_parser("download")
    d.add_argument("--to", required=True)
    a = p.parse_args(argv)
    if a.cmd == "keys":
        try:
            out = {"status": "keys", "keys": pinned_keys(), "current": VERSION}
        except update.UpdateError as exc:
            out = _error(str(exc))
    elif a.cmd == "check":
        out = check()
    else:
        out = download(a.to)
    sys.stdout.write(json.dumps(out, sort_keys=True, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 1 if out["status"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main())
