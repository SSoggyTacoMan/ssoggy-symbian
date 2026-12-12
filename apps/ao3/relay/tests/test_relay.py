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


def test_render_survives_random_tag_soup():
    # Deterministic fuzz: random tags/text must never raise and output must stay balanced,
    # so a hostile EPUB chapter can't break the phone's Text item.
    import random

    from ao3relay.render import _balance, html_to_paragraphs

    rng = random.Random(42)
    tags = ["<b>", "</b>", "<i>", "</i>", "<u>", "</u>", "<p>", "</p>", "<br/>", "<hr/>",
            "<script>", "</script>", "<div>", "</div>", "<h1>", "</h1>", "<", ">", "&amp;", "x"]
    for _ in range(500):
        soup = "".join(rng.choice(tags) for _ in range(rng.randint(0, 60)))
        paras = html_to_paragraphs(soup)  # must not raise
        for p in paras:
            assert p == _balance(p)  # balanced output
            assert "<script" not in p.lower()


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


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100  # magic bytes plus filler: enough to look like an image


def _make_epub(path, c2_html="<html><body><h2>Two</h2><p>second</p></body></html>", cover=None):
    """cover: None, "meta" (EPUB2 <meta name=cover>), "properties" (EPUB3 cover-image) or "fallback"
    (no cover declared; the image is only big enough to be guessed)."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        meta_extra = '<meta name="cover" content="cov"/>' if cover == "meta" else ""
        item_extra = '<item id="cov" href="cover.png" media-type="image/png"%s/>' % (
            ' properties="cover-image"' if cover == "properties" else "")
        z.writestr("OEBPS/content.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<metadata><dc:title>T</dc:title><dc:creator>Au</dc:creator>' + meta_extra + '</metadata>'
                   '<manifest><item id="a" href="c1.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="b" href="c2.xhtml" media-type="application/xhtml+xml"/>' + item_extra + '</manifest>'
                   '<spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
        z.writestr("OEBPS/c1.xhtml", "<html><body><h2>One</h2><p>first</p></body></html>")
        z.writestr("OEBPS/c2.xhtml", c2_html)
        if cover:
            size = 30_000 if cover == "fallback" else 100
            z.writestr("OEBPS/cover.png", PNG[:8] + b"\x00" * size)


def test_epub_reading_order(tmp_path):
    p = tmp_path / "w.epub"
    _make_epub(p)
    book = read_epub(p)
    assert (book["title"], book["author"]) == ("T", "Au")
    assert [c["title"] for c in book["chapters"]] == ["Two", "One"]
    assert book["cover"] is None


def test_epub_cover_via_meta_properties_and_fallback(tmp_path):
    for mode in ("meta", "properties", "fallback"):
        p = tmp_path / ("c_%s.epub" % mode)
        _make_epub(p, cover=mode)
        cover = read_epub(p)["cover"]
        assert cover is not None and cover["mime"] == "image/png" and cover["data"].startswith(b"\x89PNG")


def test_epub_meta_cover_taken_regardless_of_size(tmp_path):
    # the size floor only guards the fallback guess; an explicitly declared cover is trusted
    p = tmp_path / "small.epub"
    _make_epub(p, cover="meta")
    assert read_epub(p)["cover"]["mime"] == "image/png"


def test_epub_cover_wrong_mime_is_ignored(tmp_path):
    p = tmp_path / "bmp.epub"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf"><metadata>'
                   '<meta name="cover" content="cov"/></metadata>'
                   '<manifest><item id="cov" href="c.bmp" media-type="image/bmp"/>'
                   '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="a"/></spine></package>')
        z.writestr("c.bmp", b"BM" + b"\x00" * 40000)
        z.writestr("a.xhtml", "<html><body><h2>A</h2><p>x</p></body></html>")
    assert read_epub(p)["cover"] is None


def test_plain_text_strips_tags_and_entities():
    from ao3relay.render import plain_text
    # tags become spaces: words stay separate (this is what the word count splits on)
    assert plain_text("a <b>b</b><br/>c &lt;x&gt; &amp; …") == "a b c <x> & …"


def test_search_book_finds_pages_and_limits(tmp_path):
    from ao3relay.render import search_book
    chapters = [
        {"title": "c0", "chunks": ["<p>the needle is here</p>", "<p>nothing</p>"]},
        {"title": "c1", "chunks": ["<p>NEEDLE again, and <i>needle</i> twice</p>" + "<br/><br/>" + "<p>%s</p>" % ("filler " * 50)]},
    ]
    hits = search_book(chapters, "needle")
    assert [(h["ch"], h["page"]) for h in hits] == [(0, 0), (1, 0), (1, 0)]
    assert "needle" in hits[0]["snippet"].lower()
    assert search_book(chapters, "absent") == []
    assert len(search_book(chapters, "e", limit=2)) == 2  # limit caps total hits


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

    monkeypatch.setattr(json, "dumps", boom)
    with pytest.raises(OSError):
        lib.save(dict(book, title="new"))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["0123456789abcdef.json", "0123456789abcdef.meta.json"]
    assert lib.get(book["id"])["title"] == "T"  # the old book survived


def test_get_caches_by_mtime_and_delete_invalidates(tmp_path):
    from ao3relay.library import Library

    lib = Library(tmp_path)
    book = {"id": "0123456789abcdef", "title": "T", "author": "", "chapters": [{"title": "c", "chunks": ["x"]}]}
    lib.save(book)
    a = lib.get(book["id"])
    b = lib.get(book["id"])
    assert a is b  # second call served from the parsed-book cache
    lib.delete(book["id"])
    try:
        lib.get(book["id"])
        raise AssertionError("expected KeyError after delete")
    except KeyError:
        pass
    lib.save(book)  # re-upload: cache must not resurrect the deleted entry's staleness
    assert lib.get(book["id"])["title"] == "T"


def test_meta_falls_back_when_sidecar_is_corrupt(tmp_path):
    from ao3relay.library import Library

    lib = Library(tmp_path)
    book = {"id": "0123456789abcdef", "title": "T", "author": "A", "words": 7,
            "chapters": [{"title": "c1", "chunks": ["a", "b"]}, {"title": "c2", "chunks": ["c"]}]}
    lib.save(book)
    m = lib.meta(book["id"])
    assert m["toc"] == [{"title": "c1", "pages": 2}, {"title": "c2", "pages": 1}]
    assert m["pages"] == 3 and m["words"] == 7
    (tmp_path / "0123456789abcdef.meta.json").write_text("{ nope", encoding="utf-8")
    m2 = lib.meta(book["id"])  # corrupt sidecar -> parse the book JSON once
    assert m2["toc"] == m["toc"] and m2["title"] == "T"
    try:
        lib.meta("ffffffffffffffff")
        raise AssertionError("expected KeyError for unknown book")
    except KeyError:
        pass
    assert lib.exists(book["id"]) is True
    assert lib.exists("ffffffffffffffff") is False
    assert lib.exists("../progress") is False  # id validation, no path escape


def test_list_uses_meta_sidecar_and_falls_back_without_it(tmp_path):
    import json

    from ao3relay.library import Library

    lib = Library(tmp_path)
    book = {"id": "0123456789abcdef", "title": "T", "author": "A",
            "chapters": [{"title": "c", "chunks": ["x" * 10]}]}
    lib.save(book)
    rows = lib.list()
    assert rows == [{"id": "0123456789abcdef", "title": "T", "author": "A",
                     "chapters": 1, "pages": 1, "words": 0}]
    # sidecar present, book JSON unreadable: list must still work (and never parse the big file)
    (tmp_path / "0123456789abcdef.json").write_text("{ not json", encoding="utf-8")
    assert lib.list() == rows
    # legacy library without a sidecar: falls back to parsing the book JSON
    (tmp_path / "0123456789abcdef.meta.json").unlink()
    (tmp_path / "0123456789abcdef.json").write_text(
        json.dumps(book), encoding="utf-8")
    assert lib.list() == rows
    # delete removes the sidecar too
    lib.delete(book["id"])
    assert lib.list() == []
    assert not (tmp_path / "0123456789abcdef.meta.json").exists()
