# Symao3 quality notes (2026-12-12)

What "verified" means for this app, and what is still open. Written after the
2026-12-12 improvement pass (branch `quality/continuous-all-apps`).

## Verification ladder actually climbed

| Level | Evidence |
|---|---|
| Relay unit/integration tests | `cd apps/ao3/relay && .venv/bin/python -m pytest -q` → 48 passed (Sentry payload carries no private data, auth, path traversal, zip-bomb, entity bomb, progress, bookmarks, search incl. global /v1/search, cover incl. inline base64, rate limits 429 (upload + global search), page-size param, word counts, upload page) |
| Relay lint/byte-compile | `ruff check ao3relay tests` clean; `python -m compileall` clean; both in `ao3-relay-tests.yml` |
| Relay smoke over HTTP | ran `python -m ao3relay` locally (2026-12-12, again after all changes): health open, library 403 without key, upload, library, book info, page w/ prev-next, in-book + global search, progress POST, bookmark POST, cover inline base64, rechunk (pages re-paged, progress+bookmarks reset), delete -> 404 — all as expected |
| Phone JS unit tests | `node --test apps/ao3/phone/tests/*.test.js` → 25 passed (URLs, labels, base64 round-trip incl. 1-2 byte tails, font clamp, continue-at, ETA estimate, progress fractions, book stats, library sort, library filter, bookmark labels) |
| Phone QML structure | `sh apps/ao3/phone/tools/check_qml.sh` ok (Qt Quick 1.1 imports only, ES3-only JS, qrc complete both ways) |
| Phone QML compiles on Qt 4.8 | `ao3` is in `tools/qml4check` and `phone-qml4check.yml`; its stand-ins now have Belle's real component members. **Until 2026-12-26 the app could not start on a phone**: four pages set `title:`, which `Page` lacks, and the search field used `onAccepted`, which `TextField` lacks. Fixed; never run on an N8. |
| Phone UI rendered | `tools/uiharness/run.py --scenario all` (and `--theme light`, `--theme sepia`): 5 scenarios (library, book incl. re-page flow, reader incl. page scrubber + next-page prefetch, settings, search), 0 QML errors; reader page-turn via edge tap, the "~min left" label and the local page cache checked in-page; progress write-back, "Start over", re-chunk resets and the page-cache clear verified by HTTP calls from outside the app. Screenshots visually inspected |
| Relay performance | meta sidecar (`<id>.meta.json`) keeps `list`/`book_info`/progress/bookmark/cover off the multi-MB book JSON (0.24–0.40 ms/call on a 9.6 MB fixture); parsed-book LRU makes page turns 0.012 ms/call warm; `plain_text` memoized for search |
| .sis packaging | `ao3-build-sis.yml` (Windows runner, pinned SDK layer by sha256) produces a `Symao3.sis` artifact — builds (last checked 2026-12-26, with certificate pinning); never installed on a phone, and deliberately not in `store-release.yml` |

## Not verified

- **Nothing has run on an N8.** Qt 4.7.4 quirks (e.g. whether `Image` accepts `data:` URIs on
  Belle — the app hides the cover on `Image.Error`, so worst case is no cover), TLS to the
  self-signed relay cert (the app pins it on first use since 2026-12-25, `phone/src/pinning.h`;
  tested on desktop Qt 4.8 only),
  and real font metrics are all unproven. The hardware pass now has a written protocol with a
  results table: [HARDWARE.md](HARDWARE.md) — 16 rows, all "untested".
- The harness is Qt 6 with stand-ins, not the phone (Belle theme, fonts, Qt 4.7 parser differ).
- `workpage.py` (AO3 work-page scraping) is still fixture-only and unused by the API — by
  design, since the relay never contacts AO3 (see README "Why EPUB upload").

## Deliberate non-goals (decision points for the owner)

- No scraping of AO3: EPUB upload only, per robots.txt/ToS caution and the draft
  `docs/AO3-SUPPORT-REQUEST.md` (not sent).
- Upload rate limit is in-memory per process (a restart resets it) and per key; nginx adds
  `limit_req` in front (`relay/deploy/nginx-ao3.conf`).
- The `.sis` is self-signed with a test UID (0xE5A03001); publishing through Symstore needs a
  catalog entry and a real UID decision.
