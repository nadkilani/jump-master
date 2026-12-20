"""Independent ground truth for a review. Imports nothing from freefall.

Revisions. A line is what a text editor shows: it ends at CRLF, LF or a lone CR, and nowhere
else. A leading byte order mark is not text. The report is accepted only if it reads as a patch
that turns the left file into the right one:

- every Before block is the left file's text at the line it names, and every After block is the
  right file's text at the line it names (attribution);
- the unchanged lines between sections match exactly, and applying every section in order gives
  the right file byte for byte (no missed change);
- the header counts the sections, and sections are separated by unchanged lines;
- no section shows lines that did not change, and lines that differ only in their endings are
  labelled "Line ending changed" (no false change).

Display formats. "desktop" is what the worker in #316 prints, and the default. A block shows
each line without its ending, one per row joined with LF, and every blank line as its own
"(blank)" row. A line that would read ambiguously is shown as a JSON string with non-ASCII
kept: the literal text "(blank)", a line that starts with a double quote, and a line whose last
character is whitespace (as in 4a159e7). One line whose ending alone changed is "Line N · Line ending changed"; a run of
two or more is "Lines X–Y · Line endings changed" with the exact first and last line, and every
line in the run must have a changed ending. "historical" is the earlier format, scored only
when asked for: a block is the lines' own text with internal endings kept and "(blank)" only for
a wholly blank block, and "Line N · Line ending changed" may cover any run.

How many more lines a report marks than the smallest possible edit is measured, not judged.

Exports. The totals per account are known when the case is built. The report must list exactly
those accounts and amounts, and the grand total.
"""

from __future__ import annotations

import json
import re

SAME = "Both documents have the same text."
_BEFORE = "Before · line "
_AFTER = "After · line "
_EOL_LABEL = re.compile(r"Line (\d+) · Line ending changed")
_EOL_ONE = re.compile(r"Line ([1-9]\d*) · Line ending changed")
_EOL_RUN = re.compile(r"Lines ([1-9]\d*)–([1-9]\d*) · Line endings changed")
FORMATS = ("desktop", "historical")
_HEADER = re.compile(r"(\d+) changed sections?\n\n")


class Verdict(Exception):
    """The report is wrong. The code says how, never with file content."""


def decode(data: bytes) -> str:
    text = data.decode("utf-8")
    return text[1:] if text.startswith("\ufeff") else text


def editor_lines(text: str) -> list[str]:
    lines, start, i = [], 0, 0
    while i < len(text):
        c = text[i]
        if c == "\r" and text[i + 1 : i + 2] == "\n":
            lines.append(text[start : i + 2])
            i += 2
            start = i
            continue
        if c in "\r\n":
            lines.append(text[start : i + 1])
            start = i + 1
        i += 1
    if start < len(text):
        lines.append(text[start:])
    return lines


def _bare(line: str) -> str:
    return line.rstrip("\r\n")


def _shown(lines: list[str]) -> str:
    return "".join(lines).rstrip("\r\n") or "(blank)"


def _desktop_row(line: str) -> str:
    if not line:
        return "(blank)"
    if line == "(blank)" or line[0] == '"' or line[-1].isspace():
        return json.dumps(line, ensure_ascii=False)
    return line


def _shown_desktop(lines: list[str]) -> str:
    return "\n".join(_desktop_row(_bare(line)) for line in lines)


def _min_changed(a: list[str], b: list[str]) -> int:
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return len(a) + len(b) - 2 * prev[-1]


def _labels(report: str, pos: int, fmt: str):
    """Each line-ending label at pos as (end, first line index, run lengths it may cover)."""
    if fmt == "historical":
        m = _EOL_LABEL.match(report, pos)
        if m:
            yield m.end(), int(m.group(1)) - 1, None
        return
    m = _EOL_ONE.match(report, pos)
    if m:
        yield m.end(), int(m.group(1)) - 1, 1
    m = _EOL_RUN.match(report, pos)
    if m and int(m.group(2)) > int(m.group(1)):
        yield m.end(), int(m.group(1)) - 1, int(m.group(2)) - int(m.group(1)) + 1


