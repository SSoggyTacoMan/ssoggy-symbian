# Symchat quality plan: from "tested off-device" to a WhatsApp client you can trust on an N8

> Written to be handed to a fresh agent as a `/goal`, same shape as the Slack plan (`SYMBSLACK-PLAN.md`).
> Read section 1 (rules) and section 12 (definition of done) first. Shared workstreams (X1-X9) and the license matrix are in
> [00-INDEX-AND-SHARED.md](00-INDEX-AND-SHARED.md); the parts you need are repeated here.
> Research date: 2026-12-09. Facts about the code come from reading `apps/whatsapp` (README, CLAUDE.md, docs/PLAN.md, gateway/README.md,
> `relay/belle_relay/{app,openwa}.py`, `client/app/src/relay.cpp`, file listings, test names, greps). Nothing was built or run.

## 0. Context and honest state

**Symchat** = an unofficial WhatsApp client for the Nokia N8 (Symbian Belle, Qt 4.7, Qt Quick 1.1). The phone never talks to WhatsApp.
Chain: WhatsApp account ← **OpenWA** gateway (Docker, localhost only; the README says the default engine is the browser-free Baileys engine, the older PLAN.md says whatsapp-web.js: check which one `gateway/docker-compose.yml` actually uses)
← **relay** (Python, `relay/belle_relay`, about 4.5k lines: keys, per-key rate limits, SQLite cache, image downscale, voice conversion, long-poll) ← phone app (`client/app`, 6.1k lines QML + a small C++ shell:
`relay.cpp`, `platform.cpp`, `recorder.cpp`, `uploader.cpp`). Access by personal key (self-service sign-up capped, or `RELAY_SIGNUP=invite`). LAN only: the docs say never forward ports 8080 or 2785.

Done and tested off-device (README "Status" and the test names): chats and groups with avatars, search (chat names + cached messages), All/Unread/Groups filters, mark as unread, typing and recording indicators both ways, text, photos both ways with a zoom viewer,
stickers, voice notes both ways (recorded on the phone, converted by ffmpeg on the server), delivery and read ticks, unread counts, background notifications and vibration, drafts, links/phone numbers/e-mail addresses that open the phone's own apps,
Call option for ordinary calls, **reply (quote), react, edit own text in time, delete for everyone, forward**, QR and phone-number linking, invite codes, isolation test suite (key A can never see key B), strikes and cool-downs.
70+ automated relay tests. The README states what is *not* there: WhatsApp calls and statuses.

**What is wrong, in order of importance:**
1. **Never run against a real WhatsApp account, never run on an N8.** README: "not yet run against a real WhatsApp account", "device test pending". Everything about OpenWA's real behaviour (history shape, ack codes, media URLs, reaction events, session recovery) is inferred from docs and a **fake gateway** (`relay/tests/fake_openwa.py`, 252 lines).
   Two layers of unverified code stacked on each other.
2. **Gateway drift and ban risk are the existential risks.** WhatsApp's protocol changes; Baileys/whatsapp-web.js/whatsmeow fix things within days; the pinned OpenWA tag must be updated on purpose. A banned number cannot be fixed by anyone. The relay's limits (3 s gap, bucket of 5, 60/h, 300/day, existing chats only) are good; nothing yet watches for the signs of trouble (repeated disconnects, `logged out`, 403/ban-like webhooks).
3. **Media coverage is narrower than the official app**: no video, no documents/files, no location, no contacts, no link previews, no GIFs; unsupported types appear as `other`.
4. **The phone's trust model is SHA-1 pinning with no UI** (`client/app/src/relay.cpp:269-275`) and **no `supportsSsl()` check in the app** (only the probe app, `client/probe/main.cpp:15`, queries it). The design says "HTTPS if TLS 1.2 works, else plain HTTP on WPA2 WLAN": plain HTTP on the LAN with an API key in a header is the fallback, so a key on open Wi-Fi is sniffable. nokia-whatsapp (a J2ME cousin) signs requests with an HMAC and uses per-device pairing codes: a better fallback.
5. **Monoliths:** `relay/belle_relay/app.py` 1331 lines (routes, webhooks, search, actions, signup, media), `client/app/qml/ChatPage.qml` 1271, `main.qml` 622, `MessageDelegate.qml` 408.
6. **Deployment is manual and LAN-bound**: no health page that says which tools exist (ffmpeg, OpenWA version, engine), no backup/restore of the SQLite db, no log rotation, no admin overview.
7. **Voice is relay-converted only**; fine, but the phone cannot send or play Opus on its own (X4).

