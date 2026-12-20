"""Two explicitly selected local files as the workflow's inputs, read only, copied once.

The synthetic mode makes its own inputs. This mode takes exactly two paths a
person named on the command line (never from a trace) and hands the same
scheduler and the same checkers a private copy of each. The rules:

- the path text is checked before anything else, with no file system access:
  no remote share, device namespace, URL, drive-relative path, alternate
  data stream or reserved device name;
- the files are looked at only after the #295 replay says `notify`. Then each
  must be a plain regular file, reached without a link or junction, with one
  name, not empty, at most MAX_INPUT_BYTES and MAX_INPUT_LINES, of a type the
  workflow takes, and the two must be different files;
- the intake opens each file read only, checks it is still the file that was
  selected (same identity, size and modification time), copies its bytes into
  the run's sandbox and writes a manifest for the copy. The existing checkers
  then work on the copy exactly as they work on a synthetic export;
- after the review is verified, the recheck opens each original again and
  requires the same identity, size, time and SHA-256. Anything else withholds
  the result.

Nothing here writes outside the sandbox or changes an original.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from workflow_sandbox import MAX_FILE_BYTES, Sandbox, sha256
from workflow_scheduler import Context, WorkerFailed
from workflow_workers import REGISTRY, _manifest

MAX_INPUT_BYTES = MAX_FILE_BYTES
MAX_INPUT_LINES = 4000  # keeps the line diff well inside the trace's time budget
MAX_PATH_CHARS = 1024
OPEN_TRIES = 3
OPEN_PAUSE_S = 0.05

# Workflow -> (accepted file types, the artifact each side becomes, the copy's extension).
KINDS = {
    "revisions": ((".txt", ".md"), {"left": "rev-1", "right": "rev-2"}, "txt"),
    "exports": ((".csv",), {"left": "ledger", "right": "summary"}, "csv"),
}
ROLES = ("left", "right")

_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {f"{p}{n}" for p in ("COM", "LPT") for n in "123456789"}
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")
_DRIVE = re.compile(r"[A-Za-z]:")
_POSIX_DEVICES = ("/dev", "/proc", "/sys")
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class LocalInputError(ValueError):
    """A selected input was refused. The message is a role and a short code, never the path."""

    def __init__(self, role: str, code: str) -> None:
        super().__init__(f"{role}: {code}")
        self.role = role
        self.code = code


def check_path_text(role: str, text: object) -> str:
    """Refuse a path by its text alone. Touches nothing on disk."""
    if not isinstance(text, str) or not text or len(text) > MAX_PATH_CHARS:
        raise LocalInputError(role, "bad_path")
    if any(ord(c) < 32 for c in text):
        raise LocalInputError(role, "bad_path")
    if text.startswith(("\\\\", "//", "\\/", "/\\")):
        raise LocalInputError(role, "remote_or_device_path")  # UNC share, \\?\ or \\.\
    if _SCHEME.match(text):
        raise LocalInputError(role, "url")
    rest = text
    if _DRIVE.match(text):
        if len(text) == 2 or text[2] not in "\\/":
            raise LocalInputError(role, "drive_relative")
        rest = text[2:]
    if ":" in rest:
        raise LocalInputError(role, "alternate_stream")
    for part in re.split(r"[\\/]", rest):
        if part.split(".")[0].rstrip(" .").upper() in _RESERVED:
            raise LocalInputError(role, "device_name")
    posix = rest.replace("\\", "/")
    if any(posix == d or posix.startswith(d + "/") for d in _POSIX_DEVICES):
        raise LocalInputError(role, "device_path")
    return text


@dataclass(frozen=True, slots=True)
class Source:
    """One selected original. The path stays here; it never enters a summary."""

    role: str
    artifact: str
    ext: str
    path: str
    dev: int
    ino: int
    size: int
    mtime_ns: int

    def same(self, st: os.stat_result) -> bool:
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) == (self.dev, self.ino, self.size, self.mtime_ns)

    def __repr__(self) -> str:  # keep the path out of any accidental print
        return f"Source({self.role}, {self.artifact}, {self.size} bytes)"


def _is_link(st: os.stat_result) -> bool:
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def _select_one(role: str, text: str, workflow: str) -> Source:
    types, artifacts, _ = KINDS[workflow]
    check_path_text(role, text)
    absolute = Path(os.path.abspath(text))
    try:
        st = os.lstat(absolute)
    except FileNotFoundError:
        raise LocalInputError(role, "missing") from None
    except OSError:
        raise LocalInputError(role, "unreadable") from None
    if _is_link(st):
        raise LocalInputError(role, "link")
    try:
        real = Path(os.path.realpath(absolute, strict=True))
    except OSError:
        raise LocalInputError(role, "unreadable") from None
    if os.path.normcase(str(real)) != os.path.normcase(str(absolute)):
        raise LocalInputError(role, "redirected")  # a parent folder is a link or junction
    check_path_text(role, str(real))
    if not stat.S_ISREG(st.st_mode):
        raise LocalInputError(role, "not_a_regular_file")
    if real.suffix.lower() not in types:
        raise LocalInputError(role, "incompatible_type")
    if st.st_size == 0:
        raise LocalInputError(role, "empty")
    if st.st_size > MAX_INPUT_BYTES:
        raise LocalInputError(role, "too_large")
    if st.st_nlink != 1:
        raise LocalInputError(role, "hard_linked")
    return Source(
        role, artifacts[role], real.suffix.lower(), str(real), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns
    )


def select_pair(workflow: str, left: str, right: str) -> MappingProxyType:
    """Look at the two named files. Call only after the replay said notify."""
    if workflow not in KINDS:
        raise LocalInputError("workflow", "unknown")
    pair = {"left": _select_one("left", left, workflow), "right": _select_one("right", right, workflow)}
    a, b = pair["left"], pair["right"]
    if (a.dev, a.ino) == (b.dev, b.ino):
        raise LocalInputError("right", "same_file")
    if a.ext != b.ext:
        raise LocalInputError("right", "incompatible_type")
    return MappingProxyType(pair)


class LocalSandbox(Sandbox):
    """The run's sandbox, plus the selected originals the intake may read."""

    def __init__(self, sources: MappingProxyType) -> None:
        super().__init__()
        self.sources = sources


