"""The words of a Word file (.docx), read without Office: its paragraphs and the cells of its tables, in order.

A .docx is a zip with XML in it, written by someone else: no more than LARGEST bytes are unpacked, a document type
(the way to entities that grow or read files) is refused, and nothing in it is followed or run.
"""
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


def _main(z):
    """The name of the part with the text: most have "word/document.xml", some web tools another."""
    found = []

    def start(_, attrs):
        if MAIN.search(attrs.get("Type", "")) and attrs.get("TargetMode") != "External":
            found.append(attrs.get("Target", "").lstrip("/"))
    if "_rels/.rels" in z.namelist():
        _parse(_part(z, "_rels/.rels"), start)
    return found[0] if found and found[0] in z.namelist() else "word/document.xml"


def words(path, most):
    """(text, whether it has more than `most` characters). ValueError when it is no readable Word file."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = _part(z, _main(z))
    except ValueError:
        raise
    except (OSError, KeyError, RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError) as exc:
        raise ValueError("not a Word file that can be read") from exc
    except Exception as exc:  # noqa: BLE001 - zlib and lzma have errors of their own
        raise ValueError("not a Word file that can be read") from exc
    out, skipping, inside, cells, runs = [], [], [], [], []   # where each open cell begins in `out`; each open run, and whether it is hidden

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
                runs.append([len(out), False])
            elif tag == "vanish" and inside[-3:-1] == ["r", "rPr"]:
                runs[-1][1] = attrs.get(space + " val", "1") not in ("0", "false", "off")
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
                out.append("\n")
            elif tag == "r":
                begin, hidden = runs.pop()
                if hidden:   # not on the page: not sent either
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