def check_revisions(report: str, left: bytes, right: bytes, fmt: str = "desktop") -> dict:
    """Return {"excess": n} for a correct report, or raise Verdict. fmt is one of FORMATS."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown review format {fmt!r}")
    show = _shown if fmt == "historical" else _shown_desktop
    old, new = editor_lines(decode(left)), editor_lines(decode(right))
    if old == new:
        if report != SAME:
            raise Verdict("false_change")
        return {"excess": 0}
    if report == SAME:
        raise Verdict("missed_change")
    head = _HEADER.match(report)
    if not head:
        raise Verdict("unreadable")
    count = int(head.group(1))
    if head.group(0) != f"{count} changed section{'s' if count != 1 else ''}\n\n":
        raise Verdict("unreadable")
    minimum = _min_changed(old, new)
    found: dict[str, int] = {}
    seen: set = set()

    def ends(pos: int) -> bool:
        return pos == len(report) or report.startswith("\n\n", pos)

    def nxt(pos: int) -> int:
        return pos if pos == len(report) else pos + 2

    def stretch(pi: int, pj: int, i: int, first: bool) -> int | None:
        """Where the right file is after the unchanged lines old[pi:i]; None if they differ.

        Sections are separated by at least one unchanged line, or they would be one section."""
        if i < pi or (i == pi and not first) or old[pi:i] != new[pj : pj + i - pi]:
            return None
        return pj + i - pi

    def blocks(pos: int, start: int, lines: list[str]):
        for k in range(1, len(lines) - start + 1):
            shown = show(lines[start : start + k])
            if report.startswith(shown, pos) and ends(pos + len(shown)):
                yield k, nxt(pos + len(shown))

    def walk(pos: int, pi: int, pj: int, groups: int, changed: int, flags: tuple) -> None:
        key = (pos, pi, pj, groups, changed, flags)
        if key in seen or groups > count or found.get("clean"):
            return
        seen.add(key)
        if pos == len(report):
            if groups == count and old[pi:] == new[pj:]:
                result = {"excess": changed - minimum, "flags": flags}
                if not flags:
                    found["clean"] = 1
                    found["result"] = result
                else:
                    found.setdefault("flagged", result)
            return
        for end, i, run in _labels(report, pos, fmt):
            j = stretch(pi, pj, i, groups == 0) if ends(end) else None
            if j is None:
                continue
            for k in range(1, min(len(old) - i, len(new) - j) + 1):
                a, b = old[i : i + k], new[j : j + k]
                if [_bare(x) for x in a] != [_bare(x) for x in b]:
                    break
                if run is None and a != b:
                    walk(nxt(end), i + k, j + k, groups + 1, changed + 2 * k, flags)
                elif k == run:
                    # A run names exact lines: each of them must have a changed ending.
                    flag = ("false_change",) if any(x == y for x, y in zip(a, b)) else ()
                    walk(nxt(end), i + k, j + k, groups + 1, changed + 2 * k, flags + flag)
        for marker, is_before in ((_BEFORE, True), (_AFTER, False)):
            m = re.compile(re.escape(marker) + r"(\d+)\n").match(report, pos)
            if not m:
                continue
            line = int(m.group(1)) - 1
            if is_before:
                j = stretch(pi, pj, line, groups == 0)
                if j is None:
                    continue
                for k, after_block in blocks(m.end(), line, old):
                    walk(after_block, line + k, j, groups + 1, changed + k, flags)  # deleted lines
                    a = re.compile(re.escape(_AFTER) + r"(\d+)\n").match(report, after_block)
                    if a and int(a.group(1)) - 1 == j:
                        for n, done in blocks(a.end(), j, new):
                            x, y = old[line : line + k], new[j : j + n]
                            flag = ()
                            if x == y:
                                flag = ("false_change",)
                            elif [_bare(v) for v in x] == [_bare(v) for v in y]:
                                flag = ("unlabelled_line_ending",)
                            walk(done, line + k, j + n, groups + 1, changed + k + n, flags + flag)
            else:
                i = pi + (line - pj)
                if line < pj or (line == pj and groups) or old[pi:i] != new[pj:line]:
                    continue
                for n, done in blocks(m.end(), line, new):
                    walk(done, i, line + n, groups + 1, changed + n, flags)  # inserted lines

    walk(head.end(), 0, 0, 0, 0, ())
    if "result" in found:
        return {"excess": found["result"]["excess"]}
    if "flagged" in found:
        raise Verdict(found["flagged"]["flags"][0])
    raise Verdict("not_a_patch")


def _cents(value: int) -> str:
    sign = "-" if value < 0 else ""
    units, cents = divmod(abs(value), 100)
    return f"{sign}{units:,}.{cents:02d}"


def check_exports(report: str, totals: dict) -> dict:
    lines = report.split("\n")
    if len(lines) < 2 or lines[0] != f"Totals match · {_cents(sum(totals.values()))}" or lines[1] != "":
        raise Verdict("wrong_total")
    shown = {}
    for line in lines[2:]:
        name, sep, amount = line.rpartition("    ")
        if not sep or name in shown:
            raise Verdict("unreadable")
        shown[name] = amount
    if set(shown) - set(totals):
        raise Verdict("extra_account")
    if set(totals) - set(shown):
        raise Verdict("missed_account")
    if any(shown[k] != _cents(v) for k, v in totals.items()):
        raise Verdict("wrong_amount")
    return {"excess": 0}
