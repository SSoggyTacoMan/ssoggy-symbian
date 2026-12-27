# Quality plans for Symbiscord, Symspot and Symchat (+ Slack notes)

Written 2026-12-09. Read this file first, then hand **one** plan to an agent as a `/goal`.

| Plan | App | Folder | License | Size of app today |
|---|---|---|---|---|
| [DISCORD-QUALITY-PLAN.md](DISCORD-QUALITY-PLAN.md) | Symbiscord | `apps/discord` | MIT | phone QML/JS 9.6k lines, relay Python 3.6k lines |
| [SPOTIFY-QUALITY-PLAN.md](SPOTIFY-QUALITY-PLAN.md) | Symspot | `apps/spotify` | GPL-3.0-only | phone QML/JS/C++ 11.7k lines, relay Python 9.2k lines (with tests) |
| [WHATSAPP-QUALITY-PLAN.md](WHATSAPP-QUALITY-PLAN.md) | Symchat | `apps/whatsapp` | MIT | client 6.1k lines, relay 4.5k lines |
| this file, section 7 | Symbslack | `apps/slack` | none chosen | not tested on a phone yet |
| [apps/ao3/docs/QUALITY-NOTES.md](../../apps/ao3/docs/QUALITY-NOTES.md) | Symao3 | `apps/ao3` | MIT | relay + new phone app; verification ladder and open N8 items listed there |

Why three plans and not one: the Slack plan worked as a `/goal` because it was one self-contained brief that
an agent could hold in its head for a long run. Three apps in one brief would blur the rules (different licenses,
different relays, different deploy risks). Each plan below is self-contained and repeats the shared rules.

## 1. What "quality" means here (the yardstick all three plans use)

The owner said the three apps are not good enough compared with Slack. I did not get a bug list, so I read the code,
docs and tests of each app and compared them with the Slack app and with the closest clients found online. Five things
separate "hobby code that compiles" from "app that feels like a real Belle app":

1. **Nothing has been seen running on an N8.** Each app's own docs say so. A code base of 10k lines written without
   ever running on the target hardware always hides a long tail of layout, speed and crash bugs. The fix is not more
   features first; it is (a) a desktop harness that renders the real QML so layout and binding errors show up in
   CI, and (b) a short, written hardware protocol with a results table, so "verified on an N8" is a checkbox that can
   be ticked, not a feeling.
2. **Discord and Spotify have no UI harness.** Slack (`apps/slack/tools/uiharness`) and WhatsApp
   (`apps/whatsapp/tools/uiharness`) do. Discord has Node tests for logic and a QML behaviour test, Spotify has a
   `qmlcheck.py` syntax check and some JS tests, but neither renders a screen.
3. **Feature depth against the official app.** Each plan has a parity matrix. Rows marked *missing* come from the
   app's own README/ROADMAP or from a grep of the code. Rows marked *audit* mean "I could not tell from the docs;
   the agent must check by reading the code and write the result into the table".
4. **Trust, errors and offline behaviour.** Silent first-use certificate pinning, no `QSslSocket::supportsSsl()`
   check in the direct modes, and generic error text are the usual gaps. They are cheap to fix and matter on a phone
   that has no debugger.
5. **Code health.** Three files hold most of the risk: `apps/discord/phone/qml/js/direct.js` (3132 lines),
   `apps/discord/phone/qml/Client.qml` (1780), `apps/whatsapp/relay/belle_relay/app.py` (1331) and
   `apps/spotify/phone/qml/pages/NowPlayingPage.qml` (933). Splitting them with tests around the seams makes every
   later change safer.

## 2. Rules every plan repeats (so an agent that only reads one file still follows them)

1. Work in `~/symbian-monorepo` (one repo, `apps/<name>/` per app, workflows in the root `.github/workflows/<app>-*.yml`).
   **Create a branch per plan** (`quality/discord`, `quality/spotify`, `quality/whatsapp`) from a clean `main`; when this
   file was written the checkout was on `ao3/offline-relay` with only `docs/quality-plans/` untracked, so move these
   plan files to the new branch first. Never commit to `main`: a push to `main` that touches `apps/discord/relay/`
   **auto-deploys the production relay** (`discord-deploy-relay.yml`, same pattern for WhatsApp), and pushes to `main` that
   touch a phone app build a `.sis` which `store-release.yml` then publishes in the `store/build-N` release that Symstore
   installs from. Merging is therefore a release.
