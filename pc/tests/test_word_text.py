"""The words of a Word file, read without Office (pc/freefall_pc/word_text.py)."""
import time
import zipfile

import pytest

from freefall_pc import word_text

HEAD = f'<?xml version="1.0"?><w:document xmlns:w="{word_text.W}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><w:body>'


def docx(path, body, head=HEAD, name="word/document.xml"):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, head + body + "</w:body></w:document>")
    return path


def p(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def test_paragraphs_and_tables_in_order(tmp_path):
    body = (p("Essay &amp; sources") + "<w:p><w:pPr><w:tabs><w:tab/></w:tabs></w:pPr><w:r><w:t>1,200</w:t><w:tab/><w:t>words</w:t><w:br/><w:t>double</w:t></w:r></w:p>"
            "<w:tbl><w:tr><w:tc>" + p("Thesis") + "</w:tc><w:tc>" + p("20 points") + "</w:tc></w:tr></w:tbl>"
            '<w:p><w:del><w:r><w:delText>old</w:delText><w:t>old too</w:t></w:r></w:del><w:ins><w:r><w:t>new</w:t></w:r></w:ins><w:r><w:instrText>PAGE</w:instrText></w:r></w:p>'
            "<mc:AlternateContent><mc:Choice>" + p("box") + "</mc:Choice><mc:Fallback>" + p("box") + "</mc:Fallback></mc:AlternateContent>")
    text, more = word_text.words(docx(tmp_path / "a.docx", body), 1000)
    assert (text, more) == ("Essay & sources\n1,200\twords\ndouble\nThesis | 20 points |\nnew\nbox", False)
    assert word_text.words(tmp_path / "a.docx", 5) == ("Essay", True)


def cell(text):
    return "<w:tc>" + p(text) + "</w:tc>"


def test_an_empty_first_cell_does_not_join_two_rows(tmp_path):
    rows = [["", "Basic", "Pro"], ["monthly", "$20", "$30"], ["", "$200", ""]]
    body = p("Prices") + "<w:tbl>" + "".join("<w:tr>" + "".join(map(cell, r)) + "</w:tr>" for r in rows) + "</w:tbl>"
    text, _ = word_text.words(docx(tmp_path / "a.docx", body), 1000)
    assert text == "Prices\n | Basic | Pro |\nmonthly | $20 | $30 |\n | $200 |  |"


def test_what_the_page_does_not_show_is_left_out(tmp_path):
    body = ("<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>hidden</w:t></w:r><w:r><w:t>a</w:t><w:ptab/><w:t>b</w:t></w:r>"
            '<w:r><w:rPr><w:vanish w:val="0"/></w:rPr><w:t>c</w:t></w:r><w:moveFrom><w:r><w:t>moved</w:t></w:r></w:moveFrom></w:p>')
    assert word_text.words(docx(tmp_path / "a.docx", body), 1000)[0] == "a\tbc"
    strict = HEAD.replace(word_text.W, word_text.STRICT)
    assert word_text.words(docx(tmp_path / "strict.docx", p("strict"), head=strict), 1000)[0] == "strict"


def styled(path, body, styles, target="styles.xml"):
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles"
    with zipfile.ZipFile(docx(path, body), "a") as z:
        z.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="r1" Type="{kind}" Target="{target}"/></Relationships>')
        z.writestr("word/styles.xml", f'<w:styles xmlns:w="{word_text.W}">{styles}</w:styles>')
    return path


def style(name, kind="paragraph", more="", vanish=""):
    return f'<w:style w:type="{kind}" w:styleId="{name}" {more}>{vanish}</w:style>'


HIDES, SHOWS = "<w:rPr><w:vanish/></w:rPr>", '<w:rPr><w:vanish w:val="0"/></w:rPr>'


@pytest.mark.parametrize("target", ["styles.xml", "/word/styles.xml"])
def test_text_that_a_style_hides_is_left_out(tmp_path, target):
    def run(text, *own):
        return f"<w:r><w:rPr>{''.join(own)}</w:rPr><w:t>{text}</w:t></w:r>"

    def para(name, *runs):
        return f'<w:p><w:pPr><w:pStyle w:val="{name}"/></w:pPr>{"".join(runs)}</w:p>'
    note, vanish = '<w:rStyle w:val="Note"/>', '<w:vanish w:val="0"/>'
    styles = (style("Answers", vanish=HIDES) + style("Key", vanish='<w:basedOn w:val="Answers"/>') + style("Note", "character", vanish=HIDES)
              + style("Shown", vanish='<w:basedOn w:val="Answers"/>' + SHOWS) + style("Loop", vanish='<w:basedOn w:val="Loop"/>'))
    body = (p("one") + para("Answers", run("secret")) + para("Key", run("secret"), run("two", vanish)) + para("Shown", run("three"), run("secret", note))
            + para("Loop", run("four")) + para("Answers", run("five", note)))
    text, _ = word_text.words(styled(tmp_path / "a.docx", body, styles, target), 1000)
    assert text.split() == ["one", "two", "three", "four", "five"]


def test_the_style_of_every_paragraph_can_hide_too(tmp_path):
    styles = style("Normal", more='w:default="1"', vanish=HIDES) + style("Body")
    body = p("secret") + '<w:p><w:pPr><w:pStyle w:val="Body"/></w:pPr><w:r><w:t>shown</w:t></w:r></w:p>'
    assert word_text.words(styled(tmp_path / "a.docx", body, styles), 1000)[0] == "shown"


def test_the_main_part_can_have_another_name(tmp_path):
    path = docx(tmp_path / "a.docx", p("web"), name="word/document2.xml")
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="/word/document2.xml"/></Relationships>')
    assert word_text.words(path, 1000)[0] == "web"


def test_a_small_file_cannot_take_long_or_much(tmp_path):
    began = time.perf_counter()
    assert word_text.words(docx(tmp_path / "a.docx", p("a" + " " * 2_000_000 + "b") + p("\t" * 200_000)), 10)[1]
    for bad in ("<w:p>" * 1_000_000, "<w:p>" * 400 + "</w:p>" * 400):
        with pytest.raises(ValueError):
            word_text.words(docx(tmp_path / "deep.docx", bad), 10)
    with pytest.raises(ValueError):
        word_text.words(docx(tmp_path / "foo.docx", p("a"), head=HEAD.replace('?>', ' encoding="foo"?>', 1)), 10)
    assert time.perf_counter() - began < 10


def test_what_is_no_word_file_is_refused(tmp_path, monkeypatch):
    bomb = '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]>' + HEAD.split("?>")[1]
    (tmp_path / "text.docx").write_text("no zip")
    for path in (tmp_path / "gone.docx", tmp_path / "text.docx", docx(tmp_path / "other.docx", "", name="xl/workbook.xml"),
                 docx(tmp_path / "entity.docx", p("&a;"), head=bomb), docx(tmp_path / "cut.docx", "<w:p>")):
        with pytest.raises(ValueError):
            word_text.words(path, 100)
    monkeypatch.setattr(word_text, "LARGEST", 2000)
    with pytest.raises(ValueError):
        word_text.words(docx(tmp_path / "large.docx", p("a" * 5000)), 100)


def test_no_part_of_a_key_goes_out_where_the_text_is_cut(tmp_path):
    key = "ghp_" + "aB3dE6gH9k" * 4
    path = docx(tmp_path / "a.docx", p("word " * 20 + key + " end"))
    for most in range(90, 160):
        text, more = word_text.to_send(path, most)
        assert "ghp_" not in text and len(text) <= most and more is (most < len("word " * 20 + "[redacted] end"))
    assert word_text.to_send(docx(tmp_path / "b.docx", p("Dates and " * 100)), 50) == (("Dates and " * 100)[:50], True)
