# Symao3 for Symbian Belle (Qt Quick 1.1)

A QML AO3 reader: the phone talks plain JSON to the ao3relay (EPUB uploads, see
[../README.md](../README.md)), never to AO3 itself. The only C++ beyond the launcher pins the relay's
self-signed certificate on first use; networking is
`XMLHttpRequest` in `qml/main.qml`, persistence is QML LocalStorage (`qml/js/Store.js`).

## What's in it

| File | What |
|---|---|
| `src/pinning.h` | Trust on first use for the relay's certificate (SHA-1, that host and port only); Settings shows it and can forget it. `tests/pinning/run.sh` tests it on Qt 4.8 |
| `src/main.cpp` | Launcher. Dev builds (`qmake CONFIG+=dev`) load QML from `E:/F:/C:\Data\Symao3\qml` if present, else from the `.sis` |
| `qml/main.qml` | `PageStackWindow`, shared state (settings, theme, sort), the XHR helpers, toast |
| `qml/LibraryPage.qml` | "Continue reading" row, book list with cover thumbnails, search box (titles and authors here, text via the relay), sort, delete |
| `qml/BookPage.qml` | Cover, length, Start / Continue reading, chapters with page counts, bookmarks; menu: Start over, Change page length |
| `qml/ReaderPage.qml` | Paged StyledText reader: prev/next + edge tap + volume keys, page slider, chapters and search over the text, time left; menu: bookmark (camera key too), text size |
| `qml/SettingsPage.qml` | Relay URL + key (header only, LocalStorage), theme, test connection |
| `qml/js/Api.js` | Pure logic (URLs, labels, base64, sort/filter, ETA) — node-tested |
| `qml/js/Store.js` | LocalStorage kv (settings, library/book/page cache) |
| `tests/` | `node --test phone/tests/` |
| `tools/check_qml.sh` | Qt Quick 1.1 imports, ES3-only JS, qrc completeness |
| `tools/uiharness/` | Desktop harness: real QML on Qt 6 vs the real relay, screenshots, fails on any QML error |

## Checks

```sh
node --test apps/ao3/phone/tests/*.test.js     # from the repo root
sh apps/ao3/phone/tools/check_qml.sh           # structure/ES3/qrc
cd apps/ao3 && relay/.venv/bin/python tools/uiharness/run.py --scenario all   # needs PySide6 in relay/.venv
```

The Qt 4.8 compile runs in CI (`phone-qml4check.yml`, ao3 is in the matrix); `ao3-phone-tests.yml`
runs the node tests, check_qml and the harness (all three themes). `ao3-build-sis.yml` builds the
`.sis` on a Windows runner (artifact only until the store catalog lists symao3).

## Status

Rendered in the Qt 6 harness (all three themes, 0 QML errors) and node-tested, but **never run on an
N8** — the hardware protocol with a results table is [../docs/HARDWARE.md](../docs/HARDWARE.md).
