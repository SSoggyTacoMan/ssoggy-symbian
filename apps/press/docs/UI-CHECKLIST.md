# UI checklist: the phone screens item by item

What "done" means for the UI. Each row was checked against the code and the desktop harness
(`tools/uiharness/run.py --scenario all`: **41 screenshots** in `dist/ui/`, 0 QML errors).
`tools/qt4run` also walks the screens on Qt 4.8 (10 screenshots in `dist/qt4/`). Neither
harness is the phone: fonts, the Belle theme and Qt 4.7 differ, and **nothing here has run
on an N8**. The hardware protocol in [HARDWARE.md](HARDWARE.md) closes that gap.

Status: **Done** (built and rendered), **Differs** (built another way, with the reason),
**Not built** (with reason).

## Frame and shared UI

| Item | Status | Where / screenshot |
|---|---|---|
| Belle `PageStackWindow`, status bar, bottom toolbar with tabs | Done | `main.qml`, `HomePage.qml`; all screens |
| Four tabs: Vandaag, Feeds, Sterren, Meer | Done | `HomePage.qml`; `lists-01-unread` … `lists-11-more` |
| Belle dialogs for confirms, `InfoBanner` for transient messages | Done | `main.qml` `confirm`/`toast`; `lists-14-all-read-ask`, `lists-03-banner` |
| Long-press `ContextMenu` on feeds, `Menu` in the reader | Done | `FeedsTab.qml`, `ReaderPage.qml`; `lists-07-feed-menu`, `reader-05-menu` |
| All user-facing text in Dutch, in `js/strings.js` only | Done | `strings.js`, guarded by `phone/tests/guards.test.js` |
| Plain remote text (`Text.PlainText`) except relay sanitised markup in the reader | Done | `PlainText.qml`; sanitised `Text.RichText` only for reader blocks; `qmlcheck.py` + guards |
| Lite mode ("Minder animatie", default on) gates every animation | Done | `Behavior on height` in `TodayTab.qml` gated by `!liteMode`; `check_qml.sh` fails ungated ones |
| Touch targets ≥ 48 px, touch-friendly controls | Done | `PushButton`, `IconButton`, `SettingRow`, view switch, banner, `TextField` rows |
| Text and links readable on black (contrast ≥ 4.5:1) | Done | `theme.js`, checked in `util.test.js`; links are recoloured, Qt's own dark blue can't be read; `reader-03-end` |
| Images have `sourceSize` + `asynchronous: true` | Done | every `Image` in QML; `check_qml.sh` fails a missing `sourceSize` |

## Screens

