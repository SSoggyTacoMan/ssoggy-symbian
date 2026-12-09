import zipfile
from pathlib import Path

from ao3relay.epub import read_epub
from ao3relay.render import chunk_paragraphs, html_to_paragraphs, render_chunks
from ao3relay.workpage import chapter_html, parse_work

FIX = Path(__file__).parent / "fixtures"


def test_render_keeps_basic_tags_and_escapes():
    paras = html_to_paragraphs("<p>a <strong>b</strong> <em>c</em><br/>d &lt;x&gt; &amp;</p><p>two</p>")
    assert paras == ["a <b>b</b> <i>c</i><br/>d &lt;x&gt; &amp;", "two"]


def test_render_drops_script_img_and_turns_hr_into_break():
    paras = html_to_paragraphs("<p>a</p><hr/><img src=x><script>bad()</script><p>b</p>")
    assert paras == ["a", "* * *", "b"]


def test_unclosed_tags_are_balanced():
    assert html_to_paragraphs("<p><b>open <i>never closed</p>")[0] == "<b>open <i>never closed</i></b>"


def test_chunking_respects_limit_and_keeps_paragraphs_whole():
    paras = ["x" * 400] * 10
    chunks = chunk_paragraphs(paras, max_chars=1000)
    assert len(chunks) == 5 and all("<br/><br/>" in c for c in chunks)
    assert sum(c.count("x" * 400) for c in chunks) == 10


def test_oversized_paragraph_is_one_chunk():
    assert len(chunk_paragraphs(["y" * 9000], max_chars=1000)) == 1


def test_work_page_fixture():
    html = (FIX / "work_sample.html").read_text()
    meta = parse_work(html)
    assert meta["title"] == "Sample & Story"
    assert meta["author"] == "someone"
    assert meta["relationships"] == ["A & B"]
    assert meta["tags"] == ["Fluff", "Slow Burn"]
    assert (meta["words"], meta["chapters"]) == ("1,234", "2/2")
    text = "<br/><br/>".join(render_chunks(chapter_html(html)))
    assert "First <b>bold</b> and <i>italic</i> line.<br/>Second line with &lt;angle&gt; &amp; stuff." in text
    assert "alert" not in text and "* * *" in text


def _make_epub(path, c2_html="<html><body><h2>Two</h2><p>second</p></body></html>"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<metadata><dc:title>T</dc:title><dc:creator>Au</dc:creator></metadata>'
                   '<manifest><item id="a" href="c1.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="b" href="c2.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
        z.writestr("OEBPS/c1.xhtml", "<html><body><h2>One</h2><p>first</p></body></html>")
        z.writestr("OEBPS/c2.xhtml", c2_html)


def test_epub_reading_order(tmp_path):
    p = tmp_path / "w.epub"
    _make_epub(p)
    book = read_epub(p)
    assert (book["title"], book["author"]) == ("T", "Au")
    assert [c["title"] for c in book["chapters"]] == ["Two", "One"]


def test_epub_repeated_spine_entries_are_read_once(tmp_path):
    p = tmp_path / "dup.epub"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf"><manifest>'
                   '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine>' + '<itemref idref="a"/>' * 3000 + '</spine></package>')
        z.writestr("a.xhtml", "<html><body><h2>A</h2><p>x</p></body></html>")
    assert len(read_epub(p)["chapters"]) == 1


def test_epub_running_total_cap(tmp_path, monkeypatch):
    import pytest

    from ao3relay import epub

    p = tmp_path / "w.epub"
    _make_epub(p)
    monkeypatch.setattr(epub, "MAX_UNPACKED", 60)  # smaller than the two chapter files together
    monkeypatch.setattr(epub, "MAX_MEMBER", 10_000)
    with pytest.raises(ValueError):
        epub.read_epub(p)


def test_epub_rejects_entity_bomb(tmp_path):
    import pytest

    p = tmp_path / "bomb.epub"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<!DOCTYPE c [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="&b;"/></rootfiles></container>')
    from defusedxml.common import EntitiesForbidden

    # the specific rejection, not any failure: the archive has no OPF, so a parser that expanded
    # the entity would fail later with an unrelated error and a bare Exception check would still pass
    with pytest.raises(EntitiesForbidden):
        read_epub(p)


def test_balance_is_linear_and_nests_correctly():
    import time

    from ao3relay.render import _balance

    # balanced nesting is untouched, a mismatched open tag is closed innermost-first
    assert _balance("<b>a<i>b</i></b>") == "<b>a<i>b</i></b>"
    assert _balance("<b><i><b>x</b>") == "<b><i><b>x</b></i></b>"
    t = time.perf_counter()
    n = 300_000
    assert _balance("<b>" * n + "x" + "</b>" * n) == "<b>" * n + "x" + "</b>" * n
    assert _balance("<b>" * n + "<i>" * n + "</b>" * n).endswith("</i>" * n)
    assert time.perf_counter() - t < 5


def test_heading_extraction_is_linear_and_decoded():
    import time

    from ao3relay.epub import _heading

    assert _heading("<h2>Salt &amp; Pepper</h2>") == "Salt & Pepper"
    assert _heading('<p>x</p><h1 class="t">One <i>two</i></h1>') == "One two"
    assert _heading("<h1><h2>Inner</h2>") == "Inner"
    t = time.perf_counter()
    assert _heading("<h1>" * 200_000) == ""
    assert _heading("<h1 " * 200_000) == ""
    assert time.perf_counter() - t < 5


def test_failed_save_leaves_no_temp_file(tmp_path, monkeypatch):
    import json

    import pytest

    from ao3relay.library import Library

    lib = Library(tmp_path)
    book = {"id": "0123456789abcdef", "title": "T", "author": "", "chapters": []}
    lib.save(book)

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(json, "dump", boom)
    with pytest.raises(OSError):
        lib.save(dict(book, title="new"))
    assert [p.name for p in tmp_path.iterdir()] == ["0123456789abcdef.json"]
    assert lib.get(book["id"])["title"] == "T"  # the old book survived
