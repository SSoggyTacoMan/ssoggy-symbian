# Symao3

Read fanfiction from [Archive of Our Own](https://archiveofourown.org) on a Nokia N8 (Symbian Belle). **Status: relay plus a phone app (Qt Quick 1.1); neither has run on an N8 yet.**

## What exists

```
you, in a browser: AO3 "Download > EPUB"  --upload-->  ao3relay (Python, on a1 or your computer)
                                                          |  renders each chapter into phone-sized chunks
phone app (Qt Quick 1.1)  <--plain JSON over TLS 1.0-1.2, key-protected--  ao3relay
```

- **Why EPUB upload, not scraping.** AO3 has no API, its `robots.txt` forbids `/downloads/`, search and autocomplete for bots,
  and a plain-User-Agent fetch got HTTP 429 ("our systems think you may be a robot"). So the relay never contacts AO3: you
  download an EPUB yourself with AO3's own button and upload it. Findings: [relay/spike/M0-FINDINGS.md](relay/spike/M0-FINDINGS.md).
- **Relay** ([relay/](relay)): EPUB import (zip-bomb limits, cover extraction), text rendering for the phone, reading
  progress, in-book search, and a small JSON API:
  - `POST /v1/upload?chars=<1000..20000>` — import an EPUB (page size optional, default 5000 chars); rate-limited
    to one upload per 5 s per key (HTTP 429)
  - `POST /v1/book/<id>/rechunk?chars=<1000..20000>` — re-page an existing book at a new page size without
    re-uploading (book keeps its id; progress/bookmarks reset because page numbers move); rate-limited like uploads
  - `GET /v1/library` — books with chapter/page/word counts, cover MIME, and last reading position
  - `GET /v1/book/<id>` — metadata, TOC with page counts, cover, progress, word count
  - `GET /v1/book/<id>/ch/<n>?page=<k>` — one page of rendered text with prev/next links and the
    book's total pages/words (the phone shows a "~N min left" estimate)
  - `GET /v1/book/<id>/cover` (`?inline=1` for a base64 JSON form QML Image can use) — cover image
  - `GET /v1/book/<id>/search?q=<text>` — case-insensitive search over all pages, with snippets
  - `GET /v1/search?q=<text>` — the same across every book in the library (results carry book id/title); rate-limited to one per 2 s per key (it scans every page)
  - `POST /v1/book/<id>/progress` `{"ch":n,"page":k}` — remember where the reader stopped
  - `POST /v1/book/<id>/bookmark` `{"ch":n,"page":k,"note":"…"}` / `DELETE /v1/book/<id>/bookmark/<i>` —
    bookmarks (max 50/book, note ≤120 chars), listed in `/v1/book/<id>`, removed with the book
  - `DELETE /v1/book/<id>` — remove the book, its cover and its progress
  - `GET /v1/health` — open; every other `/v1/` path needs the `X-Relay-Key` header
- **Phone app** ([phone/](phone)): pure-QML Qt Quick 1.1 reader.
  - Library: covers, author and word count, where you are in each book, a "Continue reading" row, sort by title or
    last read, and a search box that filters titles and authors and also looks inside every book (`/v1/search`).
    Hold a book to remove it.
  - Book page: cover, length, "Start reading" / "Continue reading", chapter list and bookmarks (hold one to delete
    it). "Start over" and "Change page length" are in its menu.
  - Reader: previous/next buttons, page turns by tapping an edge or with the volume keys, a slider over the whole
    book, time left, chapter list, in-book search, bookmarks (menu or camera key) and text size. The next page is
    fetched ahead. Pages you've read are saved on the phone and never go stale (a book's id is the hash of its EPUB),
    so rereading works offline.
  - Settings: relay address and key, dark/light/sepia theme, page length. They are stored in QML LocalStorage and the
    key is only ever sent as a header.

  JS logic lives in `qml/js/Api.js` and is
  unit-tested with node (`node --test phone/tests/*.test.js`); `sh phone/tools/check_qml.sh` checks Qt Quick 1.1
  imports, ES3-only syntax and qrc completeness; `ao3` is in the Qt 4.8 `qml4check` matrix; and
  [tools/uiharness/run.py](tools/uiharness/run.py) renders the real QML on Qt 6 against the real relay seeded with
  test EPUBs (screenshots in `dist/ui*/`, fails on any QML error) — run it with
  `relay/.venv/bin/python tools/uiharness/run.py --scenario all [--theme light|sepia --out dist/ui-light]` after
  `uv pip install --python relay/.venv/bin/python PySide6-Essentials`.
  `ao3-phone-tests.yml` runs all of these in CI.
- **Deploy** ([relay/deploy/](relay/deploy/README.md)): systemd unit and nginx block for a1, plus an automatic deploy
  from GitHub Actions once set up.

## Hardware

The N8 test protocol with a results table is [docs/HARDWARE.md](docs/HARDWARE.md) — no row has been
run on an N8 yet. Current status per row is *rendered in the Qt 6 harness* / *compile-checked in CI*
at best, never "verified on N8".

## Not done / not verified

- Nothing has run on an N8: the phone app is compile-checked by `qml4check` in CI, rendered in the Qt 6 harness
  (not the phone: Belle theme, fonts and Qt 4.7 quirks differ), and its JS is node-tested — but it has never run
  on the hardware. The relay has not been deployed to a1.
- `ao3-build-sis.yml` builds a self-signed `Symao3.sis` on a Windows runner (same pinned-SDK toolchain as the
  other apps). A push build on `main` is published in the store release, and Symstore lists Symao3.
  The app has not run on a phone yet.
- `ao3relay/workpage.py` (parses an AO3 work *page*) is checked only against a hand-written fixture; it is not used by the API.

## Run the relay locally

```sh
cd relay
export AO3RELAY_KEY=$(openssl rand -hex 16)
uv run --python 3.13 --with defusedxml --with aiohttp python -m ao3relay   # 127.0.0.1:8803
curl -H "X-Relay-Key: $AO3RELAY_KEY" --data-binary @fic.epub http://127.0.0.1:8803/v1/upload
```

Tests: `cd relay && uv run --python 3.13 --with defusedxml --with aiohttp --with pytest pytest -q`

Performance notes (measured on a 9.6 MB book JSON, 60 chapters × 40 pages): `list()` and
`book_info`/`progress`/`bookmark`/`cover` read a tiny `<id>.meta.json` sidecar instead of parsing
the chunk-heavy book JSON (0.24 ms vs ~13 ms per call), and page turns hit a small in-memory LRU
of parsed books keyed by (mtime, size) — 0.012 ms per `get()` after warm-up. Search memoizes the
plain-text rendering of chunks (lru_cache, 2048 entries).

Run every local check at once: `sh apps/ao3/run-checks.sh` (relay pytest + ruff, phone node tests,
check_qml, shared qmlcheck guards, UI harness in all three themes when PySide6 is in the relay venv).

Test counts (local run, 2026-12-12; relay 2026-12-25): relay **48 passed** (+ `ruff check` clean), phone JS **25 node
tests**, `sh phone/tools/check_qml.sh` ok, UI harness 5 scenarios × 3 themes with **0 QML errors**
(9 screenshots per theme into `dist/ui*/`, gitignored).
