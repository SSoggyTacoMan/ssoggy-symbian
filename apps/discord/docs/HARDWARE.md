# Hardware test protocol (N8)

One table; the owner fills the **N8 result** column. Agents never mark a row pass. Status words are
exact: *compile-checked* (CI `.sis` build), *rendered* (desktop UI harness, Qt 6), **not verified on N8**.

As of 2026-12-09 (quality plan D0) **no row has been run on an N8**: everything under `phone/` is
compile-checked at best. Test rig: the `.sis` from the CI build of the current branch, or a dev build
with `phone/qml` copied to `E:\Data\Symbiscord\qml` (see [phone/README.md](../phone/README.md)).

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H1 | Normal launch | Install, open | UI loads, startup log says `ui loaded` | untested | | |
| H2 | Startup recovery | Dev build, break `main.qml` on `E:`, launch | Error screen shows the QML errors; Close quits; log path shown | untested | | |
| H3 | Startup recovery fallback | H2 with E: and F: unavailable/unwritable | Log saved on `C:/Data/Symbiscord/startup.log` | untested | | |
| H4 | First-run mode probe | Fresh install, WLAN up | Setup picks direct when discord.com answers TLS 1.2, else relay; choice shown | untested | | stock Belle |
| H4b | First-run mode probe | Same on Reborn CFW | Picks direct | untested | | Reborn |
| H5 | Sign in by QR | Scan the QR with the Discord app | Signed in, home loads | untested | | |
| H6 | Sign in with token | Options → Sign in with a token | `400 bad_token` on garbage; sign-in on a real token | untested | | |
| H7 | Sign in from a computer | Open `http://<wlan-ip>:8686/<code>` on a computer, paste token | Token arrives, signed in; page closes after one token | untested | | |
| H8 | Live chat, relay mode | Open a channel, send, read on another device | Message appears; unread clears on both | untested | | |
| H9 | Unread badges + mention tone | Get pinged while on Home | Dot + count, tone (not on Silent profile), buzz, banner | untested | | |
| H10 | Background pop-up | App in background, get pinged | Belle discreet pop-up over home screen; tap brings app forward on that chat | untested | | |
| H11 | Back hides, Exit quits | Back on Home, then ping; Options → Exit | Hides, still pings; Exit really quits | untested | | |
| H12 | Photos | `+` → pick a photo, send | Shrunk ≤1280 px, no EXIF, shows in chat | untested | | |
| H13 | GIF picker and playback | `+` → GIF, search, send; tap a GIF in chat | Still shows, tap plays one at a time | untested | | |
| H14 | Voice record → send → play | Voice button, record, send, play back | Real voice message on Discord; plays in app (relay mode) | untested | | |
| H15 | Swipe to reply / edit / go back | Swipe a message right a little, far on own message, left | Reply / edit / back to channel list; distances `swipeReplyAt`/`swipeEditAt`/`swipeBackAt` feel right | untested | | |
| H16 | Split-screen keyboard | Tap the message box | Composer lifted by `inputContext.height`, not hidden | untested | | |
| H17 | Mute by long-press | Long-press a DM / server / channel row | Mute menu opens, does not also open the chat; muted row silent + dimmed | untested | | |
| H18 | Reaction bar | Long-press a message | Five emoji pictures at the top of the menu; bundled + fetched ones draw | untested | | |
| H19 | Server emoji + Forward dialogs | React… → Server emoji…; long-press → Forward | Second dialog opens from the first; reaction/forward land | untested | | |
| H20 | Chats tab live moves | Watch Chats while a message arrives | Rows move with `ListModel.move` without the list jumping | untested | | |
| H21 | Direct mode sign-in | Reborn CFW, Direct mode, QR | RSA key made (time it), QR scanned, signed in | untested | | Reborn |
| H22 | Direct mode TLS | Reborn CFW, Direct mode | TLS 1.2 to `discord.com`, `gateway.discord.gg`, Tenor | untested | | Reborn |
| H23 | Direct mode gateway over 3G | Switch WLAN off | zlib-stream gateway stays connected, catches up on return | untested | | Reborn |
| H24 | Direct mode memory, big account | Sign in with a large account | Bootstrap completes, no crash; note peak heap vs the 64 MB cap | untested | | Reborn |
| H25 | Voice recording codec | Record 10 s | File in `C:\Data\Symbiscord\voice` plays; codec name Belle reports noted | untested | | |
| H26 | Voice playback | Play a downloaded MP3 voice | Plays from `C:\Data\Symbiscord\voice` (player runs in another process) | untested | | |
| H27 | Pairing server | Open the computer pairing page | WLAN address shown (empty if WLAN down); limits hold (5 wrong paths stop it) | untested | | |
| H28 | GIF image plugin | Play a GIF in chat | Qt's GIF plugin animates it (direct mode needs TLS 1.2 to Tenor/Giphy too) | untested | | |
| H29 | StyledText | Open a channel with markdown | `Text.StyledText` renders; if the Qt build lacks it, fall back per phone/README | untested | | |
| H30 | Cold start time | Launch to first paint (stopwatch/video) | Record seconds | untested | | |
| H31 | Open a 50-message channel from cache | Open, reopen | Record time to list visible | untested | | |
| H32 | Scroll 200 messages | Load 200, flick through | Note fps feel and memory (task manager) | untested | | |
| H33 | Huge account bootstrap | 200 guilds / 5000 channels fixture (direct mode) | No crash; peak memory noted | untested | | Reborn |
| H34 | Trust dialog | First relay connection over HTTPS | Host, CN/issuer, SHA-256 fingerprint in groups of 4; Trust / Cancel | untested | | |
| H35 | Changed certificate | Swap the relay's certificate | App stops with a clear message, dialog offers re-trust; no generic error | untested | | |
| H36 | Forget pin | Settings → Connection → Relay certificate → Forget | Pin removed; next connect shows the trust dialog again | untested | | |
| H37 | Device Check page | Setup / You → About → Device check | Rows pass on stock Belle, Delight CFW, Reborn CFW; "Copy report" holds no token | untested | | all three |
| H38 | Direct mode TLS probe rows | Device check on stock Belle | `supportsSsl()` row fails or shows the Qt TLS patch hint | untested | | stock Belle |
| H39 | Thread/forum open | Open a thread, a forum post (D4) | Lists load, reply sends | untested | | |
| H40 | Image viewer pinch | Open a photo, pinch | Zoom works (D5) | untested | | |
| H41 | Attachment download | Tap a PDF's Download (D5) | Lands in `E:\Downloads` with size cap; not opened | untested | | |
| H42 | Opus decode of a voice message | Direct mode, play an Opus voice message (D8) | Plays if the spike landed, else the UI says relay-only | not measured: needs N8 | | Reborn |
| H43 | Quick-reply popup | Background, ping, tap the pop-up (D7) | Reply / Open / Mark read; "2 of 3" navigation | untested | | |
| H44 | Battery while hidden | App hidden, 1 h, each polling mode (normal / slow / off) | mAh or % per hour recorded per mode | untested | | |
| H45 | Light theme legibility | Settings → theme Light, daylight | Text readable in daylight (D9) | untested | | |
| H47 | Diagnostics page | You -> Diagnostics, tap share | Last 50 connection events listed, copy has no token/key/text (D9) | untested | | |
| H48 | Sign out and wipe | You -> Sign out and wipe, confirm | Token gone (direct mode), settings/drafts/caches cleared, setup shows next start (D9) | untested | | |
| H49 | Font size | Settings -> Font size Large, restart | Text scaled ~15%, no overlap in chat (D9) | untested | | |
| H46 | Relay `/health` fields | On the server: `curl /health` with the key | `ffmpeg`, `proto`, `uptime`, `gateway_connected`, `last_event_age` present (D9) | untested | | server |

## How to fill this in

- One row per run; paste the date and firmware. `pass`/`fail` only — never "verified" from an agent.
- [resymbian/sydb](https://github.com/resymbian/sydb) (MIT, needs a hacked phone) could automate
  screenshots and QML pushes later; not set up yet.
- Live-Discord endpoint checks (sign-in, channel list vs the official app, thread reply, search,
  profile, mute sync, 1 h gateway uptime) go in [VERIFY-LIVE.md](VERIFY-LIVE.md), also owner-run.