**Already good (do not redo):** desktop UI harness (`tools/uiharness`, Qt 6, fails on QML errors, CI lock file), `Util.js` unit tests, isolation suite, rate limits with strikes, idempotent sends by `client_id`, 404-not-403 isolation, per-chat drafts, optimistic send, banners (Reconnecting, Account unlinked, Slow down), Belle frame rules, invite codes, `BelleProbe` capability app, CI that carves the Qt SDK installer and checks digests, relay tests for session recovery and media sending.

## 1. Rules of engagement

1. Work in `~/symbian-monorepo/apps/whatsapp` on branch `quality/whatsapp` from a clean `main`. A push to `main` touching the relay deploys it (`.github/workflows/whatsapp-deploy-relay.yml`) and one touching the client builds a `.sis` for Symstore. No push, no PR, no merge unless the owner asks. Never touch `gateway/deploy.sh` or the server's compose file without the owner.
2. **Three words, never mixed**: *compile-checked* (CI `.sis` + `tools/qml4check`), *rendered* (`tools/uiharness` screenshot), *verified on N8* / *verified with a real account* (owner only; an agent never writes either). Fake-gateway tests are called "tested against the fake gateway".
3. **Ban safety is a feature.** No bulk, broadcast, auto-reply, scheduled send, contact scraping or presence spoofing. Every new send-like feature (media, forward, react, edit) shares the existing send budget and gets a test that proves it. Keep the README warning accurate.
4. Never log or commit: the OpenWA master key, relay keys, webhook secrets, pairing codes, session QR data, phone numbers (mask in logs). Test redaction.
5. Never tell anyone to forward ports 8080 or 2785 (existing CLAUDE.md rule).
6. ES3-style JS in QML (the existing `Util.js` style), QtQuick 1.1 and `com.nokia.symbian 1.1`, no `let/const/=>`; glyph PNGs come from `tools/make_icons.py` and `tools/make_emoji.py`, never by hand. After changing `relay/requirements.txt`, regenerate `tools/uiharness/requirements-ci.txt`.
7. **License:** Symchat is MIT. Copy only from MIT/BSD/ISC/Apache-2.0/MPL (file-level). **GPL/AGPL repos are read for ideas only** (WhatsBelle, wazapp, yowsup, mautrix, whatsappgo, whatscli). Repos with no license (nokia-whatsapp, NokiaWhatsApp_S3, Yappari) are read only.
8. Commits: `Area: what changed`, tests and docs together, ending with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Update README, `docs/PLAN.md` (or a new `docs/PROTOCOL.md`), `gateway/README.md` and the hardware table in the same commit as the feature.
9. Leave decision points with working defaults and list them in the final report.

## 2. Curated reference library

