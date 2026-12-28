# Roadmap

Status words are kept apart on purpose: **compile-checked in CI**, **rendered in the desktop
harness**, **verified on an N8**. Only the owner fills in the hardware table
([HARDWARE.md](HARDWARE.md)).

## Done — Phase A: live checks + fixtures

- Live feed checks on 2026-12-25 from the Mac: 11 preset feeds in
  `relay/presets/nl-news.json` verified alive with item counts and text behaviour; dead or
  unusable candidates listed; extraction thresholds, paywall/consent findings, icon and image
  facts answered in [VERIFY-LIVE.md](VERIFY-LIVE.md).
- `tests/fixtures/fake_feeds.py` (RSS, Atom, RDF, malformed XML, article pages, paywall and
  JS-only stubs, images, ETag/304, 404/500, slow response) and [PROTOCOL.md](PROTOCOL.md) v1,
  compared against the relay's routes by a test.
- Branch `sympress/mvp`, app skeleton and [CLAUDE.md](../CLAUDE.md).

**Gate A:** presets verified, extraction approach decided with evidence (trafilatura primary,
readability fallback, feed summary fallback with reason).

## Done — Phase B: relay MVP

- `sympress_relay` (Python 3.12+, aiohttp, feedparser, trafilatura/readability, Pillow, SQLite
  with FTS5): feed CRUD and discovery, conditional GET + per-feed backoff, SSRF guard on every
  hop and after redirects, robots.txt, extraction with fallbacks and reasons, own-markup
  sanitiser (30k cap), image proxy and resize/dedupe, prefetch/read/star state, views and
  cursor paging, bulk read, events long-poll with shutdown wake-up, OPML import/export, preset
  bundle install, admin page + pairing codes/devices/revoke, demo mode with ~40 made-up Dutch
  entries, images and a podcast.
- Tests: **149 passed** (`pytest -q`, no network), ruff clean, redaction sweep, compileall.
- Live Gate B recorded in [VERIFY-LIVE.md](VERIFY-LIVE.md): the 11-feed bundle installed in one
  go (480 entries, no errors), two articles per feed opened with pictures, a podcast fetched
  through the relay, search answered.
- Ops docs: [relay/README.md](../relay/README.md), systemd unit, nginx TLS block (running
  on a1 since 2026-12-26; no deploy workflow).

## Done — Phase C: phone MVP + v1.1 features

- Phone app (Qt Quick 1.1, ES3 JS, `Sympress.pro` version 0.1.0, UID `0xE59E5501`, heap cap
  32 MB): Setup/Pairing, Vandaag (unread/today views, day headings, long-poll banner, refresh,
  mark all read), Feeds (add by URL or discovery, rename, refresh, remove, preset bundle with
  progress), Entries per feed, Reader (sanitised rich text, lead image, image toggle, text
  size, star, open in browser, next unread, source/reason note, mark unread, podcast play/pause
  and open in phone player), Sterren, Meer/Search (FTS5), settings (pictures, refresh on open,
  prefetch, Lite mode, text size, OPML hint, clear cache, disconnect, about). Setup also takes a
  name for the phone, and on a relay without feeds Vandaag offers "Nederlandse media toevoegen".
- Frame-rate meter for the hardware pass (plan §5.3): Meer → "Meet beeldsnelheid" shows frames per
  second and the longest wait between two. Off by default, and nothing runs while it is off.
- Offline cache in QML LocalStorage (chosen in C2 over a C++ E:\ helper: no C++ code, atomic
  SQLite writes, private to the app): lists, feeds, article texts (50 / 2 MB cap), pending
  read/star queue flushed on reconnect, offline badge and queued retry loop.
- JS tests: **39 node tests** (api 9, cache 6, guards 8, util 16); `check_qml.sh` ok (23 QML,
  8 JS); shared `qmlcheck.py` OK (23 QML, 1160 scripts).
- Desktop UI harness (`tools/uiharness/run.py`): real QML on Qt 6 with Symbian stand-ins
  against `sympress_relay --demo`: **5 scenarios, 36 screenshots** in `dist/ui/`, 0 QML errors.
  It also fails on a button label or setting title that is cut off.
  `--scenario all` now isolates each scenario in its own process (Qt's LocalStorage path is
  per-process).