| Screen / feature | Status | Where / screenshot |
|---|---|---|
| **First start** (public relay): no form; "Verbinden…", retry, and by itself again when the app comes back to front | Done | `SetupPage.qml`, `Client.join`; `join-01-no-connection`, `join-02-first-start` |
| New account: "De eerste artikelen komen eraan" until a feed has answered, not "Je bent helemaal bij" | Done | `TodayTab.qml`, `util.stillFetching` (node test) |
| "Wis mijn gegevens": only forgets when the relay did; with the relay unreachable it offers to clear this phone only | Done | `Client.unpair`, `main.qml`; `join-04-wipe-failed`, `join-05-wiped` |
| Hint under the feeds that holding one renames or removes it | Done | `FeedsTab.qml`; `lists-04-feeds` |
| **Setup / pairing**: relay address + 6-digit code, demo relay switch, `/health` probe, Dutch errors | Done | `SetupPage.qml`, `Client.pair`; `setup-01-empty`, `setup-02-wrong-code`, `setup-03-paired` |
| Optional "Nederlandse media toevoegen" right after pairing when no feeds | Done | An empty Vandaag offers it (and "Feed toevoegen"); the Feeds tab also lists it while bundle feeds are missing; `firstrun-01-no-feeds` … `firstrun-03-bundle-added`, `lists-04-feeds` |
| Name of this phone (shown on the relay's page), default "Nokia N8" | Done | `SetupPage.qml`, `MoreTab.qml`; `setup-01-empty` |
| Frame-rate meter for the hardware pass, off by default | Done | `FrameMeter.qml`; `firstrun-04-meter` |
| **Vandaag**: unread view (default) + "Vandaag" all-of-today view, newest first, day headings (Vandaag / Gisteren / date) | Done | `TodayTab.qml`, `EntryRow.qml`; `lists-01-unread`, `lists-02-today` |
| Row: feed title + time, title (2 lines), 2-line summary, unread bar, star button, podcast marker | Done | `EntryRow.qml`; `lists-01-unread` |
| In-app banner "N nieuwe artikelen" from long-poll; does not jump the list; tap reloads | Done | `TodayTab.qml` banner; `lists-03-banner` |
| Refresh button + "bijgewerkt om HH:MM" + offline badge | Done | `TodayTab.qml` header; `lists-01-unread`, `offline-01-list` |
| "Alles gelezen" with confirm; empty state "Je bent helemaal bij" | Done | `TodayTab.qml`; `lists-14-all-read-ask`, `lists-15-nothing-left` |
| **Feeds**: unread badge, per-feed icon (or letter), error warning tap shows message | Done | `FeedsTab.qml`; `lists-04-feeds`, `lists-09-one-feed` |
| Add feed by URL (or HTML page discovery), Dutch validation errors | Done | `FeedsTab.qml` add prompt; `lists-06-add` |
| Preset bundle install with progress ("x van y opgehaald…") | Done | `FeedsTab.qml` footer, `Client.installPreset`; `lists-05-bundle` |
| Long-press feed: Andere naam (rename), Ververs deze feed, Verwijder (confirm) | Done | `FeedsTab.qml` ContextMenu; `lists-07-feed-menu`, `lists-08-remove` |
| **Entries** (one feed): same list filtered, all-read toolbar, refresh, offline text | Done | `EntriesPage.qml`; `lists-09-one-feed` |
| **Reader**: title, feed + time, author, source note ("Volledig artikel" / "Samenvatting"), reading time | Done | `ReaderPage.qml`; `reader-01-top`, `reader-08-summary` |
| Lead image (loads only with images enabled), inline `[[img:N]]` block pictures, both hideable | Done | `ReaderPage.qml`; `reader-01-top`, `reader-06-no-pictures` |
| Sanitised rich text: bold/italic/underline, headings, lists (`• ` / `1. `), quotes, safe links | Done | `ReaderPage.qml`, `js/util.js` `blocks`; `reader-02-middle`, `reader-03-end` |
| Links: only http(s) open the browser; relative `javascript:` refused | Done | `ReaderPage.openLink`, `util.safeLink`; harness asserts only two safe URLs open |
| Text size A− / A+ (5 steps) in reader toolbar and Meer; persists | Done | `ReaderPage.qml`, `MoreTab.qml`, `Client.setTextStep`; `reader-04-large-text` |
| Star toggle in reader toolbar; menu has "Markeer als ongelezen" and "Verberg/Toon afbeeldingen" | Done | `ReaderPage.qml` toolbar/menu; `reader-05-menu`, `reader-06-no-pictures` |
| "Volgende ongelezen" (button and menu) wraps through the active/starred list | Done | `ReaderPage.next`, `Client.nextUnread`; `reader-07-next` |
| "Open in browser" (button and menu) opens the original URL | Done | `ReaderPage.openOriginal`; harness records `nos.nl` URL |
| Source note when only a summary: "Samenvatting. De site vraagt eerst om cookies." (reason per case) | Done | `Client.article`, `strings.reasons`; `reader-08-summary` |
| Marks read on open with a queued retry; "Dit artikel staat nog niet op de telefoon." when offline and uncached | Done | `ReaderPage.load`, `Client.article`; `offline-02-article`, `offline-03-not-saved` |
| **Podcast**: Afspelen/Pauze with elapsed time, MB size, "Open in speler" (phone player), continues across pages; errors show a toast | Done | `Player.qml`, `ReaderPage.qml`; `reader-09-podcast` |
| **Sterren**: starred list, readable offline, unstar | Done | `StarredTab.qml`; `lists-10-starred` |
| **Meer**: Zoeken, Alle feeds verversen, image/refresh-on-open/prefetch/Lite toggles, text size, OPML hint (relay URL), clear cache, relay name/version, disconnect | Done | `MoreTab.qml`; `lists-11-more`, `lists-12-more-below` |
| **Search**: field + Zoeken, results list, loading/nothing found/offline message | Done | `SearchPage.qml`; `lists-13-search` |
| **Offline**: local cache list + status, saved article, stars/read changes queue and flush when back; revoked token returns to Setup with reason | Done | `Client.sync/flushQueue`; `offline-01-list` … `offline-05-disconnected-by-relay` |
| Push notifications | **Not built** | Not on Symbian N8 (no background service); the in-app banner is the v1 answer |

## Harness coverage

Scenarios and screenshots (`dist/ui/`):

- `setup`: `setup-01-empty`, `setup-02-wrong-code`, `setup-03-paired`
- `join` (the public relay): `join-01-no-connection`, `join-02-first-start`, `join-03-more`,
  `join-04-wipe-failed`, `join-05-wiped`
- `firstrun` (a relay without feeds): `firstrun-01-no-feeds`, `firstrun-02-feeds-tab`,
  `firstrun-03-bundle-added`, `firstrun-04-meter`
- `lists`: `lists-01-unread`, `lists-02-today`, `lists-03-banner`, `lists-04-feeds`,
  `lists-05-bundle`, `lists-06-add`, `lists-07-feed-menu`, `lists-08-remove`,
  `lists-09-one-feed`, `lists-10-starred`, `lists-11-more`, `lists-12-more-below`,
  `lists-13-search`, `lists-14-all-read-ask`, `lists-15-nothing-left`
- `reader`: `reader-01-top`, `reader-02-middle`, `reader-03-end`, `reader-04-large-text`,
  `reader-05-menu`, `reader-06-no-pictures`, `reader-07-next`, `reader-08-summary`,
  `reader-09-podcast`
- `offline`: `offline-01-list`, `offline-02-article`, `offline-03-not-saved`,
  `offline-04-back-online`, `offline-05-disconnected-by-relay`

The harness fails on any QML warning/error or failed assertion; on a failed run it also saves a
`failed-*`/`crashed` screenshot for diagnosis. `--scenario all` starts a fresh process per
scenario so Qt's LocalStorage does not leak one scenario's phone into the next.
