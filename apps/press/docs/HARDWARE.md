# Hardware test protocol (N8)

One table; the owner fills the **N8 result** column. Agents never mark a row pass. Status words
are exact: *compile-checked* (CI `.sis` build via `press-build-sis.yml`, not run yet), *rendered*
(desktop UI harness on Qt 6 — `tools/uiharness/run.py`), **not verified on N8**.

As of 2026-12-25 **no row has been run on an N8**: the phone app is rendered in the harness and
its JS is node-tested, the relay is pytest-covered and live-checked against the feed presets, but
nothing has run on hardware. Test rig: the `Sympress.sis` from the `press / Build .sis` workflow
artifact (self-signed, test UID 0xE59E5501), Symbian Belle (N8, Reborn CFW). Relay side: run
`sympress_relay` on the computer or a small always-on machine
([../relay/README.md](../relay/README.md)); the phone needs the relay's address and the 6-digit
pairing code from the relay's page (`http://<host>:8790/`), or `--demo` mode with code `123456`.

Before starting, note the relay's first start in a terminal prints the pairing code; later codes (and the
first one when the relay runs as a service) are made on the relay page and work once for 5 minutes. A phone counts as "in use" for background refresh
for 15 minutes after its last request.

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H1 | Install + first launch | Install the `.sis`, open Sympress | "Verbinden…", then the lists (H0); no crash | untested | | |
| H2 | Pairing validation | After H0: Meer → "Wis mijn gegevens" opens the form for your own relay. Tap "Koppel" empty; then bad address `127.0.0.1:1`; then wrong code with the real relay address | Dutch messages: "Vul het adres van de relay in." / "Vul de code van 6 cijfers in." / "De relay is niet bereikbaar." / "Deze code klopt niet." | untested | | |
| H3 | Pair with demo relay | Start `--demo`, enter the relay address, switch "Dit is een demo-relay" (code fills 123456), tap "Koppel" | Toast "Gekoppeld met …"; home opens on Vandaag with 20+ unread articles; header shows "bijgewerkt om HH:MM" | untested | | |
| H4 | Pair with real relay | Start the relay with the Dutch bundle preset, enter the pairing code within 5 min | Same as H3; relaunch stays paired and opens on the saved list before the network answers | untested | | |
| H0 | First start from Symstore | Install Sympress from Symstore on Wi-Fi and open it, typing nothing | "Verbinden…", then Vandaag fills with Dutch news within a minute (while the list is still empty it says "De eerste artikelen komen eraan", not "Je bent helemaal bij"); after a restart the same feeds and read marks | untested | | stock / Reborn |
| H5 | TLS to the relay | Covered by H0: the app trusts the certificate it carries. Also play a podcast (it comes over plain HTTP), and in an article with a link check the link reads well | H0 works without installing any certificate; the podcast plays; links are light blue | untested | | stock / Reborn |
| H6 | Today list scrolling | On Vandaag / Ongelezen scroll through 30–100 entries; switch Ongelezen ↔ Vandaag | Rows are readable, no clipping, day headings show Vandaag/Gisteren/date; badge and view switch work. With Meer → "Meet beeldsnelheid" on: note the fps and longest wait while scrolling (target 30 fps), then switch it off | untested | | |
| H7 | Install Dutch presets | On a relay without feeds, Vandaag shows "Nog geen feeds"; tap "Nederlandse media toevoegen" (or Feeds → "N feeds toevoegen") | Header shows progress "x van y opgehaald…"; feeds appear one by one with titles and icons; suggestion disappears when done | untested | | |
| H8 | Per-feed list + mark all read | Tap a feed; tap the all-read icon; confirm "Ja" | Feed's entries list newest first; after confirm the list empties with "Alles is gelezen." | untested | | |
| H9 | Add feed by URL | Tap + on Feeds, enter a live feed URL (e.g. one from `docs/VERIFY-LIVE.md`); also enter a non-feed URL and an HTML page that names a feed | Live feed adds and loads; non-feed says "Op dit adres staat geen RSS- of Atom-feed."; HTML page adds the feed it names | untested | | |
| H10 | Rename + long-press menu | Long-press a feed → "Andere naam", rename; long-press again → refresh; long-press → "Verwijder" confirm | Rename shows in Feeds and entries; refresh fetches; delete asks, then removes the feed (starred stay under the old feed name) | untested | | |
| H11 | Open articles from 3 feeds | Open an article from NOS (full in feed), Security.NL (extracts page) and NU.nl (cookie wall) | NOS/Security show "Volledig artikel"; NU.nl shows "Samenvatting. De site vraagt eerst om cookies."; all have "Open in browser" opening the original | untested | | |
| H12 | Reader text size + images | In the reader tap A−/A+; toggle "Verberg afbeeldingen" in the reader menu and Settings | Text resizes immediately and persists after restart; lead image and inline pictures show/hide; hidden pictures take no space and fail silently | untested | | |
| H13 | Star / unstar | Tap the star in a list row and in the reader | Star fills; Sterren tab lists it (works after relay is off); unstar removes it from Sterren | untested | | |
| H14 | Next unread + mark unread | In the reader use "Volgende ongelezen"; use the reader menu "Markeer als ongelezen" | Next opens the next unread article; marking unread returns it to unread counts and list | untested | | |
| H15 | Search | Meer → Zoeken, type a word from a title/text, tap Zoeken | Results list shows matching entries; a nonsense query shows "Niets gevonden" | untested | | |
| H16 | Podcast | Open the podcast entry, tap "Afspelen"; pause; try "Open in speler" | Button toggles Afspelen/Pauze with elapsed time; playback continues after leaving the reader; "Open in speler" opens the phone player with the relay's signed audio URL | untested | | |
| H17 | Long-poll banner | With the demo relay running (12 s fake article), stay on the unread list top or scroll down | Header/list gets "1 nieuw artikel" banner without jumping the list; tapping it reloads and shows the new article on top | untested | | |
| H18 | Relay off → offline cache | Turn the relay off (or airplane mode); relaunch the app | Opens straight into the saved list; header says "offline — bijgewerkt om HH:MM"; saved article opens from cache; unsaved article says "Dit artikel staat nog niet op de telefoon."; counts and stars still change | untested | | |
| H19 | Back online → queue flushes | While offline mark an article read and star it, then turn the relay back on | Within the retry loop the app returns online; the relay has `read: true` and `starred: true` for that article; new entries banner appears | untested | | |
| H20 | Disconnect device | Meer → "Ontkoppel dit apparaat" → confirm | Returns to Setup, lists and token wiped, saved articles cleared; the relay no longer knows the token | untested | | |
| H21 | Device revoked on the relay | On the relay page revoke the phone, then use the app | App returns to Setup with "Deze telefoon is ontkoppeld. Koppel hem opnieuw." | untested | | |
| H22 | Cold / warm start time | Stop the app, launch; record time until the cached Vandaag list is shown; repeat warm | Target ≤ 3.5 s cold to cached list (budget in [PERFORMANCE.md](PERFORMANCE.md)) | untested | | |
| H23 | Memory after 10 min | Read several articles, switch tabs, search, leave running 10 min; check Taskman memory | Target ≤ 20 MB heap steady; no growth trend, no crash (budget in [PERFORMANCE.md](PERFORMANCE.md)) | untested | | |
| H24 | Battery estimate | Use for a normal reading session and idle with the app in front / background | Long-poll only while in front; no wakeups while background; record battery estimate | untested | | |