- Docs: [UI-CHECKLIST.md](UI-CHECKLIST.md), [PERFORMANCE.md](PERFORMANCE.md),
  [HARDWARE.md](HARDWARE.md), [README](../README.md), `run-checks.sh`; monorepo integration:
  `press-tests.yml`, `press-ui-tests.yml`, `press-build-sis.yml`, `phone-qml4check.yml` matrix,
  `run-all-checks.sh`, SonarCloud exclusions, root README row, MIT license.

- 2026-12-26: `tools/qml4check` (Qt 4.8) run for the first time, in Podman. It found one QML file
  the phone's engine would likely have refused (`Prompt.qml`); fixed, now 0 errors. The steps of
  `press-tests.yml` and `press-ui-tests.yml` were run in Linux containers (arm64).

- 2026-12-26: `tools/qt4run` walks the real app through 45 steps on Qt 4.8. It found four bugs
  the Qt 6 harness had missed, all fixed and guarded:
  - an HTTP error answer lost its text at the end, and a 400 also its status, so "this is not a
    feed" looked like "no connection" (`js/api.js` keeps both while the answer comes in);
  - a `null` in a `property variant` reads as `undefined`, so the reader showed its buttons and
    podcast box before the article was there (`check_qml.sh` now refuses `null` comparisons in QML);
  - wrapped texts were cut to one line, among them the pairing explanation and errors (`PlainText`
    only elides single lines; the walk fails on cut-off text);
  - a binding loop when "Volgende ongelezen" replaced the article.

- 2026-12-26: a CodeRabbit pass on the code of PR #60 (its automatic PR review skips more than 100
  files) led to these fixes, each with a test:
  - disconnecting while a read mark was being sent left the queue stuck after pairing again;
  - a page read slowly could overwrite newer feed text, or fail with an error if the feed was removed;
  - a removed feed's number could be given to a new feed;
  - without a relay key, a web page elsewhere could read the pairing page through DNS rebinding;
  - a stalled podcast download was never ended, and a page sent compressed hid its paywall flag;
  - a relay running as a service printed pairing codes into the journal; error reports and nginx's
    error log could quote addresses.

- 2026-12-26: a second quality pass, mostly on what the public relay opened up. Each fix has a test:
  - a numbered list with many empty items held a CPU for minutes; long feeds were read whole to keep 100 entries;
  - one unreadable database ended the daily cleanup; never used accounts could keep the relay full for a day;
  - pictures had no ceiling per account on a shared server; a stream had no end; error logs could quote addresses;
  - every account fetched every feed for itself, now one download is shared;
  - on the phone: links were dark blue on black, a new account said "all caught up" before its first articles,
    and a relay that was gone could not be left.

**Gate C (pending):** the `.sis` builds in CI; the N8 pass needs the owner: fill in HARDWARE.md
(cold start ≤ 3.5 s, heap ≤ 20 MB, battery, TLS question).

## Pending / blocked on the owner

1. **First N8 pass** — install Sympress (Symstore or the `.sis`), pair with a real relay, read 3
   Dutch feeds online/offline, image toggle, stars, long-poll banner, memory + start time; fill in
   [HARDWARE.md](HARDWARE.md) rows H1–H24 including the stock-Reborn TLS question (H5).
2. **Update over an installed copy** — check that a second store build installs over the first.
3. **First start on the N8** — H0 in HARDWARE.md: install from Symstore, type nothing, news appears.

## Open decisions for the owner (current default in brackets)

- Public relay limits: 200 phones, 40 feeds each, 30 days / 100 articles per feed [default on a1].
- Retention: 60 days / 300 unstarred items per feed [default from plan].
- Background refresh cadence while a phone is in use: 15 min [default], configurable via
  `SYMPRESS_REFRESH_MINUTES`.
- Preset bundle selection: 11 live feeds (NOS Nieuws/Sport/Tech/Economie, NU.nl, Tweakers, RTL
  Nieuws, AD, De Telegraaf, NRC, Security.NL), DPG sites show summaries because of cookie walls
  [default from VERIFY-LIVE.md; change addresses only after a live check and date record].
- Phone cache location: QML LocalStorage [default] vs C++ E:\ cache files [not needed].

## Later (plan v1.2, only if asked)

- Folders/tags, custom smart folders, swipe actions, curated extra preset bundles (tech, sport,
  regional), image cache eviction limits beyond the phone's cache.
- Push notifications are not planned on the N8 (no background service); the in-app banner and
  unread badge are the answer.