### 2A. Same app on Symbian/S60/old phones (the closest cousins)
| Repo | L | Take |
|---|---|---|
| [simpletoolsindia/nokia-whatsapp](https://github.com/simpletoolsindia/nokia-whatsapp) | none: read only | **Most similar design**: J2ME on a Nokia 5800 talking to an OpenWA bridge (the same gateway). Take the ideas: **HMAC-signed requests over plain HTTP** (so a LAN key is not sent in the clear), **per-device pairing code** to enrol a phone, **quick-reply popup** with ◀ 2 of 3 ▶ navigation and Reply/Open/Mark read, **hold-to-record mic with slide-to-cancel and lock**, save received media to the phone, call log, a help/install page on the server, optional unread reminders (2/5/15 min, three times). |
| [NovelProfessor/NokiaWhatsApp_S3](https://github.com/NovelProfessor/NokiaWhatsApp_S3), [NovelMessenger_S60v3](https://github.com/NovelProfessor/NovelMessenger_S60v3), [whatsapp-server](https://github.com/NovelProfessor/whatsapp-server) | README says Apache-2.0, no LICENSE file: treat as read only | Qt 4.7.3 widget client for S60 3rd/5th (not Belle QML) and its server: how an earlier Symbian client handled media and chats. **Do not run the `Sign4Ever.exe` re-signing tool its README mentions.** |
| [manojanasuri16/RetroWA](https://github.com/manojanasuri16/RetroWA) + [retrowa-relay](https://github.com/manojanasuri16/retrowa-relay) | MIT, **copy allowed** | PyS60 client for an N79 plus a Baileys relay: endpoint list, phone-friendly ffmpeg limits for audio/images, pairing flow. |
| [Alexander10Alv/wpjava](https://github.com/Alexander10Alv/wpjava) | none: read only | J2ME client + Baileys REST bridge (MySQL, push): how a minimal bridge models chats and media. |
| [msahincelen/belle-apps-AllYouNeed](https://github.com/msahincelen/belle-apps-AllYouNeed) `WhatsBelle` | GPL-3.0: ideas only | QR login, groups, voice notes, reactions, two accounts, Pigler notifications. Feature checklist for Belle. |
| [tgalal/wazapp](https://github.com/tgalal/wazapp), [tgalal/yowsup](https://github.com/tgalal/yowsup) | GPL-2/3: ideas only | N9 Harmattan QML chat UI. The protocol is dead; the UI layout is not. |
| [naikel/Yappari](https://github.com/naikel/Yappari), [smatkovi/yappari-leste](https://github.com/smatkovi/yappari-leste) | none | N900 Qt/C++ client; the Leste port talks to a whatsmeow daemon (thin client over a modern daemon: same idea as Symchat). |
| [qtinsider/meegram2](https://github.com/qtinsider/meegram2) | MIT, copy allowed | Telegram for the N9 (Qt Quick, tdlib): chat list, bubbles, media viewer, reply/forward UI. |
| [Symnok/Symbigram](https://github.com/Symnok/Symbigram) | GPL-3.0: ideas only | Telegram on Belle, TLS from the phone; code layout. |
| [marknotgeorge/BelleChat](https://github.com/marknotgeorge/BelleChat) | none | IRC client for Belle with Qt Quick Components and split-screen keyboard handling. |

### 2B. Gateways, libraries and protocol docs (usable although not made for Symbian)
| Repo | L | Take |
|---|---|---|
| [rmyndharis/OpenWA](https://github.com/rmyndharis/OpenWA) | MIT | What the relay uses today (REST v0.35.0 in `openwa.py`). Re-read its changelog for each pin bump; subscribe to releases. |
| [tulir/whatsmeow](https://github.com/tulir/whatsmeow) | MPL-2.0 | The most actively maintained Go library (multi-device). Read for event types and media download/upload rules; a possible second backend. |
| [asternic/wuzapi](https://github.com/asternic/wuzapi) | MIT | REST wrapper over whatsmeow: session, messages (text, image, audio, document, video, sticker, location, contact, poll), users (check, info, avatar), chat (presence, read, download, react), groups, HMAC webhooks. **A ready-made list of what a gateway exposes**; compare with OpenWA's coverage to find missing media types. |
| [WhiskeySockets/Baileys](https://github.com/WhiskeySockets/Baileys) | MIT | TypeScript library behind OpenWA's default engine: message types, ack codes, reaction and edit events, history sync. |
| [wwebjs/whatsapp-web.js](https://github.com/wwebjs/whatsapp-web.js) | Apache-2.0 | Browser-based engine: message object shape. |
| [wppconnect-team/wppconnect-server](https://github.com/wppconnect-team/wppconnect-server) | Apache-2.0 | Another REST server: endpoint naming, group info, status. |
| [mimamch/wa-gateway](https://github.com/mimamch/wa-gateway) | MIT | Small multi-session gateway on Baileys. |
| [evolution-foundation/evolution-go](https://github.com/evolution-foundation/evolution-go) | check | Go gateway with a large feature list. |
| [mautrix/whatsapp](https://github.com/mautrix/whatsapp) | AGPL-3.0: ideas only | **How a maintained bridge handles** backfill, receipts, reactions, edits, deletes, disappearing messages, polls, view-once, group metadata. Best source for edge cases. |
| [d99kris/nchat](https://github.com/d99kris/nchat) | MIT | C++ terminal client over whatsmeow: message cache, reactions, edit, forward, mentions, search, export. Compare feature set and its cache design. |

### 2C. Comparable low-resource clients (what to cut, what to keep)
| Repo | L | Take |
|---|---|---|
| [Andiveli/wptui](https://github.com/Andiveli/wptui), [antoinebaudrimont-beep/walite](https://github.com/antoinebaudrimont-beep/walite) | MIT | Tiny terminal clients: minimal feature sets that still feel complete. |
| [carnager/whatsup](https://github.com/carnager/whatsup) | MIT | QML chat views on a small footprint. |
| [shukiv/whatsappgo](https://github.com/shukiv/whatsappgo) | GPL-3.0: ideas only | Qt6/QML + whatsmeow desktop client: chat-list and conversation QML. |
| [PalWorks/whatscli](https://github.com/PalWorks/whatscli) | AGPL-3.0: ideas only | Terminal client; commands and shortcuts. |
| KaiOS WhatsApp clones, KaiBuoy, Pairline | various | Keypad UX: how to handle long chats, media and reply on a tiny screen. Licenses not checked. |
| [likidu/qt-symbian-belle-starter](https://github.com/likidu/qt-symbian-belle-starter), [likidu/podin](https://github.com/likidu/podin) | MIT | Device lessons (SSL on C++ replies, data-caging, QSYMSQL, artwork cache, never write `Audio.position`), Device Check page, self-test. |
| [Symnok/SimpleJabber-Symbian](https://github.com/Symnok/SimpleJabber-Symbian) | MIT | Certificate trust dialog (SHA-256 fingerprint, forget). |
| [huayuechenfeng/NIKINIKI](https://github.com/huayuechenfeng/NIKINIKI) | GPL-3.0: ideas only | Notes that N8/E7/X7/C7 built-in video player can show a **black screen** and that a hand-off to the system player works: read before adding video. |

## 3. Feature parity matrix vs the WhatsApp app

*Have* = README/tests. *Audit* = not documented; the agent must check. Nothing is verified on an N8 or with a real account.

| Area | WhatsApp | Symchat today | Plan |
|---|---|---|---|
| Chats, groups, avatars, unread, mute | yes | have | |
| Send text, reply, react, edit, delete for everyone, forward | yes | have (tested against fake gateway) | W2: re-verify with real account |
| Photos, stickers, voice notes (both ways) | yes | have | |
| Video | yes | **missing** (`other`) | W5: relay converts to 360p H.264; hand off to the system player (NIKINIKI warning) |
| Documents / files | yes | **missing** | W5: show name/size/type, download via relay to `E:\Downloads` |
| Location, contact cards | yes | **missing** | W5: show as text with a map link / vCard text |
| Link previews | yes | **missing** | W5: relay-side Open Graph fetch with allow-listed fetcher (SSRF-safe) |
| GIFs | yes | **audit** | W5 |
| Mentions in groups | yes | **audit** | W5 |
| Group info (members, admins, description) | yes | **audit** | W6 |
| Starred messages, pinned messages | yes | **missing** | W6 starred first (local per user) |
| Disappearing messages, view-once | yes | **audit** (must not leak) | W3 (treat as `other`, never cache view-once) |
| Polls | yes | **missing** | W6 read-only |
| Statuses | yes | **missing** (README says so) | never |
| WhatsApp calls | yes | **missing** (ordinary Call option exists) | never |
| Start a new chat with a number | yes | **never** (existing chats only: ban-risk rule) | keep |
| Search | yes | have (chat names + cached messages) | W6: server-side window around hits is built |
| Notifications | yes | popup + vibration in background | W7 quick-reply popup |
| Multi-account on one phone | yes | one key per phone | out of scope |
| Light/dark theme | system | follows Belle theme (`platformStyle`) | W8 font size |

## 4. Quality workstreams

### 4.1 Real-account verification (the biggest unknown)
- Create `docs/VERIFY-LIVE.md` (as in the Slack plan): a numbered list the **owner** runs against OpenWA with a spare number: link by QR and by code, history of 3 chats, send/receive text, photo, voice, sticker, reply, react, edit, delete for everyone, forward, typing/recording, ack ticks, group chat, disconnect/reconnect the server mid-chat, restart the relay, restart OpenWA, logout from the main phone, re-link. Each row: *pass / fail / untested*, date, OpenWA version, engine.
- Make the fake gateway **record-and-replay ready**: add a tiny `tools/record_openwa.py` that logs (with secrets and phone numbers redacted) the real webhook payloads and REST replies during the owner's live session, so the next agent can turn them into fixtures. Tests then "match recorded OpenWA vX payloads", not guesses.
- Every field the relay reads from OpenWA gets a `# VERIFY-LIVE` marker until a recorded payload covers it.

### 4.2 Gateway safety net
- **Health page** (`/health` stays unauthenticated and minimal; add authenticated `/admin/status` or a CLI `status`): OpenWA version and engine, ffmpeg present, relay version, uptime, per-session state, last webhook time, queue/send counters, db size, free disk.
- **Ban-risk watch:** log and surface (CLI `strikes` already exists) repeated `session.disconnected`, "logged out" reasons, repeated `429` from the relay limits, and a daily send count; add a conservative **global kill switch** (`RELAY_SENDS=off`) and a per-key "slow mode".
- **Pin and update procedure** in `gateway/README.md`: how to read the OpenWA changelog, bump the tag, run the isolation suite and the live checklist, roll back.
- **Backups:** `python -m belle_relay.admin backup` (SQLite online backup, no keys or media blobs unless asked) and a restore note; log rotation; flush on SIGTERM.
- **Second backend spike (optional):** wuzapi (whatsmeow) behind the same `openwa.py` interface to compare stability; write `docs/gateway-spike.md`; do not switch without the owner.

### 4.3 Trust and transport (X3)
- Replace silent SHA-1 pinning with: SHA-256 digest (compute with a small hash routine; Qt 4's `QCryptographicHash` lacks SHA-256, so decide between a vendored mbedtls SHA-256 as Discord does or showing both digests), a **trust dialog** at first connection showing host and fingerprint, **Forget** in Settings, and a clear "certificate changed" message.
- Call `QSslSocket::supportsSsl()` in the app (not only the probe) and show the **Device Check** result (4.4).
- **HTTP fallback hardening (from nokia-whatsapp):** when the phone cannot do TLS 1.2, sign requests with an HMAC (key never sent) and reject replays. The MAC must bind the **HTTP method and the full request target (path + query)**, the timestamp, the nonce and the body hash — otherwise an on-path attacker can redirect a signed `POST /link/start` to `POST /link/reset` (which logs the session out) without invalidating the signature; add a test that changing method or target invalidates it. Design in `apps/whatsapp/docs/PROTOCOL.md`, relay verifies, phone signs in `RelayNam::createRequest`. Make sure the API key is never in a URL. **Enrollment over plain HTTP is prohibited:** `/invite` must not return the new API key in its response body over HTTP — deliver the key only over TLS (or via the out-of-band pairing code), otherwise anyone on the path reads the key even though later requests are HMAC-signed.
- **Pairing:** keep invite codes; add the nokia-whatsapp style short **device pairing code** approved on the server (`admin approve ABCD-EFGH`) as an alternative to typing a 9-digit invite.
- SNI check: if the relay is ever put behind a shared nginx with several virtual hosts, test whether the phone's Qt sends SNI (X2 row).

### 4.4 Device Check and probe (X2)
- Promote `client/probe` ideas into the app: `DeviceCheckPage.qml` in Settings with pass/fail rows: `supportsSsl()`, TLS to the relay (version and cipher if Qt exposes it), `/health`, relay version, ffmpeg available, free heap, free disk on `E:`, image decode peak, audio record and play test (AAC), vibration, notification popup test, WebSocket-free long-poll round trip time. "Copy report" button (no key, no numbers).
- Keep `BelleProbe` as the tiny first-install capability app.

### 4.5 UI harness extensions (X1)
The harness exists. Extend scenarios to cover every new screen: `welcome`, `link-qr`, `link-code`, `chats`, `chats-filtered`, `chat-text`, `chat-reply`, `chat-reactions`, `chat-image`, `chat-sticker`, `chat-voice`, `chat-video`, `chat-document`, `chat-location`, `chat-linkpreview`, `chat-group`, `group-info`, `forward`, `search`, `settings`, `device-check`, `trust-dialog`, `offline`, `unlinked`, `rate-limited`.
Extend `tests/fake_openwa.py` with video, document, location, contact, poll, mention and link-preview payloads. Keep failing on any QML warning. Run `tools/qml4check/run.sh` and keep the folder in the `phone-qml4check.yml` matrix.

### 4.6 Code health (X9)
- **`relay/belle_relay/app.py` (1331 lines)** → package modules: `routes/chats.py`, `routes/messages.py`, `routes/media.py`, `routes/link.py`, `routes/admin.py`, `hooks.py` (webhook handling), `search.py`, `actions.py` (reply/react/edit/delete/forward). Characterization tests first: record every route's JSON for a scripted fake-gateway session and assert equality after the move; keep import paths for the admin CLI.
- **`ChatPage.qml` (1271)** → `Composer.qml` (draft, attach, mic), `MessageMenu.qml`, `ReplyBar.qml`, `SearchBar.qml`; `MessageDelegate.qml` stays flat and fast.
- `Util.js` stays pure and under test; add tests for each new helper.
- Rule: files get shorter; harness and relay tests green after every move.

### 4.7 Performance (X8)
- Budget in `docs/PERFORMANCE.md`: history cap (100 messages in memory per chat, as PLAN.md says), images per screen, cold start, chat list build time with 200 chats (`ChatListPage.qml` already rebuilds without copying when unfiltered; keep), max cached media.
- `Image.sourceSize` everywhere; flat delegates; no per-row timers; no animation in lists; hardware row for `cacheBuffer`.
- Relay: cache audio and image conversions (exists), cap ffmpeg concurrency and run time, delete stale conversions, size limits per upload (photo shrink and voice length cap in tests).

### 4.8 Notifications (X5)
- Today: discreet popup + vibration + tone in the background, 25 s long-poll backing off to 60 s idle, toggle in Settings.
- Add the **quick-reply popup** idea: sender, preview, Reply / Open / Mark read, "1 of 3" navigation; optional reminder (2/5/15 min, max 3) default off. Pigler is GPL-3.0: **not allowed in MIT Symchat** (decision D5).
- Per-chat mute and a global quiet-hours schedule on the phone.

### 4.9 Voice and media quality
- **Hold-to-record** with slide-to-cancel and lock (nokia-whatsapp), a visible timer and level meter, a max length matching the relay limit, "tap to preview before sending" option. Check `recorder.cpp` (143 lines) against QtMobility on Belle.
- Voice playback: waveform or progress, speed 1x/1.5x (only if the phone's player supports `playbackRate`: audit), auto-advance to the next voice note.
- Photo sending: camera + gallery pick, caption, EXIF stripped on the phone (as Symbiscord does) or on the relay, size ladder (Low/Normal).
- Receive: save to `E:\Images` / `E:\Downloads` (nokia-whatsapp "save media").
- X4 (Opus): the phone cannot decode WhatsApp's Opus; the relay converts to AAC. Keep that; do not wait for a native Opus module.

## 5. UX specification deltas
- Keep the Belle frame (native `StatusBar`, toolbar Back left/Options right, `ContextMenu`, `ListItem`).
- **Chat list:** filter chips exist; add a long-press menu parity (Mark read/unread, Mute, Delete, **Archive** locally), an unread-first option, empty states ("All caught up").
- **Conversation:** swipe-to-reply (as Symbiscord), tap quote to jump, unread divider, "scroll to bottom" button with count, long-press reaction row, ticks as already specified, "edited" and "deleted" labels, link detection (exists).
- **New message types:** video thumbnail with a play button, file row (icon, name, size, download), location row ("Open in Maps" via the phone's maps app), contact row (name + number, "Add to contacts"), link-preview card (title, description, one thumbnail), poll read-only.
- **Group info page:** name, description, members (cap), admins, "Add/Remove" never offered.
- **Settings:** server and key, certificate (fingerprint + Forget), notifications, theme/font size, text size of bubbles, send-on-Enter, storage (cache size, clear), Device Check, About with the ban-risk text.
- Accessibility: 48 px targets, text at least 15 px, one-thumb reach, no hover states.

## 6. Protocol additions (phone ⇄ relay, document in `docs/PROTOCOL.md`; there is only the table in PLAN.md section 3 today)
- `GET /messages` adds optional `video`, `file {name,size,mime}`, `location {lat,lon,label}`, `contact {name,numbers}`, `preview {title,desc,thumb}`, `poll {q,options,counts}`, `mentions[]`, `starred`, `ephemeral`.
- `GET /media/{id}/video` (360p H.264, size cap), `GET /media/{id}/file` (stream with `Content-Disposition`, size cap), `GET /media/{id}/thumb`.
- `POST /messages/{id}/star`, `GET /starred`, `GET /groups/{id}` (info), `POST /messages/document` is **not** added (sending arbitrary files is a ban/abuse risk; decide with the owner).
- `GET /admin/status` (authenticated), device approval endpoints for pairing codes.
- Every field optional; bump `/health.version` and add `proto` so old phones ignore new fields.

## 7. Phase plan (each milestone ends with tests green, docs updated, a commit)

| # | Milestone | Work | Exit criteria |
|---|---|---|---|
| W0 | Baseline | Branch; install ffmpeg; run relay pytest, uiharness, `test_util_js.py`, `qml4check`; record counts; write `docs/HARDWARE.md` (X7) and `docs/PROTOCOL.md` from PLAN.md; list every "pending" item from README/PLAN. | Counts in README; tables exist; nothing marked verified. |
| W1 | Verification scaffolding | 4.1: `docs/VERIFY-LIVE.md`, `# VERIFY-LIVE` markers, `tools/record_openwa.py`, redaction tests. | Redaction test; checklist complete; **owner runs it** (pending flag if not). |
| W2 | Gateway safety net | 4.2: status/CLI, ban-risk watch, kill switch, backup, pin procedure. | Tests for kill switch and backup; docs. |
| W3 | Trust and transport | 4.3: SHA-256, trust dialog, forget, `supportsSsl`, HMAC fallback, device pairing code; 4.4 Device Check page. | Relay tests for HMAC (replay, skew, tamper); harness shots; hardware rows. |
| W4 | Harness and code health | 4.5 + 4.6 splits with characterization tests, 4.7 budget. | Files shorter; same route JSON; CI green. |
| W5 | Media types | Video, files, location, contacts, link previews, GIFs, mentions; view-once/ephemeral handling (never cached). | Fake-gateway payloads; size-cap and SSRF tests (link preview fetcher allow-list, private-IP block, timeouts); harness. |
| W6 | Groups, starred, polls, search polish | Group info, starred messages, poll read-only, search UX. | Tests; harness. |
| W7 | Notifications and voice UX | 4.8 quick-reply popup, reminders option, quiet hours; 4.9 hold-to-record, preview, save media. | Behaviour tests; hardware rows. |
| W8 | Polish and docs | Font size, theme check, storage settings, README status table, `gateway/README.md` update, final report. | Honest status table. |

## 8. Verification (what the executing agent runs and reports)
1. `cd apps/whatsapp/relay && python -m pytest -q` (ffmpeg installed).
2. `python -m pytest -q tools/uiharness/test_util_js.py` and `python tools/uiharness/run.py` (screenshots in `dist/ui/`).
3. `tools/qml4check/run.sh` (Qt 4 syntax).
4. Isolation suite still green; add isolation tests for every new route (404 not 403).
5. Relay with the fake gateway: `curl` each new route; check the JSON against `docs/PROTOCOL.md`.
6. CI `.sis`: **suggest** `whatsapp-build-sis.yml` for the branch; do not run it unasked.
7. **Real account** (owner): `docs/VERIFY-LIVE.md`. **Hardware** (owner): `docs/HARDWARE.md`.
Final report: milestones, test counts before/after, screenshots, what is only tested against the fake gateway, what needs the owner, license notes for each reference that influenced code, decisions needed.

## 9. Hardware checklist (owner only; none verified)
Install `.sis`; Device Check results on stock Belle / Delight / Reborn; trust dialog; HTTPS to the relay and the HMAC HTTP fallback; QR link and code link from the N8; chat list with 100+ chats (scroll feel); open a 100-message chat; image viewer pinch; record 10 s voice note (hold, cancel, lock); play voice notes in a row; background notification with the screen off; quick-reply popup; battery per hour with the long-poll in each mode; split-screen keyboard; video hand-off to the system player (black screen risk); file download to `E:\Downloads`; Call key; relay restart while a chat is open; Wi-Fi drop and rejoin.

## 10. Open decisions for the owner (defaults in brackets)
- D1: Allow sending documents/files from the phone [no: read only].
- D2: Link previews on the relay [on, with strict allow-list and private-IP block].
- D3: Second gateway backend (wuzapi/whatsmeow) [spike only].
- D4: Global kill switch default [off, available].
- D5: Relicense Symchat to GPL-3.0 to allow Pigler and copying from WhatsBelle/whatsappgo [no: keep MIT].
- D6: Video support [view only through the system player].
- D7: Reminders for unread [off].
- D8: Open sign-ups default [as today: open, capped; owner may prefer invite-only].

## 11. Risks
- **WhatsApp bans** unofficial clients and may change the protocol at any time; gateways lag behind; nobody can undo a ban.
- Two layers (OpenWA + relay) have never met a real account; fake-gateway tests prove only what the fake says.
- Link preview fetching is an SSRF risk if not locked down.
- HMAC fallback must be implemented carefully (constant-time compare, replay window); do not invent crypto: use HMAC-SHA256 with a timestamp and nonce.
- Hardware unknowns: TLS on Reborn, video playback, recording on Belle, background polling battery.
- Reference repos change or vanish: copy minimal fixtures, do not link.
- Trademark: keep the neutral name and "unofficial" notice.

## 12. Definition of done
- Milestones W0-W8 complete with tests or clearly marked unfinished with what remains. No stubs that look finished.
- Isolation suite and all relay tests green; harness and Qt 4 check green; redaction tested.
- `docs/PROTOCOL.md`, `docs/VERIFY-LIVE.md`, `docs/HARDWARE.md`, `docs/PERFORMANCE.md` exist; README status table separates *tested against fake gateway* / *rendered* / *compile-checked* / **not verified with a real account or on an N8**.
- No secrets or phone numbers in git; no push, merge or deploy.

## 13. Reading appendix (before writing code)
1. `apps/whatsapp/CLAUDE.md`, `README.md`, `docs/PLAN.md`, `gateway/README.md`.
2. `relay/belle_relay/app.py`, `openwa.py`, `limits.py`, `db.py`, `media.py`, `convert.py`, `admin.py`; `relay/tests/fake_openwa.py`, `test_message_actions.py`, `test_isolation.py`.
3. `client/app/src/relay.cpp`, `platform.cpp`, `recorder.cpp`; `client/app/qml/ChatPage.qml`, `MessageDelegate.qml`, `main.qml`, `js/Util.js`; `tools/uiharness/run.py`.
4. nokia-whatsapp README; OpenWA changelog; wuzapi API list; mautrix/whatsapp docs on edge cases.
5. likidu `DEVICE_NOTES.md`; Nokia "QML Performance".

## 14. Ideas parking lot
- A one-page help/install site on the relay with the OTA link and a QR code (nokia-whatsapp and Symstore style).
- Chat export to a text file on `E:`.
- Per-chat "save media automatically" off by default.
- A "catch-up" digest of unread chats at the top of the list.
- Quiet-hours and "Do not disturb" synced from the relay.
- Optional `docker-compose` profile with a read-only dashboard.