def _read_original(src: Source, ctx: Context) -> tuple[bytes, os.stat_result]:
    """Open read only, without following a link, and read at most the bound plus one byte."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    for attempt in range(OPEN_TRIES):
        try:
            fd = os.open(src.path, flags)
            break
        except PermissionError:
            # On Windows an app that holds the file open refuses the read for a while.
            if attempt == OPEN_TRIES - 1:
                raise WorkerFailed("locked") from None
            ctx.sleep(OPEN_PAUSE_S)
        except FileNotFoundError:
            raise WorkerFailed("source_missing") from None
        except OSError:
            raise WorkerFailed("source_unreadable") from None
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or (before.st_dev, before.st_ino) != (src.dev, src.ino):
            raise WorkerFailed("source_replaced")
        if not src.same(before):
            raise WorkerFailed("source_changed")
        chunks, size = [], 0
        while size <= MAX_INPUT_BYTES:
            chunk = os.read(fd, MAX_INPUT_BYTES + 1 - size)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) != src.size or not src.same(after):
        raise WorkerFailed("source_changed")
    return data, after


def intake_input(ctx: Context) -> dict[str, Any]:
    """Copy one selected original into the sandbox, with a manifest for the copy."""
    ctx.rendezvous()  # both intakes in flight together, as both watchers are in synthetic mode
    src: Source = ctx.sandbox.sources[ctx.params["role"]]
    data, _ = _read_original(src, ctx)
    if b"\x00" in data:
        raise WorkerFailed("binary")
    if data.count(b"\n") > MAX_INPUT_LINES:
        raise WorkerFailed("too_many_lines")
    ext = ctx.params["ext"]
    ctx.sandbox.write(f"{src.artifact}.{ext}", data)
    ctx.sandbox.write(f"{src.artifact}.json", _manifest(src.artifact, ctx.params["request"], ctx.params["scope"], data))
    return {"role": src.role, "artifact": src.artifact, "sha256": sha256(data), "bytes": len(data)}


def recheck_sources(ctx: Context) -> dict[str, Any]:
    """After the review: every original must still be the file, and the bytes, that were copied."""
    for role in ROLES:
        src: Source = ctx.sandbox.sources[role]
        try:
            st = os.lstat(src.path)
        except OSError:
            raise WorkerFailed("source_missing") from None
        if _is_link(st) or (st.st_dev, st.st_ino) != (src.dev, src.ino):
            raise WorkerFailed("source_replaced")
        data, _ = _read_original(src, ctx)
        if sha256(data) != ctx.inputs[f"intake-{src.artifact}"]["sha256"]:
            raise WorkerFailed("source_changed")
    return {"unchanged": True, "files": len(ROLES)}


# The local allowlist: the synthetic writers and watchers are replaced by the
# intake, and the recheck is added. Every checker is the synthetic mode's own.
LOCAL_REGISTRY = MappingProxyType(
    {
        **{k: v for k, v in REGISTRY.items() if k not in ("write_fixture", "watch_artifact")},
        "intake_input": intake_input,
        "recheck_sources": recheck_sources,
    }
)
