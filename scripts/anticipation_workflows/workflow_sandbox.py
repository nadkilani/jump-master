"""The only place a worker may read or write: one fresh, disposable directory.

Workers name files, they never hold paths. A name is a short lowercase word
with one of a few extensions, checked against a pattern before it is joined to
the root, so a name cannot climb out, point at a device or name a drive. The
directory is created empty for one run and removed afterwards, and nothing
inside it ever leaves in the summary except hashes, sizes and counts.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

NAME = re.compile(r"[a-z][a-z0-9-]{0,40}\.(csv|json|md|txt)")
MAX_FILE_BYTES = 256 * 1024


class SandboxError(ValueError):
    """A worker asked for something outside its directory or its limits."""


class Sandbox:
    def __init__(self) -> None:
        self._root = Path(tempfile.mkdtemp(prefix="jm-workflow-")).resolve()
        self._closed = False

    def __enter__(self) -> Sandbox:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def removed(self) -> bool:
        return self._closed and not self._root.exists()

    def close(self) -> None:
        self._closed = True
        shutil.rmtree(self._root, ignore_errors=True)

    def _path(self, name: str) -> Path:
        if self._closed:
            raise SandboxError("sandbox is closed")
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise SandboxError("not an allowed file name")
        path = self._root / name
        if path.is_symlink():
            raise SandboxError("links are not followed")
        return path

    def names(self) -> list[str]:
        return sorted(p.name for p in self._root.iterdir())

    def exists(self, name: str) -> bool:
        return self._path(name).is_file()

    def read(self, name: str) -> bytes:
        path = self._path(name)
        with path.open("rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise SandboxError("file too large")
        return data

    def write(self, name: str, data: bytes) -> None:
        """Write whole or not at all: a reader never sees half a file."""
        if len(data) > MAX_FILE_BYTES:
            raise SandboxError("file too large")
        path = self._path(name)
        tmp = self._root / (".part-" + name)
        with tmp.open("wb") as handle:
            handle.write(data)
        os.replace(tmp, path)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
