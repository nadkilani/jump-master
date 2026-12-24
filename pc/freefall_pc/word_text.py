"""The words of a Word file (.docx), read without Office: its paragraphs and the cells of its tables, in order.

A .docx is a zip with XML in it, written by someone else: no more than LARGEST bytes are unpacked, a document type
(the way to entities that grow or read files) is refused, and nothing in it is followed or run.
"""
import posixpath
import re
import zipfile
from xml.parsers import expat

from freefall.redact import redact_document

LARGEST = 20_000_000
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
STRICT = "http://purl.oclc.org/ooxml/wordprocessingml/main"
# Deleted text, field codes and the second copy of a text box are not what the page shows.
SKIP = {"del", "moveFrom", "instrText", "delText", "Fallback"}
DEEPEST = 300   # tags in tags
MAIN = re.compile(r"/officeDocument\Z")
STYLES = re.compile(r"/styles\Z")


def _part(z, name):
    with z.open(name) as part:
        data = part.read(LARGEST + 1)
    if len(data) > LARGEST:
        raise ValueError("too large")
    return data


def _parse(data, start, end=None, text=None):
    def refuse(*_):
        raise ValueError("a document type")

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, text
    parser.StartDoctypeDeclHandler = refuse
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, LookupError) as exc:   # LookupError: an encoding nobody knows
        raise ValueError("not a Word file that can be read") from exc


def _related(z, part, kind):
    """The name of the part that `part` ("" for the file itself) points to as `kind`, or None."""
    found, (folder, base) = [], posixpath.split(part)
    rels = posixpath.join(folder, "_rels", base + ".rels")

    def start(_, attrs):
        if kind.search(attrs.get("Type", "")) and attrs.get("TargetMode") != "External":
            found.append(posixpath.normpath(posixpath.join("/", folder, attrs.get("Target", ""))).lstrip("/"))
    if rels in z.namelist():
        _parse(_part(z, rels), start)
    return found[0] if found and found[0] in z.namelist() else None


def _on(space, attrs):
    return attrs.get(space + " val", "1") not in ("0", "false", "off")


def _hidden_styles(data):
    """(the styles whose text is hidden, whether a paragraph without a style is). A style has what the one it is based on has."""
    says, based, plain, inside = {}, {}, [None], []

    def start(name, attrs):
        space, _, tag = name.rpartition(" ")
        inside.append((tag, attrs.get(space + " styleId")))
        if len(inside) > DEEPEST:
            raise ValueError("too deep")
        if tag == "style" and attrs.get(space + " type") == "paragraph" and attrs.get(space + " default") in ("1", "true", "on"):
            plain[0] = inside[-1][1]
        elif len(inside) > 2 and inside[-2][0] == "style" and tag == "basedOn":
            based[inside[-2][1]] = attrs.get(space + " val")
        elif len(inside) > 3 and inside[-3][0] == "style" and inside[-2][0] == "rPr" and tag == "vanish":
            says[inside[-3][1]] = _on(space, attrs)

    _parse(data, start, lambda _: inside.pop())
    hidden = set()
    for style in says.keys() | based.keys():
        at, seen = style, set()
        while at not in says and at in based and at not in seen:
            seen.add(at)
            at = based[at]
        if says.get(at):
            hidden.add(style)
    return hidden, plain[0] in hidden


def words(path, most):
    """(text, whether it has more than `most` characters). ValueError when it is no readable Word file."""
    try:
        with zipfile.ZipFile(path) as z:
            main = _related(z, "", MAIN) or "word/document.xml"   # some web tools give it another name
            xml, styles = _part(z, main), _related(z, main, STYLES)
            hiding, plain = _hidden_styles(_part(z, styles)) if styles else (set(), False)
    except ValueError:
        raise
    except (OSError, KeyError, RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError) as exc:
        raise ValueError("not a Word file that can be read") from exc
    except Exception as exc:  # noqa: BLE001 - zlib and lzma have errors of their own
        raise ValueError("not a Word file that can be read") from exc
    out, skipping, inside, cells = [], [], [], []   # where each open cell begins in `out`
    paragraphs, runs = [], []   # whether the style of each open paragraph hides it; each open run: its begin, what it says itself, its style's word

    def start(name, attrs):
        space, _, tag = name.rpartition(" ")
        inside.append(tag)
        if len(inside) > DEEPEST:
            raise ValueError("too deep")
        if tag in SKIP:
            skipping.append(len(inside))
        if skipping:
            return
        if space in (W, STRICT):
            if tag == "r":
                runs.append([len(out), None, False])
            elif tag == "p":
                paragraphs.append(plain)
            elif tag == "pStyle" and inside[-3:-1] == ["p", "pPr"]:
                paragraphs[-1] = attrs.get(space + " val") in hiding
            elif tag == "rStyle" and inside[-3:-1] == ["r", "rPr"]:
                runs[-1][2] = attrs.get(space + " val") in hiding
            elif tag == "vanish" and inside[-3:-1] == ["r", "rPr"]:
                runs[-1][1] = _on(space, attrs)
            elif tag == "tc":
                cells.append(len(out))
            elif tag == "ptab":
                out.append("\t")
            elif tag == "tab":
                if len(inside) < 2 or inside[-2] != "tabs":   # a tab stop is no tab
                    out.append("\t")
            elif tag in ("br", "cr"):
                out.append("\n")
            elif tag == "noBreakHyphen":
                out.append("-")

    def end(name):
        space, _, tag = name.rpartition(" ")
        if skipping and skipping[-1] == len(inside):
            skipping.pop()
        elif not skipping and space in (W, STRICT):
            if tag == "p":
                paragraphs.pop()
                out.append("\n")
            elif tag == "r":
                begin, own, style = runs.pop()
                # Not on the page: not sent either. Word shows a run whose two styles both hide it.
                if own if own is not None else style != bool(paragraphs and paragraphs[-1]):
                    del out[begin:]
            elif tag == "tc":
                begin = cells.pop()
                while len(out) > begin and out[-1] == "\n":
                    out.pop()
                out.append(" | ")
            elif tag == "tr":
                out.append("\n")
        inside.pop()

    def text(data):
        if not skipping and inside and inside[-1] == "t":
            out.append(data)

    _parse(xml, start, end, text)
    got = "\n".join(line.rstrip(" \t") for line in "".join(out).split("\n"))   # a pattern takes minutes on a long run of spaces
    got = re.sub(r"\n{3,}", "\n\n", got).strip()
    return got[:most], len(got) > most


def to_send(path, most):
    """As `words`, with keys and passwords taken out. They are looked for in a little more than is sent, so that none
    goes out in part because the cut runs through it."""
    text, more = words(path, most + 300)
    if more:
        text = (text.rsplit(None, 1) or [""])[0]
    text = redact_document(text)
    return text[:most], more or len(text) > most