## How to run the demo relay for H3/H17

```sh
cd apps/press/relay
.venv/bin/python -m sympress_relay --demo --host 0.0.0.0 --port 8790
```

On the phone's Setup page enter the computer's LAN address (e.g. `192.168.1.10:8790`), switch
"Dit is een demo-relay" on, tap "Koppel". Demo pairing always accepts the code `123456`. A fake
`entries.new` arrives every `SYMPRESS_DEMO_EVENT_SECONDS` (default 60 s; the UI harness uses 12 s
for its lists scenario).

## What the desktop checks already prove

- Relay: `pytest` covers parsing, conditional GET/backoff, SSRF guards, extraction fallbacks,
  sanitiser, image resize/dedupe, pairing TTL/lockout, entries/read/star/views, events,
  OPML, search and demo mode; live feed checks are in [VERIFY-LIVE.md](VERIFY-LIVE.md).
- Phone: `node --test` covers `api.js` (timeouts/errors/URLs), `cache.js` (trim, forget, queue
  persistence), `util.js` (blocks, queue, next unread, dates), and guards (ES3, strings, import
  whitelist, qrc, version/UID); `check_qml.sh` and `qmlcheck.py` cover Qt Quick 1.1 syntax rules;
  the UI harness renders all 41 screens against the demo relay with 0 QML errors; `tools/qml4check`
  compiles the QML with Qt 4.8 (the phone has 4.7.4), and `tools/qt4run` walks the app through on
  Qt 4.8 with stand-ins for the Belle components.
- Not proved: anything about Belle's theme/fonts, Qt 4.7 quirks, actual touch/scroll feel,
  keyboard behaviour, heap/start time/battery, or TLS acceptance. That is what the table is for.
