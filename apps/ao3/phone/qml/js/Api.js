// Everything Symao3 decides about relay JSON and URLs, with no Qt in it, so node can test it
// (tests/api.test.js). QML pages pass in what only the phone knows: the stored relay URL and key.
.pragma library

function joinUrl(base, path) {
    base = "" + (base === undefined || base === null ? "" : base);
    while (base.length > 0 && base.charAt(base.length - 1) === "/")
        base = base.substring(0, base.length - 1);
    if (path.charAt(0) !== "/")
        path = "/" + path;
    return base + path;
}

function libUrl(base) { return joinUrl(base, "/v1/library"); }
function bookUrl(base, id) { return joinUrl(base, "/v1/book/" + encodeURIComponent(id)); }
function chUrl(base, id, n, page) {
    return joinUrl(base, "/v1/book/" + encodeURIComponent(id) + "/ch/" + n + "?page=" + page);
}
function coverUrl(base, id, inline) {
    return joinUrl(base, "/v1/book/" + encodeURIComponent(id) + "/cover" + (inline ? "?inline=1" : ""));
}
function searchUrl(base, id, q) {
    return joinUrl(base, "/v1/book/" + encodeURIComponent(id) + "/search?q=" + encodeURIComponent(q));
}
function progressUrl(base, id) { return joinUrl(base, "/v1/book/" + encodeURIComponent(id) + "/progress"); }
function rechunkUrl(base, id, chars) { return joinUrl(base, "/v1/book/" + encodeURIComponent(id) + "/rechunk?chars=" + clampChars(chars)); }

// page size for re-chunking, clamped to the relay's accepted range [1000, 20000]
function clampChars(chars) {
    var n = parseInt(chars, 10);
    if (isNaN(n))
        n = 5000;
    if (n < 1000) n = 1000;
    if (n > 20000) n = 20000;
    return n;
}
function bookmarkUrl(base, id, i) {
    return joinUrl(base, "/v1/book/" + encodeURIComponent(id) + "/bookmark" + (i === undefined ? "" : "/" + i));
}
function healthUrl(base) { return joinUrl(base, "/v1/health"); }

// text -> { ok, data, error }: never throws on remote text
function parseJson(text) {
    try {
        return { ok: true, data: JSON.parse(text), error: "" };
    } catch (e) {
        return { ok: false, data: null, error: "" + e };
    }
}

// "Chapter 3 of 12, page 2"
function placeLabel(ch, chapters, page) {
    return "Chapter " + (ch + 1) + " of " + chapters + ", page " + (page + 1);
}

// where you are in a library row (row.chapters is a count, row.progress may be null)
function rowProgressLabel(row) {
    var p = row && row.progress;
    if (!p || typeof row.chapters !== "number" || row.chapters < 1)
        return "";
    return placeLabel(p.ch, row.chapters, p.page);
}

// "Chapter 3" at the end of a library row ("Page 3" for a one-chapter work), "" when unread. Not a
// percentage: rows carry no per-chapter page counts, so it would disagree with the book page's.
function rowPlaceShort(row) {
    var p = row && row.progress;
    if (!p)
        return "";
    return row.chapters === 1 ? "Page " + (p.page + 1) : "Chapter " + (p.ch + 1);
}

// "writer one, 4,510 words" under a title in the library
function rowSubtitle(row) {
    if (!row)
        return "";
    var s = row.author || "Anonymous";
    return row.words ? s + ", " + plural(row.words, "word") : s;
}

// same as rowProgressLabel, for a book whose chapters are a list (book_info response)
function bookProgressLabel(book) {
    var p = book && book.progress;
    if (!p || !book.chapters || book.chapters.length < 1)
        return "";
    return placeLabel(p.ch, book.chapters.length, p.page);
}

// exact 0..1 fraction read for a book_info response: pages of the finished chapters plus the
// current page, over the book's total pages (each chapter carries its page count)
function bookProgressFrac(book) {
    if (!book || !book.chapters || book.chapters.length < 1 || !book.pages)
        return 0;
    var p = book.progress;
    var ch = p && p.ch ? p.ch : 0, page = p && p.page ? p.page : 0;
    if (ch < 0) ch = 0;
    if (ch > book.chapters.length - 1) ch = book.chapters.length - 1;
    var done = page, i;
    for (i = 0; i < ch; i++)
        done += book.chapters[i].pages || 0;
    var frac = done / book.pages;
    if (frac < 0) frac = 0;
    if (frac > 1) frac = 1;
    return frac;
}

// 1234567 -> "1,234,567" (Qt 4.7 has no toLocaleString)
function fmtNum(n) {
    var s = "" + (n || 0), out = "";
    while (s.length > 3) {
        out = "," + s.slice(-3) + out;
        s = s.slice(0, -3);
    }
    return s + out;
}