2. Do not push, open a PR or run a paid Windows CI build unless the owner asks. Suggest it at the end.
3. Nothing under `phone/` or `client/` can run on a Mac. Say so in every status table: **"compile-checked in CI /
   rendered in the harness / verified on an N8"** are three different things and must never be merged into one word.
4. Keep tokens, keys and `.env` files out of git, logs and chat. Redaction tests stay green.
5. Respect each app's `CLAUDE.md`. Discord's protocol-parity rule (relay and `direct.js` answer the same JSON) is the
   most important one in the repo.
6. License rule (details in section 3): **MIT, BSD, ISC, Apache-2.0 code can go anywhere. GPL code can only go into
   Symspot (GPL-3.0-only).** Everything else is read for ideas and rewritten.
7. Commits are small and written in the app's existing style (`Area: what changed`) and end with
   `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
8. When something cannot be decided from the docs, leave a small decision point with a working default and list it in
   the final report (the owner's stated preference in Symbiscord's `CLAUDE.md`).

## 3. Licenses decide what you may copy

| Source license | into Symspot (GPL-3.0-only) | into Symbiscord / Symchat (MIT) | notes |
|---|---|---|---|
| MIT, BSD, ISC, Apache-2.0 | yes, keep notice | yes, keep notice | |
| GPL-3.0 | yes | **no**, ideas only (unless the owner relicenses that app) | |
| AGPL-3.0 | yes (GPLv3 + AGPLv3 may combine) | no | |
| GPL-2.0-only | **no** | no | e.g. mobbler |
| MPL-2.0 (whatsmeow) | yes | yes, keep MPL files MPL | file-level copyleft |
| no license / "source-available" | no | no | read, rewrite |

Protocol facts, endpoint names and JSON shapes are not copyrightable; copied code and prose are. Reading a GPL project
to learn how something works and then writing your own code is fine in every row. Not legal advice.
Licenses below are GitHub's detected metadata unless a row says "read"; check the `LICENSE` file before copying anything.

## 4. Cross-app workstreams (each plan links back here by number)

### X1. A desktop UI harness for every app (biggest cheap win)
- **What exists:** `apps/whatsapp/tools/uiharness/run.py` runs the app's real QML on Qt 6 (PySide6) with stand-ins for
  the Symbian components, against the real relay and a fake upstream, saves a screenshot per screen to `dist/ui/`, and
  **fails on any QML error or warning**. `apps/slack/tools/uiharness` is a copy adapted to Slack.
- **Do:** copy it into `apps/discord/tools/uiharness` and `apps/spotify/tools/uiharness`, add scenarios for each screen
  (listed in each plan), lock dependencies (`requirements-ci.in/.txt` pattern), run it in a `ui-tests` workflow.
- **Already shared, do not rebuild:** `tools/qml4check` (+ `.github/workflows/phone-qml4check.yml`) compiles every
  app's QML and JS with the **real Qt 4.8 QML engine** on every push, because Qt 6 harnesses cannot see syntax that Qt 4.7
  rejects (white screen on the phone). Run `tools/qml4check/run.sh` locally before every QML commit, and add each new
  QML folder to its matrix. The Qt 6 harness (layout, bindings, screenshots) and qml4check (Qt 4 syntax) are complementary.
- **Honest limit (put in each README):** it is not the phone. Belle theme, fonts and Qt 4.7 quirks differ. It catches
  script errors, broken bindings, layout overlap and missing images.
- **Helpers worth reading:** [edips/MeeGo-Harmattan-for-Qt6](https://github.com/edips/MeeGo-Harmattan-for-Qt6)
  (Harmattan Qt Components on Qt 6, not checked, could make screenshots look closer to a Nokia phone);
  `msahincelen/belle-apps-AllYouNeed` `apps/kutuphane/qml_test_kabugu` (a desktop `qmlviewer` harness with stand-ins,
  GPL-3.0: ideas only for MIT apps).

### X2. "Device check" page + TLS probe
- [likidu/qt-symbian-belle-starter](https://github.com/likidu/qt-symbian-belle-starter) (MIT) has a self-test page that reports pass/fail for
  TLS, SQLite round-trip, free RAM and audio. Symstore has "Test this phone", Symspot has `PhoneTestPage.qml` (548 lines),
  WhatsApp has `client/probe/BelleProbe`. **Discord has none.**
- Every direct mode (Discord, Slack) must call `QSslSocket::supportsSsl()` and then probe the real host
  (`https://discord.com/api/v10/gateway`, `https://slack.com/api/api.test`) and show *"This phone can reach X securely"*
  or *"Direct mode needs the Qt TLS patch (Reborn CFW has it)"*. A grep found the check only in WhatsApp's probe and
  Symspot's relay client, not in Discord or Slack.

