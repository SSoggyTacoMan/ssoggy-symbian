# Sympress

An RSS and Dutch news reader for the Nokia N8 (Symbian Belle): a Qt Quick 1.1 phone app
(`phone/`) and a small Python relay (`relay/`) on your home network. Feeds need no JavaScript;
the relay fetches and cleans the article text, shrinks the pictures and keeps read and starred
state, so the phone stays fast and works offline with what it saved.

```mermaid
flowchart LR
  phone["N8: Sympress (Qt Quick 1.1)<br/>feeds · today · reader · stars<br/>offline cache"] -- "plain HTTP + JSON on the LAN<br/>long-poll /events (25 s)" --> relay["sympress-relay (Python 3.12+, aiohttp)<br/>feeds · extraction · images · SQLite"]
  relay -- "HTTPS · ETag / Last-Modified" --> feeds["RSS / Atom feeds"]
  relay -- "HTTPS · article pages (robots.txt respected)" --> pages["article HTML"]
```

**Status: relay and phone app built; nothing has run on an N8 yet.** The relay is tested with
pytest (no network) and was checked live against the Dutch preset feeds on 2026-12-25
([docs/VERIFY-LIVE.md](docs/VERIFY-LIVE.md)). The phone app's QML is checked by the Qt Quick
1.1 structural guard and shared `qmlcheck`, its JS is node-tested, and the real QML is rendered
on Qt 6 by the desktop UI harness. Those are three different levels of done:

| Area | Relay tests | Phone checks (local) | Compile-checked in CI | Rendered in the harness | Verified on an N8 |
|---|---|---|---|---|---|
| First day (no feeds), bundle from Vandaag | pytest (preset install idempotent, demo) | node + checks | workflow added, not yet run | `firstrun-01-no-feeds` … `firstrun-03-bundle-added` | untested |
| Frame-rate meter | none (phone only) | check_qml (off by default) | workflow added, not yet run | `firstrun-04-meter` | untested |
| Pairing / setup | pytest (TTL, single use, 5-try lockout, `/health`, demo) | node (`api`, `guards`) + check_qml/qmlcheck | workflow added, not yet run | `setup-01-empty`, `setup-02-wrong-code`, `setup-03-paired` | untested |
| Today / unread / today views | pytest (filters, cursor, counts) | node (`util`, `api`) + checks | workflow added, not yet run | `lists-01-unread`, `lists-02-today`, `lists-15-nothing-left` | untested |
| Feeds, add/rename/remove, presets | pytest (CRUD, discovery, preset install idempotent) | node + checks | workflow added, not yet run | `lists-04-feeds` … `lists-09-one-feed` | untested |
| Reader (extraction, sanitiser, images) | pytest (trafilatura, readability, paywall fallback, 30k cap) | node + checks | workflow added, not yet run | `reader-01-top` … `reader-08-summary` | untested |
| Podcast enclosure | pytest (audio range, demo) | node + checks | workflow added, not yet run | `reader-09-podcast` | untested |
| Starred / next unread | pytest (star transitions, starred view) | node + checks | workflow added, not yet run | `lists-10-starred`, `reader-07-next` | untested |
| Search (FTS5) | pytest | node + checks | workflow added, not yet run | `lists-13-search` | untested |
| Long-poll events + banner | pytest (wake, timeout, cleanup, shutdown) | node + checks | workflow added, not yet run | `lists-03-banner` | untested |
| Offline cache + pending read queue | phone cache tested in node (real SQLite) | node (`cache`, `util`) + checks | workflow added, not yet run | `offline-01-list` … `offline-05-disconnected-by-relay` | untested |
| Settings / OPML hint / disconnect | pytest (OPML round-trip, admin, unpair) | node + checks | workflow added, not yet run | `lists-11-more`, `lists-12-more-below` | untested |

`workflow added, not yet run` means the `.github/workflows/press-*.yml` files are in the branch
but have not run on GitHub yet (no push without the owner asking). Their steps were run in
Linux containers on 2026-12-26 (arm64, not GitHub's x86_64 runners): relay and node checks, and
the UI harness, all pass. [`tools/qt4run`](tools/qt4run/run.sh) also walks the whole app through
45 steps on Qt 4.8 against the demo relay, which the Qt 6 harness can't stand in for. The Qt 4.8 `qml4check` also passes locally (Podman, Ubuntu 18.04).
It compiles the QML with the engine closest to the phone's, but it is not CI and not the phone.
The hardware protocol is [docs/HARDWARE.md](docs/HARDWARE.md); only the owner fills in its N8
column.

## Layout

| Folder | What |
|---|---|
| [`relay/`](relay/README.md) | `sympress_relay`: conditional GETs + backoff, extraction, sanitiser, image proxy, SQLite, OPML, presets, demo mode, admin page, systemd/nginx files |
| [`phone/`](phone/) | The Symbian app: Qt Quick 1.1 QML, ES3 JS, `Sympress.pro` |
| [`tools/uiharness/`](tools/uiharness/run.py) | Runs the phone's real QML on Qt 6 with Symbian stand-ins against the demo relay; screenshots in `dist/ui/` |
| [`tools/qt4run/`](tools/qt4run/run.sh) | Walks the real app through on Qt 4.8 (the phone has 4.7.4); screenshots in `dist/qt4/` |
| [`docs/`](docs/) | [Protocol v1](docs/PROTOCOL.md), [live checks](docs/VERIFY-LIVE.md), [hardware protocol](docs/HARDWARE.md), [UI checklist](docs/UI-CHECKLIST.md), [performance budget](docs/PERFORMANCE.md), [roadmap](docs/ROADMAP.md) |

## Try it

1. **Relay, demo mode** (made-up feeds, no network):
   ```sh
   cd apps/press/relay
   uv sync --python 3.13 --frozen --no-install-project
   .venv/bin/python -m sympress_relay --demo      # http://<this computer>:8790/, code 123456
   ```
   Without `--demo` the first start prints a pairing code, and later codes are made on
   `http://<this computer>:8790/`. See [relay/README.md](relay/README.md) for settings and the
   optional TLS proxy.
2. **Checks**: from the repo root, `sh apps/press/run-checks.sh` (relay pytest + ruff, phone node
   tests, `check_qml.sh`, shared `qmlcheck`, and the UI harness when PySide6 is installed).
3. **UI on a computer**: add `PySide6-Essentials` to `relay/.venv`, then
   `relay/.venv/bin/python tools/uiharness/run.py --scenario all` and open `dist/ui/`.
4. **On the N8**: install the `.sis` from the `press / Build .sis` workflow artifact (self-signed,
   test UID `0xE59E5501`), open Sympress, enter the relay's address and the 6-digit code (or
   switch on "Dit is een demo-relay" with code `123456`). After pairing, the Feeds tab offers
   the Dutch media bundle when no feeds are installed.