// "1 page", "1,234 pages"
function plural(n, word) {
    return fmtNum(n) + " " + word + (n === 1 ? "" : "s");
}

// "2 chapters, 1,234 pages, 56,789 words" for the book page; "" when nothing to show
function bookStatsLabel(book) {
    if (!book || !book.chapters || book.chapters.length < 1)
        return "";
    var s = plural(book.chapters.length, "chapter") + ", " + plural(book.pages || 0, "page");
    return book.words ? s + ", " + plural(book.words, "word") : s;
}

// "Chapter 2 of 2, page 1 (42% read)"; "" for a book that was never opened
function bookPlaceLabel(book) {
    var s = bookProgressLabel(book);
    return s === "" ? "" : s + " (" + Math.round(bookProgressFrac(book) * 100) + "% read)";
}

function pageLabel(page) {
    if (!page)
        return "";
    return "Page " + (page.page + 1) + " of " + page.pages;
}

// 0..1 fraction of the book read, for the reader's progress bar. Chapters are weighted
// equally (each chapter counts as 1/chapters, its pages as the within-chapter fraction);
// the page response carries chapters, ch, page and pages. Clamps to [0, 1].
function progressFrac(page) {
    if (!page || !page.chapters || page.chapters < 1)
        return 0;
    var frac = (page.ch + (page.pages > 0 ? page.page / page.pages : 0)) / page.chapters;
    if (frac < 0) frac = 0;
    if (frac > 1) frac = 1;
    return frac;
}

// "12 min left" from the book's word count and where we are (pages as the fraction read).
// 200 wpm is a calm reading pace; returns "" when the relay didn't say the word count.
function etaLabel(bookWords, chapters, ch, page, pages, wpm) {
    if (!bookWords || !chapters || chapters < 1)
        return "";
    wpm = wpm || 200;
    var left = Math.round(bookWords * (1 - progressFrac({ chapters: chapters, ch: ch, page: page, pages: pages })) / wpm);
    if (left < 1)
        return "less than a minute left";
    if (left < 60)
        return left + " min left";
    return Math.floor(left / 60) + " h " + (left % 60) + " min left";
}

// "2. Two", or the bare title when it already numbers itself ("Chapter 2", "2. Two")
function tocLabel(ch, index) {
    var title = ch && ch.title ? "" + ch.title : "";
    if (title === "")
        return "Chapter " + (index + 1);
    return /^(chapter\b|\d)/i.test(title) ? title : (index + 1) + ". " + title;
}

function tocPages(ch) {
    return ch && typeof ch.pages === "number" ? plural(ch.pages, "page") : "";
}

function dataUri(mime, b64) {
    return "data:" + mime + ";base64," + b64;
}

var _B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

function b64encode(bytes) {
    var out = "", i;
    for (i = 0; i + 2 < bytes.length; i += 3) {
        var n = (bytes.charCodeAt(i) << 16) | (bytes.charCodeAt(i + 1) << 8) | bytes.charCodeAt(i + 2);
        out += _B64.charAt(n >> 18) + _B64.charAt((n >> 12) & 63) + _B64.charAt((n >> 6) & 63) + _B64.charAt(n & 63);
    }
    var rem = bytes.length - i;
    if (rem === 1) {
        var a = bytes.charCodeAt(i);
        out += _B64.charAt(a >> 2) + _B64.charAt((a << 4) & 63) + "==";
    } else if (rem === 2) {
        var b = (bytes.charCodeAt(i) << 8) | bytes.charCodeAt(i + 1);
        out += _B64.charAt(b >> 10) + _B64.charAt((b >> 4) & 63) + _B64.charAt((b << 2) & 63) + "=";
    }
    return out;
}

function b64decode(b64) {
    var clean = "", i;
    for (i = 0; i < b64.length; i++) {
        var c = b64.charAt(i);
        if (c !== "=" && c !== "\n" && c !== "\r" && c !== " ")
            clean += c;
    }
    var out = "";
    for (i = 0; i < clean.length; i += 4) {
        var n = 0, k;
        for (k = 0; k < 4; k++) {
            var v = i + k < clean.length ? _B64.indexOf(clean.charAt(i + k)) : 0;
            n = (n << 6) | (v < 0 ? 0 : v);
        }
        out += String.fromCharCode((n >> 16) & 255);
        if (i + 2 < clean.length)
            out += String.fromCharCode((n >> 8) & 255);
        if (i + 3 < clean.length)
            out += String.fromCharCode(n & 255);
    }
    return out;
}

// reader font size: base pixel size shifted by the stored boost steps
function fontPixelSize(boost) {
    var sizes = [14, 16, 18, 21, 24, 28];
    var i = 2 + (boost || 0);           // default 18
    if (i < 0) i = 0;
    if (i > sizes.length - 1) i = sizes.length - 1;
    return sizes[i];
}

