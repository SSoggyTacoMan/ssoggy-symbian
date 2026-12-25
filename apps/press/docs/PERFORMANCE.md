# Performance budget (N8, 680 MHz ARM11)

Status words are exact: *compile-checked*, *rendered* (UI harness), **not verified on N8**.
Budgets are limits to stay under, not measurements; device numbers come only from the owner's
N8 run (rows H22–H24 in [HARDWARE.md](HARDWARE.md)).

## Budget

- **Heap cap 32 MB** (`TARGET.EPOCHEAPSIZE = 0x40000 0x2000000` in `phone/Sympress.pro`), in line
  with the plan's ≤ 20 MB steady target.
- **Cold start ≤ 3.5 s to the cached Today list**: `Client.load()` reads the saved lists,
  counts and feed list from QML LocalStorage during `Component.onCompleted` *before* the first
  network request; `main.qml` calls `goHome()` (or `goSetup()`) immediately and starts the
  network sync on a 50 ms timer.
- **At most 100 rows** in a list (`LIST_LIMIT = 100` in `js/util.js`; relay caps `limit` at 100).
  The relay keeps the newest 100 entries per fetch and trims older unstarred entries
  (retention 60 days / 300 items by default, configurable).
- **Reader memory**: article text is capped at 30,000 chars on the relay; on the phone the text
  is split into blocks (`js/util.js`) and shown through one `ListView`, so only visible blocks
  get laid out. A reader page with 800 words + 1 image should render ≤ 400 ms.
- **Pictures**: every `Image` sets `sourceSize` to its display size and `asynchronous: true`; the
  relay serves pre-shrunk JPEGs at 360/720/1024 wide (5–21 KB for 360 px in the live checks), so
  the phone never decodes a full-size news photo. A failed image shows nothing; it is not an
  error. Lead image and inline pictures are gated by the "Toon afbeeldingen" setting (default on).
- **List delegates stay flat**: `EntryRow.qml` has no `Loader`, `Timer`, `Behavior`, `clip` or
  network image; fixed height 116 px; `EntryList` uses `cacheBuffer: 232` (two rows) and a
  section header per day. Guarded by `phone/tools/check_qml.sh`.
- **Lite mode default on** ("Minder animatie"): the only animation in the UI is the Today
  banner's `Behavior on height`, gated by `!client.liteMode`; the guard fails ungated
  animations. The one exception is the frame meter below, which only exists while switched on. Page push/pop animation is also switched off by `client.liteMode` in `main.qml`.
- **Phone cache** (`js/cache.js`, QML LocalStorage / SQLite): at most 50 articles and 2,000,000
  characters of article text; one article max 60,000 characters; least-recently-used unstarred
  texts are trimmed first; starred texts last. A write failure (full or broken storage) falls
  back to running without cache instead of breaking the app.
- **Network**: normal requests 15 s timeout; adding a feed 45 s (the relay fetches it first);
  long-poll `/events` relay hold 25 s, phone watchdog 32 s; one long-poll only while the app is
  in the foreground (`Qt.application.active`), stopped when backgrounded; retry backoff 2 s,
  5 s, 15 s, then 60 s, offline badge after 3 failures.
- **Prefetch**: the newest 20 unread and up to 25 starred article bodies are fetched one at a
  time, 400 ms apart, only when the phone is active and online, so opening an article usually
  hits the local cache.
- **Relay**: at most 4 concurrent fetches (`MAX_CONCURRENT = 4`), at most one fetch of a feed per
  60 s (`MANUAL_INTERVAL = 60`), per-feed backoff 15 min → 1 h → 6 h → 24 h; background refresh
  cadence 15 min (`SYMPRESS_REFRESH_MINUTES`) and only while a phone made a request in the last
  15 min (`ACTIVE_WINDOW = 15 * 60`). Size caps: 2 MB feed, 4 MB article page, 5 MB image source.
- **Search**: SQLite FTS5 over title, summary and cached article text (phone asks only on demand
  from the Search page; the relay caps results).

## Checks

- `sh phone/tools/check_qml.sh` — Qt Quick 1.1 imports, ES3-only syntax, qrc completeness,
  Lite-mode gates, flat `EntryRow`, every `Image` has `sourceSize`, no `XMLHttpRequest` outside
  `api.js`, no `PATCH`/`PUT`.
- `python3 apps/spotify/phone/tools/qmlcheck.py phone/qml` — shared ES5+/ES6, remote text,
  `sourceSize` guards.
- `node --test phone/tests/*.test.js` — JS logic, cache trimming with a real SQLite, guards.
- `relay/.venv/bin/python tools/uiharness/run.py --scenario all` — renders every screen on Qt 6
  against the demo relay and fails on any QML error (screenshots in `dist/ui/`).
- Relay: `cd relay && .venv/bin/python -m pytest -q` (130 passed on 2026-12-26).

## Measuring on the phone

Meer → "Meet beeldsnelheid" shows a counter at the top: frames per second, and the longest wait
between two frames in the last second. It moves a small dot to have something to draw, so leave it
off for the battery test (H24). The number is what the UI thread manages to animate, which is what
scrolling competes with. Plan targets: 30 fps while scrolling 100 entries.

## Not measured yet

Nothing has been measured on an N8. The plan's numbers (≤ 3.5 s cold start, ≤ 20 MB heap steady,
30 fps scrolling 100 entries, reader ≤ 400 ms) become measurements only after the owner runs H6
and H22–H24 in [HARDWARE.md](HARDWARE.md) and records them there.