## Relay and phone in short

- **Feeds**: add any RSS/Atom/RDF URL (or a web page that links a feed), remove, rename, enable/
  disable, and install the Dutch preset bundle (`presets/nl-news.json`, 11 feeds; checked live).
- **Reading**: the relay extracts full text when the feed only has a summary, follows
  `robots.txt`, respects consent and paywall markers, and falls back to the feed's summary with
  the reason shown in Dutch ("Samenvatting. De site vraagt eerst om cookies."). The sanitiser
  writes its own small markup (`b i u br a p • quote h1–h3 [[img:N]]`), capped at 30,000 chars.
- **Pictures**: cached by SHA-256 of the source, raster only (JPEG/PNG/WebP/GIF), resized to
  360/720/1024 wide as JPEG, never SVG, source capped at 5 MB.
- **Offline**: the phone keeps the last unread/today/starred/feeds lists and up to 50 article
  texts (2 MB) in QML LocalStorage; opens straight into that cache offline; queues read/star
  changes and flushes them when the relay answers again.
- **Events**: long-poll `/events` (25 s hold, 32 s phone timeout) gives `entries.new` (banner
  "N nieuwe artikelen"), `counts.changed` and `feed.error`; the relay's background refresh only
  runs while a phone was seen in the last 15 minutes and each feed at most once a minute.
- **Security**: private/loopback addresses are refused on every hop and after redirects (unless
  `SYMPRESS_ALLOW_PRIVATE=1` for tests); the token is stored hashed; logs hold feed numbers and
  counts only; no secrets or reading data in git.
- **v1.1 shipped in the same tree**: OPML import/export (phone API + admin page), podcast
  enclosure playback, FTS5 search, "Volgende ongelezen", feed discovery from an HTML page.

## Not done / not verified

- **Nothing has run on an N8.** Layout, Belle theme/fonts, heap, start time and battery still
  need the owner's hardware pass; [docs/HARDWARE.md](docs/HARDWARE.md) has the protocol/table.
- **CI not run yet**: the `press-tests`, `press-ui-tests` and `press-build-sis` workflows are in
  `.github/workflows/`, plus `press` in `phone-qml4check.yml`. No push/PR or Windows build was
  made (owner decides). The `.sis` build is artifact-only and not in `store-release.yml`;
  Symstore has no `sympress` catalog entry until the owner approves a release.
- **No deploy workflow**; `relay/deploy/` has the systemd unit and an optional nginx TLS block,
  neither applied anywhere.
- **TLS to a relay**: whether the N8/Qt 4.7 accepts a self-signed certificate is untested; see
  [relay/deploy/README.md](relay/deploy/README.md) and the H5 row in HARDWARE.md.
- Folder/tag support, swipe actions, custom smart folders and push notifications are not built
  (the plan puts them in v1.2 or marks them unnecessary on the N8).

## Dependencies and licenses

Sympress is MIT ([LICENSE](LICENSE)). Relay dependencies all allow MIT use: aiohttp
(Apache-2.0), feedparser (BSD-2-Clause), trafilatura (Apache-2.0), readability-lxml
(Apache-2.0), lxml (BSD-3-Clause), Pillow (MIT-CMU), defusedxml (PSF), sentry-sdk (MIT). Two
transitive packages are weak copyleft: chardet (LGPL) and certifi (MPL-2.0); pip installs them
and they are not vendored in this repo. The phone app has no third-party code.

## Checks run (2026-12-26, local)

- relay `pytest -q`: **130 passed**, 6 warnings; `ruff` clean.
- phone node tests: **39 passed** (api 9, cache 6, guards 8, util 16).
- `sh phone/tools/check_qml.sh`: ok (23 QML, 8 JS files).
- `qmlcheck.py phone/qml`: 23 QML files, 1160 scripts, OK.
- UI harness `--scenario all`: **36 screenshots** in `dist/ui/`, 0 QML errors.
- `tools/qml4check/run.sh press` (Qt 4.8 in Podman): 0 compile errors. Its 4 run-time messages
  come from the check's stand-ins (no `pageStack` or `Audio` internals).
- `tools/qt4run/run.sh` (Qt 4.8 in Podman, demo relay): 45 steps, 0 warnings from the app.
- `main.cpp`, `Sympress.pro` and `app.qrc` build with Qt 4.8 (release and `CONFIG+=dev`); the
  release binary has no `E:\Data` path.
