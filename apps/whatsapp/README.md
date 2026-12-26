# Symchat

*An unofficial WhatsApp client for Symbian.*

An **unofficial** chat client for Nokia Symbian^3 / Belle phones (N8, E7…) that talks to your own WhatsApp account through a self-hosted gateway on your home network.

> **Not affiliated with, endorsed by, or connected to WhatsApp or Meta.** "WhatsApp" is a trademark of its owner. This is a hobby project.

> ⚠️ **Ban-risk warning: read before linking your number.**
> Symchat links to your account as an *unofficial* linked device, using a reverse-engineered gateway ([OpenWA](https://github.com/rmyndharis/OpenWA)). WhatsApp's terms do not allow unofficial clients. **Your number can be restricted or banned, and nobody (not this project, not OpenWA) can undo that.** The relay enforces strict send limits and has no bulk or broadcast features, but that lowers the risk; it doesn't remove it. Only link a number you're willing to risk. You join at your own risk.

## How it works

```
your modern phone ──(scan QR / pairing code once)──▶ WhatsApp account
                                                         ▲
OpenWA gateway (Docker, localhost only) ◀────────────────┘
        │ REST + webhooks
relay (keys, rate limits, cache, media conversion)  ── LAN only
        │ HTTP(S) + JSON
Symbian phone running Symchat (Qt Quick, Belle UI)
```

Everything WhatsApp-related runs on a server you own. The phone only talks to that server, on your home network. Access is by invitation: whoever runs the server issues each friend a personal key.

## Status

All parts are written and checked off-device. **Nothing has run on an N8 or against a real WhatsApp account yet.**
Four words, never mixed: *tested against the fake gateway* (relay pytest with `relay/tests/fake_openwa.py`), *rendered* (desktop UI harness screenshot),
*compile-checked* (CI `.sis` build and `tools/qml4check` on Qt 4.8), *not verified on N8* (the owner's [HARDWARE.md](docs/HARDWARE.md) and
[VERIFY-LIVE.md](docs/VERIFY-LIVE.md) checklists decide that).

| Part | State |
|---|---|
| Gateway + relay (Docker) | tested against the fake gateway; not verified with a real account |
| Phone app (`Symchat.sis`) | compile-checked in CI; rendered in the harness; not verified on N8 |

Quality plan W0-W8 (branch `quality/whatsapp`; [docs/QUALITY-REPORT.md](docs/QUALITY-REPORT.md) is the summary,
[docs/JOURNAL.md](docs/JOURNAL.md) has the detail and every decision):

| Milestone | Relay | Phone | Owner checks |
|---|---|---|---|
| W0 baseline, [PROTOCOL](docs/PROTOCOL.md), [HARDWARE](docs/HARDWARE.md) | — | — | — |
| W1 real-account recording, redaction | tested against the fake gateway | — | not verified with a real account ([VERIFY-LIVE](docs/VERIFY-LIVE.md)) |
| W2 kill switch, ban-risk watch, backup | tested against the fake gateway | rendered (paused banner) | not verified with a real account |
| W3 SHA-256 pinning, trust dialog, signed http, pairing code, device check | tested against the fake gateway | rendered; C++ compile-checked | not verified on N8 (H37-H39) |
| W4 relay split, golden JSON, harness, [PERFORMANCE](docs/PERFORMANCE.md) | tested against the fake gateway | rendered | not verified on N8 (H46) |
| W5 video, GIF, document, location, contact, poll, view once, mentions, link previews | tested against the fake gateway | rendered; C++ compile-checked | not verified on N8 (H17, H18, H47); field names not verified with a real account (L28-L29) |
| W6 group info, starred messages, search excerpts | tested against the fake gateway | rendered | not verified with a real account (L33-L34) |
| W7 hold to record, voice preview, quick reply, quiet hours, reminders, save photo | tested against the fake gateway (1280 px save) | rendered; C++ compile-checked (recorder against QtMobility stand-ins) | not verified on N8 (H24-H31, H51-H54) |
| W8 text size, storage settings, theme contrast | — | rendered; contrast tested; C++ compile-checked | not verified on N8 (H35, H36) |

Not done (each is a follow-up, none is stubbed to look finished): no voice playback speed (QtMultimediaKit 1.1 on Belle may not support `playbackRate`; needs an N8 audit); no
recording level meter (no input level on Belle). Messages in memory are capped at 100 per chat (D-W4c, `Util.trimModel`,
tested); the chat list has an opt-in "Unread chats first" sort (Settings, default off, `Util.unreadFirst`, tested); the relay media cache has an age limit (`RELAY_MEDIA_DAYS`, default 30 days, swept daily; tested in
`test_media_sweep.py`); chats can also be archived on this phone only (long-press → "Archive on this phone", kept in the
`archivedChats` preference, shown on the Archived page next to the WhatsApp-archived ones, long-press there to undo; search still finds them; `Util.toggleInList`, tested).

Test counts (local run, 2026-12-12): before the quality plan relay 160 passed, 4 skipped; `Util.js` 92; harness
behaviour 10; harness screenshots 46; qml4check 0 compile errors. Current: relay 364 passed (2026-12-25; incl. `test_every_phone_route_exists_in_the_relay` phone-route parity), 4 skipped (3 need the
Noto Color Emoji font, 1 needs an ffmpeg with AMR); `Util.js` 146 (incl. the qrc, ES3, import, sourceSize and lite-mode guards); UI harness 231 passed (util, theme, behaviour
scenarios incl. `local-archive`, native); qml4check not run locally (no Qt 4 toolchain here).

The phone app does: chats and groups with profile pictures, search (chat names and cached messages), All / Unread / Groups filters, archived chats on their own page (opened from a row under the chat list or from the menu; they stay silent except for an @mention, and archiving in WhatsApp is still done on your main phone — long-press a chat to additionally archive it on this phone only), mark as unread, "typing..." and "recording audio..." both ways, text, photos both ways (viewer with zoom), stickers, voice notes both ways (recorded on the phone, converted on the server), delivery and read ticks, unread counts, notifications and vibration while in the background, drafts, web addresses, phone numbers and e-mail addresses in messages that open in the phone's own browser, dialler and mail, a Call option (and the green Call key) in one-to-one chats for an ordinary phone call, linking by QR code or phone number, videos and documents handed to the phone's own player and viewer, location, contact, poll and link-preview cards, group info, starred messages, hold-to-record voice notes with an optional preview, a quick-reply card for messages that arrived in the background, quiet hours and reminders, saving received photos, a text size setting, a "Reduce animation" (Lite mode) switch in Settings → Appearance (default on; gates every animation, applies on next start) and Settings → Storage. A fresh install needs no code: it opens on the QR code (servers can opt into invite codes with `RELAY_SIGNUP=invite`). It does not make WhatsApp calls or show statuses.

Server setup, keys and installing the app: [gateway/README.md](gateway/README.md). Design and milestones: [docs/PLAN.md](docs/PLAN.md).

## Building the phone app

Every push to `main` that touches the app builds `Symchat.sis` and publishes it as a [GitHub release](../../releases/latest). GitHub Actions builds it on a Windows runner with the Qt SDK 1.2.1 Symbian toolchain (Belle target, Qt 4.7.4). The SDK is downloaded from the Internet Archive during the build, checked against published checksums, and **never stored in this repository**. See [`whatsapp-build-sis.yml`](../../.github/workflows/whatsapp-build-sis.yml).

## Checking the UI without a phone

`tools/uiharness/run.py` runs the app's real QML on Qt 6 (PySide6) with stand-ins for the Symbian components, against the real relay and a fake gateway, and saves screenshots of every screen to `dist/ui/`. It fails on any QML error.

```bash
pip install -r relay/requirements.txt PySide6-Essentials   # ffmpeg must be installed too
python tools/uiharness/run.py
```

It is not the phone: fonts, the Belle theme and Qt 4.7 behaviour differ. It catches script errors, broken bindings and layout mistakes before a device test.

## License

MIT. See [LICENSE](LICENSE).
