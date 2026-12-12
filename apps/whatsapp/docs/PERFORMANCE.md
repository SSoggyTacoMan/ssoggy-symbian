# Performance budget

What Symchat may spend on a Nokia N8 (ARM11 680 MHz, 256 MB RAM, ~130 MB free for apps, Qt 4.7.4 / QtQuick 1.1),
and on the relay. Each row says where the limit lives in the code and how far it is checked.

Verification words: **enforced** (a constant in code), **tested** (a relay or harness test fails if it breaks),
**rendered** (the UI harness shows it on a desktop, which says nothing about N8 speed),
**not verified on N8** (needs a hardware row in [HARDWARE.md](HARDWARE.md)). No N8 numbers exist yet.

## Phone

| Budget | Target | Where | Status |
|---|---|---|---|
| Cold start to chat list | < 4 s from tap, cached chats shown before the network answers | `main.qml` `start()`: cached list from `Store.js` first, then `/me`, `/chats` | rendered; not verified on N8 (H1) |
| Chat list with 200 chats | builds without copying the model when unfiltered; filter rebuild debounced 150 ms | `ChatListPage.qml` `rebuild()`, `rebuildTimer` | rendered; not verified on N8 |
| Messages per page | 30 per request, older pages on scroll-up | `ChatPage.qml` `limit=30` | enforced |
| Messages in memory per chat | 100 (PLAN.md) | enforced: `ChatPage.maxMsgs` + `Util.trimModel` drop the oldest on live growth and the newest (off-screen) on scroll-up; unit-tested | enforced; tested |
| List delegates kept off-screen | `cacheBuffer` 600 px (chat), 400 px (chat list) | `ChatPage.qml`, `ChatListPage.qml` | enforced; H-row to tune (H46) |
| Image decode size | relay sends 160/320/640 px wide JPEG (1280 only for Save to phone, written to disk, not decoded); the phone's own unsent photo decodes at `sourceSize.width: 320`; avatars 48/96; reaction emoji decode at `sourceSize` 16×16 | `media.py WIDTHS`, `MessageDelegate.qml`, `Avatar.qml` | enforced; tested (relay sizes) |
| Images loading at once | `asynchronous: true` on every network image | QML | enforced |
| Timers | none per list row; the chat list has two page-level timers (search 400 ms, rebuild 150 ms) | QML | enforced (review rule) |
| Animations in lists | none, except the swipe-to-reply offset of the one row being dragged | `MessageDelegate.qml` | enforced (review rule) |
| Animations anywhere | **Reduce animation (Lite mode)**, Settings → Appearance, default **on** until the owner's N8 frame numbers say otherwise: every `Behavior` and every endless animation is gated on `Store.liteMode()` (applies on next start); finite one-shot fades (≤ 450 ms) stay. Guarded by `test_animations_are_gated_on_lite_mode` in `tools/uiharness/test_util_js.py` | all QML | enforced by test |
| Long-poll | 25 s hold, backing off to 60 s idle in the background | `main.qml` polling | tested against the fake gateway (relay side); battery not verified on N8 (H32) |
| Cached media on the phone | pictures: Qt network disk cache, 12 MB; played voice notes: own folder, pruned after 14 days; both shown and clearable in Settings → Storage (W8) | `relay.cpp RelayNam`, `audiocache.cpp prune()`, `storage.cpp` | enforced; rendered; not verified on N8 |
| Text size | +0/+2/+4 px on bubble and chat-list text; chat rows grow with it | `main.qml textBoost` | rendered; not verified on N8 (H35) |

## Relay

| Budget | Limit | Where | Status |
|---|---|---|---|
| Photo upload | 8 MB in, re-encoded to ≤ 1600 px JPEG, EXIF dropped | `app.py MAX_PHOTO_UPLOAD`, `media.SEND_PHOTO_MAX` | tested |
| Voice upload | 2 MB in, ≤ 300 s out | `routes/messages.py MAX_VOICE_UPLOAD`, `media.MAX_VOICE_SECONDS` | tested |
| Signed request body | read whole for its hash, ≤ 8 MB | `app.py MAX_SIGNED_BODY` | tested |
| ffmpeg at once | 2 conversions; the rest wait | `media.FFMPEG_SLOTS` | tested |
| ffmpeg run time | 60 s, then the process is killed and the request fails cleanly | `media.FFMPEG_TIMEOUT` | tested |
| Conversion cache | one converted file per message and size, reused | `media.py` cache | tested |
| Search | 64 hits | `routes/chats.py MAX_SEARCH` | enforced |
| Media cache on disk | files older than `RELAY_MEDIA_DAYS` (30) are removed hourly, and with a deleted or unsent message; no size limit within that window | `media.sweep`, `app.py` housekeeping | tested |
| Send budget | 3 s gap, burst 5, 60/h, 300/day (slow mode 10 s, 20/h, 100/day) | `limits.py` | tested |

## How to measure on the N8 (owner)

- H46 in [HARDWARE.md](HARDWARE.md): open the busiest chat, scroll up through 5 pages, note whether scrolling stutters
  and the app's memory in Settings → Application manager → Symchat before and after (the Device check has no RAM row yet).
- Cold start: stopwatch from tap to the chat list, three times, after a phone restart and after a warm start.
- Record results in `docs/JOURNAL.md` with firmware and app version.
