# Performance

Target: Nokia N8 (680 MHz ARM11, 256 MB). Nothing here has been measured on one yet.

## Budgets

| What | Budget | How it is held |
|---|---|---|
| Heap | 32 MB cap (`EPOCHEAPSIZE 0x40000 0x2000000`); plan's aim ≤ 22 MB in use | `.pro`; measure (H19) |
| Cold start | ≤ 4 s | measure (H2) |
| One answer on the phone | timetable 60 KB, grades 40 KB, message list 60 KB, one message 30 KB | `cache.js` doesn't store more; the relay trims bodies and pages lists |
| Kept messages | 30 bodies | `cache.js` |
| Pictures in the app | 3 megapixels (12 MB decoded); larger ones go to the gallery | `attachmentsaver.cpp` reads the header only |
| In the background | no requests after 10 s | `awayAfter` in `main.qml` |
| Attachments | 15 MB, written to the card as they arrive | relay cap; `attachmentsaver.cpp` |
| Waiting | 15 s per request, 32 s long-poll, 60 s between polls after three failures, 30 s without a byte for a download | timer in `main.qml`/`api.js`: Qt 4.7's `XMLHttpRequest` has no timeout of its own |
| Drawing | no `Loader`, shallow delegates; the only animations are Belle's page slide and a 0.17 s fade between tabs, both off in Lite mode (Meer → Animaties) | `tools/check_qml.sh` |

## To measure on the phone

Start time, scrolling in Berichten with 50 and more rows, opening the longest message, heap after ten minutes, battery over
30 minutes on the long-poll. Today's rows are a `Repeater` inside a `Flickable`, which is fine for a school day; the other
long lists are `ListView`s. A subject's grades are a `Repeater` too: check a subject with many of them.