// Global 0-based page index of a {ch, page} position within a book (toc carries per-chapter
// page counts, from the book_info response). Used by the reader's page scrubber.
function refToGlobal(toc, ch, page) {
    if (!toc || toc.length < 1)
        return 0;
    if (ch < 0) ch = 0;
    if (ch > toc.length - 1) ch = toc.length - 1;
    var g = page || 0, i;
    for (i = 0; i < ch; i++)
        g += toc[i].pages || 0;
    return g;
}

// Inverse of refToGlobal: which {ch, page} a global page index lands on.
function globalToRef(toc, g) {
    if (!toc || toc.length < 1)
        return { ch: 0, page: 0 };
    if (g < 0) g = 0;
    var i, left = g;
    for (i = 0; i < toc.length; i++) {
        var p = toc[i].pages || 0;
        if (left < p || i === toc.length - 1)
            return { ch: i, page: Math.max(0, Math.min(left, Math.max(0, p - 1))) };
        left -= p;
    }
    return { ch: toc.length - 1, page: 0 };
}

// next place to open a book: its stored progress, or the first page
function continueAt(book) {
    if (book && book.progress && book.chapters && book.chapters.length > 0)
        return { ch: book.progress.ch, page: book.progress.page };
    return { ch: 0, page: 0 };
}

// "Chapter 3, page 2: the good part" (note omitted when empty)
function bookmarkLabel(bm) {
    if (!bm)
        return "";
    var s = "Chapter " + ((bm.ch || 0) + 1) + ", page " + ((bm.page || 0) + 1);
    return bm.note ? s + ": " + bm.note : s;
}

// Belle's dialogs have no textFormat (AutoText), so a title must not look like markup there.
function dialogText(s) { return ("" + (s || "")).replace(/</g, "\u2039").replace(/&lt;/g, "\u2039"); }

// What to tell the reader when the relay answered with an error status.
function httpErrText(status, text) {
    if (status === 401 || status === 403)
        return "The relay key is wrong. Check it in Settings.";
    if (status === 404)
        return "The relay doesn't have this. Check its address in Settings, or refresh the library.";
    if (status === 429)
        return "Too many requests. Wait a few seconds and try again.";
    // the relay's own messages are one plain line; a proxy's error page is HTML
    if (text && text.length < 160 && text.indexOf("<") < 0 && text.indexOf("{") < 0)
        return text;
    return "The relay had a problem (error " + status + "). Try again later.";
}

// Where a search hit is: "Long Sample, chapter 3, page 2", or without the title inside one book
function hitPlaceLabel(hit) {
    if (!hit)
        return "";
    var place = "hapter " + ((hit.ch || 0) + 1) + ", page " + ((hit.page || 0) + 1);  // missing fields must not print NaN
    return hit.title ? hit.title + ", c" + place : "C" + place;
}

// Case-insensitive substring filter over title+author for the library list. Pure; new array.
function filterBooks(books, q) {
    q = ("" + (q || "")).replace(/^\s+|\s+$/g, "").toLowerCase();  // no String.trim on Qt 4.7
    if (q === "")
        return books || [];
    return (books || []).filter(function (b) {
        var hay = ((b.title || "") + " " + (b.author || "")).toLowerCase();
        return hay.indexOf(q) >= 0;
    });
}

// The book to offer "Continue reading" for: the one with the newest progress, or null.
function continueBook(books) {
    var best = null, bestAt = -1;
    for (var i = 0; i < (books || []).length; i++) {
        var b = books[i];
        var at = b && b.progress ? b.progress.at || 0 : -1;
        if (at > bestAt) {
            bestAt = at;
            best = b;
        }
    }
    return best;
}

// Library ordering. "title" is what the relay already sends (case-insensitive); "recent" puts
// books with reading progress first, newest progress first, then the rest by title.
// Returns a new array; never mutates the input.
function sortBooks(books, mode) {
    var out = (books || []).slice();
    if (mode === "recent") {
        out.sort(function (a, b) {
            var pa = a && a.progress ? a.progress.at || 0 : -1;
            var pb = b && b.progress ? b.progress.at || 0 : -1;
            if (pa !== pb)
                return pb - pa;
            return ("" + (a.title || "")).toLowerCase() < ("" + (b.title || "")).toLowerCase() ? -1 : 1;
        });
    } else {
        out.sort(function (a, b) {
            var ta = ("" + (a.title || "")).toLowerCase(), tb = ("" + (b.title || "")).toLowerCase();
            return ta < tb ? -1 : (ta > tb ? 1 : 0);
        });
    }
    return out;
}
