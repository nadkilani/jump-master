"""What a few files are, to name them by it. Each file is drawn small by the Windows client in a process of its own, the
model is asked once about each picture, and nothing on the screen is shared. pc/freefall_pc/features/view_files.py,
pc/features/FileNames.cs; the drawing itself is tested in clients/windows/src/win/picture.rs."""
import json
import sys
from io import BytesIO

import pytest
from PIL import Image

from freefall_pc.features import view_files

from harness import script_client

posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in clients are POSIX scripts")
KEY = "sk-proj-SENTINELab12cd34ef56gh78ij90kl"
BILL = '{"date": "2026-03-14", "from": "PG&E", "what": "Electricity bill"}'


def model(tmp_path, replies):
    """A test feature: the model is a stand-in that writes down what it is asked. A reply "!..." is an error."""
    feature = tmp_path / "stand_in_model.py"
    feature.write_text(
        "import json\n"
        "from freefall.server import session\n"
        "from freefall.providers.base import ProviderError\n"
        f"LOG = {str(tmp_path / 'calls.jsonl')!r}\nREPLIES = {replies!r}\n"
        "class Model:\n"
        "    n = 0\n"
        "    async def stream(self, messages, images=(), tools=(), max_tokens=800):\n"
        "        with open(LOG, 'a') as fh:\n"
        "            fh.write(json.dumps({'text': [str(m.content) for m in messages], 'sizes': [[f.width, f.height, len(f.jpeg)] for f in images]}) + '\\n')\n"
        "        reply = REPLIES[min(Model.n, len(REPLIES) - 1)]\n"
        "        Model.n += 1\n"
        "        if reply.startswith('!'):\n"
        "            raise ProviderError(reply[1:])\n"
        "        yield reply\n"
        "session.get_provider = lambda spec, cfg=None: Model()\n")
    return feature