### X3. Trust model: show the fingerprint, allow re-pinning, use SHA-256
- Verified in code: Discord's `phone/pinning.h` (line ~65) pins the relay certificate by **SHA-1** silently on first use and
  has no "forget" button; WhatsApp's `relay.cpp:269-275` is the same idea (SHA-1, only the pinned cert is let through,
  which is correct). Symspot's `relaynet.cpp:122` also pins by SHA-1 but **does** show the key at pairing so the owner can compare it with the
  setup page (better), and it already checks `QSslSocket::supportsSsl()` (`relaynet.cpp:319`, `main.cpp:76`).
- Model to copy: [Symnok/SimpleJabber-Symbian](https://github.com/Symnok/SimpleJabber-Symbian) (MIT): handshake fails →
  app shows host, certificate name and SHA-256 fingerprint → user accepts → pin. Plus a "Forget" action. Discord already has
  `ra_sha256()` in `phone/native/racrypto.c`.
- Caveat to document: whether Reborn's Qt patch honours a custom CA list is unproven; test on a phone before relying on it.

### X4. One shared Opus decoder/encoder (libopus, BSD-3-Clause), for voice, not for music
- **Who needs it:** Symbiscord direct mode ("can't encode or decode Opus", so voice messages are second class there) and Symchat
  (WhatsApp voice notes are Opus in OGG; the relay converts them with ffmpeg). Both would get relay-free voice notes.
- **Symspot is NOT the first user.** I first assumed it streams only raw PCM (1.4 Mbit/s). Reading `relay/symspot_relay/api.py`
  shows it already offers `fmt=pcm|mp3|aac` (MP3 160 kbit/s via libmp3lame, AAC 96 kbit/s), and the phone has a
  `streamproxy.cpp` + `Mp3Player.qml` path. The phone decodes MP3/AAC with its own codec, which is cheap. Opus music would
  save little and cost CPU, so it is a Symspot *maybe*, after the voice use cases.
- Evidence it is feasible on weak ARM11: TriCord (Nintendo 3DS, ARM11) bundles libopus. The N8's ARM11 runs at 680 MHz.
  **Not proven for the N8**: needs a benchmark spike (decode 60 s of 32 kbit/s voice and 160 kbit/s music, count CPU and
  underruns) before anything depends on it. A voice note is mono 16-24 kbit/s, which is far easier than music.
- Plan: spike in `apps/discord` (milestone D8) with a tiny native static library plus QObject wrapper; if it works, reuse in
  `apps/whatsapp`. If the spike fails (CPU too high), record "relay only" and move on.
- Jukeberry (BlackBerry 10) shows the music variant (160 kbit/s Opus in 20 ms packets over one WebSocket); keep it as a reference only.

### X5. Notifications
- Today: Discord uses a Belle discreet popup (`CAknDiscreetPopup::ShowGlobalPopupL`) and stays alive in the background;
  WhatsApp does similar through a `Platform` shell; Spotify uses a popup and a home screen widget.
- Gap: no entries in Belle's pull-down notification drawer, no quick-reply popup.
- Ideas: [simpletoolsindia/nokia-whatsapp](https://github.com/simpletoolsindia/nokia-whatsapp) (J2ME on Nokia 5800, no license
  file) has an SMS-style popup with sender, time, full text, "3 new messages ◀ 2 of 3 ▶", **Reply / Open / Mark read**,
  and an optional "remind about unread messages every 2/5/15 min (3 times)". Rewrite the UX in Qt.
- [piglerorg/pigler](https://github.com/piglerorg/pigler) (GPL-3.0) puts real entries in the drawer but needs `All -Tcb`
  (hacked phone or developer certificate) and a bug can freeze the phone. **Symspot only** (GPL). Symbiscord and Symchat are
  MIT, so linking Pigler would force GPL: do not, unless the owner decides to relicense.

### X6. Relay hygiene (all relays)
From [emir/AIKON](https://github.com/emir/AIKON) (MIT), [manojanasuri16/retrowa-relay](https://github.com/manojanasuri16/retrowa-relay) (MIT)
and nokia-whatsapp: refuse to start without a token, never log it, `/health` says which tools exist (ffmpeg, librespot),
log rotation, flush state on SIGTERM, 6-8 character pairing code approved on the server, per-device revocable secrets,
per-device daily limits, `--mock` mode with canned data, `devices` / `revoke` CLI, a server-side admin page that shows link
status and paired phones, a browser-readable help page with an OTA install link.
- **Error reports (2026-12-25):** every relay can report to Sentry when `SENTRY_DSN` is set. Each `observability.py` turns off
  the SDK's own collection and redacts the rest; each `tests/test_observability.py` checks the real payload. A new relay copies both.
  Still open: Discord and Slack handler errors reach Sentry as logs, not issues, because their middleware catches them first.

### X7. Hardware test protocol (the "verified" checkbox)
Create `docs/HARDWARE.md` in each app with one table: *Test, Steps, Expected, N8 result (pass/fail/untested), Date, Firmware*.
The owner fills it in; agents must never mark a row pass. [resymbian/sydb](https://github.com/resymbian/sydb) (MIT, "adb for
Symbian": push files, pull files, **screenshot, key injection**, 6-digit pairing, needs a hacked phone, Linux host, N8 untested)
could automate screenshots and QML pushes later.

### X8. QML performance rules (all apps)
- Nokia's own **QML Performance** page for Qt 4.7 (`qdeclarativeperformance.html`; mirrored on several sites): set
  `Image.sourceSize` to the displayed size, avoid per-delegate `Loader`s and clipping, avoid animations inside list delegates,
  use `ListView` caching sparingly, avoid binding chains in delegates.
- Belle device lessons from likidu's `DEVICE_NOTES.md` (verified on a Nokia C7): never write `Audio.position`
  (error -12014 kills all audio until restart; seek in C++), `/private/<UID>/` is writable but `QDir::exists()` lies,
  use the `QSYMSQL` driver, artwork cache extension comes from `Content-Type`, C++ replies need explicit SSL handling.
- Put a **performance budget** into each app's `CLAUDE.md`: max images per row, max rows in memory, cold-start target,
  memory ceiling. Today only Discord states one (heap cap 64 MB).

### X9. Split the monoliths, with tests first
Rule: no split without a test that fails if behaviour changes. Order: write characterization tests, move code, keep names stable
for QML callers, run parity tests. Targets are in each plan.

## 5. Master reference library

Four categories, as the owner asked. **A** = same app on Symbian or a close ancestor. **B** = API, protocol or library usable here
(Symbian or not). **C** = comparable (not the same) app on weak or old hardware. **D** = richer clients on other platforms, for
features and UX ideas only. "Used in" says which plan relies on it. Everything marked *read* had its README (and sometimes a file
list) read in this research pass on 2026-12-09; no code was built or run.

### 5A. Same app, Symbian or ancestor
| Repo | License | Used in | What it is / what to take |
|---|---|---|---|
| [ruslang02/discord-symbian](https://github.com/ruslang02/discord-symbian) + [discord-symbian-server](https://github.com/ruslang02/discord-symbian-server) | GitHub shows GPL-3.0 for the client (older notes said none: check the file) | Discord | TypeScript compiled to QML plus a Node/Docker proxy. Old relay design; mine for protocol gaps only. |
| [CommunityPokeOrg/symbian-discord](https://github.com/CommunityPokeOrg/symbian-discord) | MIT (README) | Discord | PyS60 + Python relay with `--mock` mode and long-poll events. Bot token, S60 3rd. Plumbing and mock data only. |
| [NovelProfessor/NokiaWhatsApp_S3](https://github.com/NovelProfessor/NokiaWhatsApp_S3), [NovelMessenger_S60v3](https://github.com/NovelProfessor/NovelMessenger_S60v3), [whatsapp-server](https://github.com/NovelProfessor/whatsapp-server) | README says Apache-2.0, no LICENSE file | WhatsApp | Qt 4.7.3 client (QWidget forms, not QML) and the author's server. Compare voice/image handling. **Never run the `Sign4Ever.exe` re-signer the README mentions.** |
| [msahincelen/belle-apps-AllYouNeed](https://github.com/msahincelen/belle-apps-AllYouNeed) `apps/WhatsBelle` | GPL-3.0 | WhatsApp | QR login, groups, voice notes, reactions, two accounts, Pigler notifications (`notify.cpp`). Feature checklist. |
| [tgalal/wazapp](https://github.com/tgalal/wazapp) | GPL-2.0 | WhatsApp | N9 Harmattan QML chat UI, old protocol. UI ideas only. |
| [naikel/Yappari](https://github.com/naikel/Yappari) (archived), [smatkovi/yappari-leste](https://github.com/smatkovi/yappari-leste) | none shown | WhatsApp | N900 Qt/C++ client; the Leste port talks to a whatsmeow daemon. Shows a thin Qt client over a modern daemon. |
| [manojanasuri16/retrowa-relay](https://github.com/manojanasuri16/retrowa-relay) + [RetroWA](https://github.com/manojanasuri16/RetroWA) | MIT (read) | WhatsApp | Baileys relay + PyS60 client for the N79. Endpoint list and phone-friendly ffmpeg limits. |
| [simpletoolsindia/nokia-whatsapp](https://github.com/simpletoolsindia/nokia-whatsapp) | none | WhatsApp | **Closest design match to Symchat**: Nokia 5800 J2ME client, plain HTTP with HMAC-signed requests, **OpenWA** gateway (the same one Symchat uses), pairing codes, quick-reply popup, hold-to-record mic. *Read.* |
| [Alexander10Alv/wpjava](https://github.com/Alexander10Alv/wpjava) | none | WhatsApp | Baileys bridge for J2ME phones with REST, MySQL and push. Backend comparison. |
| [Symnok/Symbigram](https://github.com/Symnok/Symbigram) | GPL-3.0 | all | Telegram on Belle, MTProto straight from the phone, `src/core` / `src/app` / `qml` layout, `tools/symbigram-cli` harness. Architecture ideas. |
| [qtinsider/meegram2](https://github.com/qtinsider/meegram2) | MIT | Discord, WhatsApp | Telegram for the Nokia N9 (Qt Quick, tdlib). Conversation list and bubble layout. Permissive. |

### 5B. APIs, protocols, libraries
| Repo | License | Used in | Notes |
|---|---|---|---|
| [discord-userdoccers](https://github.com/discord-userdoccers/discord-userdoccers) (433 stars) | "other" | Discord | Unofficial **user-API** docs. Useful files (all `pages/resources/*.mdx` unless noted): `message` (198 KB), `channel` (130 KB), `guild` (350 KB), `user` (130 KB), `user-settings` and `user-settings-proto` (mute/notification sync), `notification-center`, `relationships`, `emoji`, `sticker`, `presence`, `voice`, plus `authentication.mdx` and `gateway/`. Read for facts, write your own text. |
| [discord.py-self](https://github.com/dolfies/discord.py-self) (used by the Discord relay today), [discord.py](https://github.com/Rapptz/discord.py) (MIT), [discordgo](https://github.com/bwmarrin/discordgo) (BSD-3), [arikawa](https://github.com/diamondburned/arikawa) + [ningen](https://github.com/diamondburned/ningen) (ISC) | as listed | Discord | Gateway, resume and **read-state tracking** (`ningen` targets client authors). Cross-check `direct.js`. |
| [librespot](https://github.com/librespot-org/librespot) (MIT), [go-librespot](https://github.com/devgianlu/go-librespot) (GPL-3.0), [librespot-python](https://github.com/kokarare1212/librespot-python) (Apache-2.0) | as listed | Spotify | Connect device. go-librespot adds a **REST API + WebSocket events**, on-disk cache, crossfade, podcast resume, loudness normalisation, Jam/DJ. *Read.* |
| Spotify Web API changelogs [Feb](https://developer.spotify.com/personal/documentation/web-api/references/changes/february-2026), March, May and [July 2026](https://developer.spotify.com/personal/documentation/web-api/references/changes/july-2026) | docs | Spotify | *Read* Feb and July. Dev Mode now needs Premium; endpoint set reduced (search `limit` max 10; no artist top tracks, new releases, categories, several-X; user playlists' items only for your own); July: 25 Client IDs per developer, quota counted per account, new `429 QUOTA_EXCEEDED` body. |
| [LRCLIB](https://lrclib.net) | free API | Spotify | Synced lyrics. Already used by `lyrics.py`. |
| [pipacs/o2](https://github.com/pipacs/o2) | BSD-2-Clause | Spotify | Qt OAuth client, if sign-in ever moves onto the phone. |
| [tulir/whatsmeow](https://github.com/tulir/whatsmeow) (MPL-2.0), [asternic/wuzapi](https://github.com/asternic/wuzapi) (MIT), [WhiskeySockets/Baileys](https://github.com/WhiskeySockets/Baileys), [wwebjs/whatsapp-web.js](https://github.com/wwebjs/whatsapp-web.js) (Apache-2.0), [rmyndharis/OpenWA](https://github.com/rmyndharis/OpenWA) (MIT), [wppconnect-server](https://github.com/wppconnect-team/wppconnect-server) (Apache-2.0), [mimamch/wa-gateway](https://github.com/mimamch/wa-gateway) (MIT), [evolution-go](https://github.com/evolution-foundation/evolution-go) | as listed | WhatsApp | Gateways. wuzapi endpoints (read): session, messages (text, image, audio, document, video, sticker, location, contact, poll), users (check, info, avatar, contacts), chat (presence, read, download, react), groups, webhooks with HMAC. |
| [mautrix/whatsapp](https://github.com/mautrix/whatsapp), [mautrix/discord](https://github.com/mautrix/discord), [mautrix/slack](https://github.com/mautrix/slack) | AGPL-3.0 | all | Maintained bridges: how they backfill history, map receipts, reactions, edits. Reading only for MIT apps. |
| [tgalal/yowsup](https://github.com/tgalal/yowsup) | GPL-3.0 | WhatsApp | The old Python WhatsApp library Wazapp used. **Historical**: WhatsApp's old protocol is gone. |
| [d99kris/nchat](https://github.com/d99kris/nchat) | MIT | WhatsApp, Discord | C++ terminal client for Telegram, WhatsApp and Signal. Message cache, export, reactions, edit, forward, mentions. |

### 5C. Comparable apps on weak or old hardware (not the same app)
| Repo | License | Used in | What to take |
|---|---|---|---|
| [gtrxAC/discord-j2me](https://github.com/gtrxAC/discord-j2me) (455 stars) | MIT (read) | Discord | Discord on Java ME through HTTP + gateway **proxies** (same architecture as the relay). Feature list and the honest "Not implemented" list. Its README says it was inspired by an older Discord for Symbian. |
| [gtrxAC/Discofi](https://github.com/gtrxAC/Discofi) and Discofi-Android | MIT (read) | Discord | Successor: **proxyless** connectivity, inbox, jump to replies, multiple accounts. Its "Not planned" list (gateway without a proxy, sending attachments, friend requests, joining servers) is a risk checklist. States Symbian with the nnproject TLS patch is officially supported. |
| [gtrxAC/discord-wap](https://github.com/gtrxAC/discord-wap), [Droidcord](https://github.com/leap0x7b/Droidcord) | MIT | Discord | Ultra-light renderings of the same data. |
| [2b-zipper/TriCord](https://github.com/2b-zipper/TriCord) | GPL-3.0 (read) | Discord | Nintendo 3DS client (ARM11): QR + email login, replies, reactions, embeds, forum threads, multi-account, JSON themes, **crashes with too many servers** (a memory warning for Symbiscord direct mode), libopus + CA bundle bundled. |
| [cyan-2048/Discord4KaiOS](https://github.com/cyan-2048/Discord4KaiOS) (AGPL-3.0), [diamondburned/kaicord](https://github.com/diamondburned/kaicord) (GPL-3.0) | | Discord | Keypad/low-RAM UI patterns. |
| [damianolampisti00/Jukeberry](https://github.com/damianolampisti00/Jukeberry) | GPL-3.0 (read) | Spotify | **Closest match to Symspot**: BlackBerry 10 Spotify Connect over go-librespot + a gateway that sends **Opus**; queue editing via a small go-librespot patch; lock-screen and Bluetooth routing; one WebSocket with binary audio and cover frames. |
| [kiriharareinanya-code/SpotWear](https://github.com/kiriharareinanya-code/SpotWear), [Martinikaws/Astral](https://github.com/Martinikaws/Astral) | none / GPL-3.0 | Spotify | Wear OS: librespot on the watch, **preview fallback when Spotify refuses an audio key** (`AudioKey(0,1)`), colour extraction from cover art, sleep timer. |
| [rggammon/minuet](https://github.com/rggammon/minuet) | GPL-3.0 | Spotify | Slint touchscreen player on go-librespot's REST + WebSocket on `127.0.0.1:3678`; "playback must not depend on the UI". |
| [simpletoolsindia/nokia-whatsapp](https://github.com/simpletoolsindia/nokia-whatsapp) | none | WhatsApp | See 5A. |
| [likidu/podin](https://github.com/likidu/podin) and [qt-symbian-belle-starter](https://github.com/likidu/qt-symbian-belle-starter) | MIT | all | Belle device lessons (audio seek, data caging, SQL driver, artwork cache, SSL on C++ replies). |
| [Allstar12345/Star-Player-Symbian](https://github.com/Allstar12345/Star-Player-Symbian), [yeatse/RhythmBelle](https://github.com/yeatse/RhythmBelle) | MIT (per Belle Apps' notes / README) | Spotify | Media keys, background audio, persistent volume. |
| [huayuechenfeng/NIKINIKI](https://github.com/huayuechenfeng/NIKINIKI) | GPL-3.0 | Spotify, WhatsApp | Documents that the **built-in video player of N8/E7/X7/C7 shows a black screen** in some cases and hands off to the system player. Lessons for any video feature. |
| [marknotgeorge/BelleChat](https://github.com/marknotgeorge/BelleChat) | none | all | IRC for Belle with Qt Quick Components, split-screen keyboard. Ideas only. |

### 5D. Richer clients on other platforms (features and UX only)
| Repo | License | Used in | Notes |
|---|---|---|---|
| [sparklost/endcord](https://github.com/sparklost/endcord) | **source-available, forks that modify are not allowed** | Discord | The most feature-complete Discord TUI. **Read the feature list only; do not copy code.** Its list is a good checklist: forums and threads, folders, reply/edit/delete/react/poll, search, member list, role colours, GIF search, voice messages, notification settings, assist when typing channel/user/emoji, "no ghost pings". |
| [ayn2op/discordo](https://github.com/ayn2op/discordo) (5.9k stars), [chojs23/concord](https://github.com/chojs23/concord) (Rust), [Bios-Marcel/cordless](https://github.com/Bios-Marcel/cordless) (BSD-3, archived) | GPL-3.0 / other / BSD-3 | Discord | Gateway state handling, read-state UI. |
| [ouwou/acheron](https://github.com/ouwou/acheron), [mak448a/Qtcord](https://github.com/mak448a/Qtcord) (MIT), [txtsd/kind](https://github.com/txtsd/kind), [michioxd/bbcord](https://github.com/michioxd/bbcord) | GPL-3.0 / MIT | Discord | Qt Discord clients; what a Qt client keeps in memory per guild. |
| [kraxarn/spotify-qt](https://github.com/kraxarn/spotify-qt) (1.5k stars), [swiftify-org/swiftify](https://github.com/swiftify-org/swiftify), [fatyzzz/materialfy](https://github.com/fatyzzz/materialfy) | GPL-3.0 | Spotify | Qt/QML Spotify clients with librespot: library, queue, now-playing layout. GPL-3.0 is compatible with Symspot. |
| [Rigellute/spotify-tui](https://github.com/Rigellute/spotify-tui) (MIT), [aome510/spotify-player](https://github.com/aome510/spotify-player) (MIT) | MIT | Spotify | Library, queue and now-playing layouts, device switching. |
| [wptui](https://github.com/Andiveli/wptui) (MIT), [walite](https://github.com/antoinebaudrimont-beep/walite) (MIT), [whatscli](https://github.com/PalWorks/whatscli) (AGPL-3.0), [shukiv/whatsappgo](https://github.com/shukiv/whatsappgo) (GPL-3.0, Qt6/QML + whatsmeow), [carnager/whatsup](https://github.com/carnager/whatsup) (MIT, QML) | as listed | WhatsApp | Feature depth on a whatsmeow backend; QML chat views. |

## 6. Suggested order for the owner

1. **WhatsApp plan first**: it has the smallest code base, an existing harness, a closest-match reference (nokia-whatsapp) and the
   biggest visible feature gaps (video, documents, link previews, mentions, group info). Quick, visible wins.
2. **Discord plan second**: biggest code, most protocol surface, best reference library. The harness (X1) pays back most here.
3. **Spotify plan third**: it is the most complete app on paper (BitChord phases A-G, sleep timer, lyrics, replay) but every one of those phone-side items is `[~]` (built, never tried on an N8). Its first job is the hardware test the owner already wrote (`phone/TESTING.md`, `TESTING_BACK.md`), not more features. The Opus spike belongs to Discord (D8), not here.
4. In parallel, the owner does the hardware pass on Slack, because the Slack plan is the template and has never met a phone.

## 7. Slack notes (the owner has not tested Slack yet)

What I verified in `apps/slack` (and the monorepo README): it has a UI harness (`tools/uiharness`), a QML structure checker (`phone/tools/check_qml.sh`),
Node tests (`direct.test.mjs`, `render.test.mjs`, `render_parity.py`, `util.test.mjs`) and a fixture folder, **no LICENSE file**, and the
direct mode has no `supportsSsl()` check. The monorepo README says its build workflow is manual-only and it is not in Symstore yet.
Treat Slack as "built, never run": the first job is the hardware pass and the `docs/VERIFY-LIVE.md` list that the original plan defined.

References for Slack (research pass 2026-12-09, metadata only unless noted):
| Repo | License | Use |
|---|---|---|
| [rusq/slackdump](https://github.com/rusq/slackdump) | AGPL-3.0 | Best public reference for what the Slack web client API returns with a user session. Reading only (no license on Slack yet; the owner can choose AGPL or GPL for Slack, which would unlock copying). |
| [rusq/slackauth](https://github.com/rusq/slackauth) | MIT | How people obtain the web-session token and `d` cookie. |
| [wee-slack](https://github.com/wee-slack/wee-slack) | MIT | Python Slack client with threads, reactions, read markers, user-session login. |
| [jpbruinsslot/slack-term](https://github.com/jpbruinsslot/slack-term) (6.6k stars) | MIT | Small-screen channel list with unread markers. |
| [haskellcamargo/sclack](https://github.com/haskellcamargo/sclack) (2.5k stars) | GPL-3.0 | CLI client layout ideas. |
| [kurenn/slack-tui](https://github.com/kurenn/slack-tui), [oovets/slack_rust](https://github.com/oovets/slack_rust) | MIT / none | Newer keyboard-first Slack TUIs. |
| [EionRobb/slack-libpurple](https://github.com/EionRobb/slack-libpurple) | GPL-2.0 | Small readable Slack client in C. |
| [mautrix/slack](https://github.com/mautrix/slack) | AGPL-3.0 | Maintained handling of Slack quirks. |
| [scooterthedev/slacklet](https://github.com/scooterthedev/slacklet) | check | The Wear OS client the Slack plan was ported from (API shapes). |
| [hpnkv/symbian-platform](https://github.com/hpnkv/symbian-platform) | Apache-2.0 (metadata) | Native Symbian C++20 SDK with TLS 1.2/1.3 and WebSockets (bounded buffers, absolute deadlines). Checklist for a native direct mode; not Qt. |

Slack quality items that mirror the other plans: X1 (harness exists, run it and look at the screenshots), X2 (add the `supportsSsl()` and
`api.test` probe), X3 (trust model), X5 (notifications), X7 (hardware table), plus a license decision. A Slack `/goal` of the same shape as
the three below can be written after the owner's first hardware pass, when real bugs exist to fill the "evidence" column.

## 8. What was not verified in this research

- No code of the reference repos was built or run. READMEs and file lists were read for: discord-j2me, Discofi, Droidcord, TriCord,
  endcord, Jukeberry, go-librespot, minuet, SpotWear, spotify-qt (partly), nokia-whatsapp, OpenWA, wuzapi, nchat, Yappari. Everything
  else is GitHub metadata (stars, license, description, last update).
- License facts are GitHub's detector output; several repos show none or "other".
- Spotify facts come from the two changelog pages read on 2026-12-09 (February and July 2026) and the February 2026 blog post.
  The March and May 2026 changelogs were not read (March reverts some field removals).
- Claims about the three apps come from their READMEs, CLAUDE.md files, plans, journals, file listings and targeted greps.
  Nothing was run. Where a plan says "audit", it means exactly that.
- libopus on Symbian: a search found no existing Symbian port; feasibility is inferred, not shown.