def look(bridge, tmp_path, names, replies, **fields):
    """The client stand-in writes down its arguments and whether it was given the key; "broken" is not drawn."""
    buf = BytesIO()
    Image.new("RGB", (90, 120), "white").save(buf, "JPEG")
    (tmp_path / "page.jpg").write_bytes(buf.getvalue())
    log = tmp_path / "client.jsonl"
    client = script_client(tmp_path, f"""
with open({str(log)!r}, "a") as fh:
    fh.write(json.dumps({{"args": sys.argv[1:], "key": any("SENTINEL" in v for v in os.environ.values())}}) + "\\n")
if "broken" in sys.argv[-1]:
    sys.exit(1)
sys.stdout.buffer.write(open({str(tmp_path / 'page.jpg')!r}, "rb").read())
""")
    req = dict(vendor="openai", model="gpt-4.1-mini", key=KEY, task="Name files", view_files=[str(tmp_path / n) for n in names])
    req.update(fields)
    w = bridge.start(client=client, features=[model(tmp_path, replies)], **req)
    w.finish()
    return w, [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def calls(tmp_path):
    path = tmp_path / "calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def said(w, kind):
    return [{k: v for k, v in e.items() if k in ("n", *view_files.FACTS, "problem", "text") and v != ""} for e in w.events if e["kind"] == kind]


@posix
def test_each_file_is_drawn_and_asked_about_once_and_no_screen_is_shared(bridge, tmp_path):
    w, client = look(bridge, tmp_path, ["a.pdf", "broken.pdf", "b.JPG"], [BILL, "I cannot tell. {\"what\": \"\"}"])
    assert said(w, "view_file") == [{"n": 0, "date": "2026-03-14", "from": "PG&E", "what": "Electricity bill"},
                                    {"n": 1, "problem": "could not be opened"}, {"n": 2, "problem": "does not show what it is"}]
    assert said(w, "view_files_end") == [{}]
    assert [c["args"] for c in client] == [["--picture", str(tmp_path / n)] for n in ("a.pdf", "broken.pdf", "b.JPG")]
    assert not any(c["key"] for c in client)   # the process that opens the files never has the key
    assert [c["sizes"][0][:2] for c in calls(tmp_path)] == [[90, 120], [90, 120]]
    assert not any("a.pdf" in t or str(tmp_path) in t for c in calls(tmp_path) for t in c["text"])   # nor the model a path
    assert len([e for e in w.events if e["kind"] == "usage" and e["phase"] == "end"]) == 2   # counted (features/usage.py)
    assert w.kinds()[-1] == "stopped"


@posix
def test_receipts_are_asked_about_in_their_own_words(bridge, tmp_path):
    w, _ = look(bridge, tmp_path, ["a.pdf", "b.jpg"], view_for="receipts", replies=[
        '{"date": "2026-12-01", "from": "Hotel do Mar", "what": "hotel", "total": 312.4, "currency": "EUR", "card": "4111"}', '{"what": "", "total": "5"}'])
    assert said(w, "view_file") == [{"n": 0, "date": "2026-12-01", "from": "Hotel do Mar", "what": "hotel", "total": "312.4", "currency": "EUR"},
                                    {"n": 1, "problem": "does not look like a receipt"}]
    assert all(c["text"][0] == view_files.ASK_RECEIPT for c in calls(tmp_path))


@posix
def test_of_a_word_file_only_the_first_words_are_sent(bridge, tmp_path):
    from test_word_text import docx
    docx(tmp_path / "Document (3).docx", f"<w:p><w:r><w:t>Lease, key {KEY}</w:t></w:r></w:p><w:p><w:r><w:t>{'word ' * 900}THE END</w:t></w:r></w:p>")
    docx(tmp_path / "empty.docx", "<w:p/>")
    (tmp_path / "broken.docx").write_text("no zip")
    w, client = look(bridge, tmp_path, ["Document (3).docx", "empty.docx", "broken.docx"], [BILL])
    assert [e.get("problem") for e in said(w, "view_file")] == [None, "has no words that can be read", "could not be opened"]
    (call,) = calls(tmp_path)
    asked = json.loads(call["text"][1])["words"]
    assert asked.startswith("Lease, key ") and len(asked) <= 3000 and "THE END" not in asked and "SENTINEL" not in json.dumps(call) and call["sizes"] == []
    assert client == [] and "Document (3)" not in json.dumps(call)


@posix
def test_receipts_from_word_files_and_pictures_keep_their_places_and_their_amounts(bridge, tmp_path):
    from test_word_text import docx, p
    late = "Authorization: 045123  Date 2026-03-14  Total 312.40 EUR"
    docx(tmp_path / "bill.docx", p("Hotel do Mar") + p("word " * 900) + p(late) + p("Password: tulipraven"))
    one = '{"date": "2026-03-14", "from": "%s", "what": "hotel", "total": "1", "currency": "EUR"}'
    w, client = look(bridge, tmp_path, ["a.pdf", "bill.docx", "b.jpg"], [one % "A", one % "Word", one % "B"], view_for="receipts")
    assert [(e["n"], e["from"]) for e in said(w, "view_file")] == [(0, "A"), (1, "Word"), (2, "B")] and len(client) == 2
    a, word, b = calls(tmp_path)
    assert late in json.loads(word["text"][1])["words"] and "tulip" not in json.dumps(word) and word["sizes"] == [] and len(a["sizes"]) == len(b["sizes"]) == 1


@posix
def test_the_usage_limit_ends_it(bridge, tmp_path):
    w, _ = look(bridge, tmp_path, ["a.pdf", "b.pdf", "c.pdf"], [BILL], usage_budget={"requests": 1, "seconds": None})
    assert len(calls(tmp_path)) == 1 and len(said(w, "view_file")) == 1
    assert "usage_limit" in w.kinds()
    assert said(w, "view_files_end") == [{"text": "It stopped at your usage limit."}]


@posix
def test_a_refused_key_ends_it_in_plain_words_without_the_key(bridge, tmp_path):
    w, _ = look(bridge, tmp_path, ["a.pdf", "b.pdf"], ["!HTTP 401 Unauthorized: bad key " + KEY])
    assert len(calls(tmp_path)) == 1 and said(w, "view_file") == []
    assert said(w, "view_files_end") == [{"text": "OpenAI refused the key. Paste the key again in Settings, then ask again."}]
    assert "SENTINEL" not in json.dumps(w.events)


@posix
def test_one_picture_the_model_refuses_does_not_end_the_reading_and_two_in_a_row_do(bridge, tmp_path):
    w, _ = look(bridge, tmp_path, ["a.pdf", "b.pdf", "c.pdf", "d.pdf", "e.pdf"], ["!HTTP 400: image unreadable", BILL, "!HTTP 400: image unreadable"])
    assert [e.get("problem") for e in said(w, "view_file")] == ["could not be read by the model", None] + ["could not be read by the model"] * 2
    assert len(calls(tmp_path)) == 4
    assert said(w, "view_files_end")[0]["text"].startswith("OpenAI could not answer.")


@pytest.mark.parametrize("fields", [
    {"view_files": []}, {"view_files": "x"}, {"view_files": ["a.pdf"]}, {"view_files": ["/etc/passwd"]}, {"view_files": ["/a.pdf\0"]},
    {"view_files": ["/a.pdf"] * 41}, {"vendor": "fake", "model": "demo", "key": ""}, {"app": "notepad", "identity": "4-5"}])
def test_other_requests_are_refused(fields):
    req = {"vendor": "openai", "view_files": ["/tmp/a.pdf"], **fields}
    if sys.platform == "win32" and req["view_files"] == ["/a.pdf"] * 41:
        req["view_files"] = ["C:\\a.pdf"] * 41
    with pytest.raises(ValueError):
        view_files.check(req["view_files"], req)


@pytest.mark.parametrize("value,req", [("bills", {"view_files": ["/tmp/a.pdf"]}), (None, {"view_files": ["/tmp/a.pdf"]}), ("receipts", {})])
def test_files_are_read_for_two_things_only(value, req):
    with pytest.raises(ValueError):
        view_files.check_for(value, req)


@posix
def test_one_page_of_a_file(tmp_path, monkeypatch):
    """The number goes along only past the first page; exit code 3 is "no such page"."""
    import asyncio

    from freefall_pc import worker
    monkeypatch.setattr(worker, "_client_path", script_client(
        tmp_path, "sys.stdout.buffer.write(b'\\xff\\xd8' + repr(sys.argv[1:]).encode())\nsys.exit(3 if sys.argv[-1] == '4' else 0)"))
    got = [asyncio.run(view_files.picture("/a.pdf", {}, n)) for n in (1, 3, 4)]
    assert got == [b"\xff\xd8['--picture', '/a.pdf']", b"\xff\xd8['--picture', '/a.pdf', '3']", b""]


def test_what_the_model_said_is_read_as_three_short_lines():
    assert view_files.facts("Here:\n```json\n" + BILL + "\n```") == {"date": "2026-03-14", "from": "PG&E", "what": "Electricity bill"}
    assert view_files.facts('{"note": {}} {"what": "A\\n  B", "date": null}') == {"what": "A B"}
    assert view_files.facts("{" * 5000) is None and view_files.facts('["what"]') is None and view_files.facts('{"what": 5}') is None
    assert len(view_files.facts('{"what": "' + "x" * 9000 + '"}')["what"]) == view_files.PART
