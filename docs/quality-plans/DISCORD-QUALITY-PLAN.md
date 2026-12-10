# Symbiscord quality plan: from "compiles" to "feels like Discord on a 2011 phone"

> Written to be handed to a fresh agent as a `/goal`, the same shape as the Slack plan (`SYMBSLACK-PLAN.md`).
> Read section 1 (rules) and section 12 (definition of done) first. Shared workstreams (X1-X9) and the license
> matrix are in [00-INDEX-AND-SHARED.md](00-INDEX-AND-SHARED.md); they are summarised here so this file stands alone.
> Research date: 2026-12-09. Facts about the code come from reading `apps/discord` (README, CLAUDE.md, docs/ROADMAP.md,
> docs/JOURNAL.md, `phone/pinning.h`, file listings, greps). Nothing was built or run.

## 0. Context and honest state

**Symbiscord** = a Discord client for the Nokia N8 (Symbian Belle, Qt 4.7, Qt Quick 1.1, 680 MHz ARM11). Two modes that
answer **one JSON protocol**: *relay mode* (Python/aiohttp relay signed in as the owner's own account; the phone talks plain HTTP
to it) and *direct mode* (`phone/qml/js/direct.js` answers the same protocol inside the app, on a C/C++ native layer with
vendored mbedtls). It already has a lot: DMs, servers, Mentions inbox, pins, reply/edit/delete/forward, reactions with bundled
Twemoji, voice messages (relay mode plays/records Opus via ffmpeg), GIF picker, photo sending, autocomplete for `@ # :`,
swipe gestures, outbox with nonces, mute (phone-only), status, background pop-ups, QR / token / "from a computer" sign-in.

Size (as of the research): phone QML/JS about 9.6k lines (`js/direct.js` 3132, `Client.qml` 1780, `ChatPage.qml` 1378),
relay Python about 3.6k lines, 90 Node tests in `phone/tests/direct.test.js` (1684 lines) plus emojibar, mute, qml-behavior and a Python
render-parity test, relay pytest suite (api, bridge, render, account, media safety), host-side C tests for `wire.c` and WebSocket framing.

**What is wrong, in order of importance:**
1. **Nothing has run on an N8.** `docs/ROADMAP.md` says so in its first lines ("The code is ahead of the hardware"). Every
   layout, speed, memory and TLS claim is unproven. The first job is to make failure visible: harness, device check, hardware table.
2. **No UI harness.** Slack and WhatsApp render their real QML on a desktop and fail on any QML warning; Discord only has Node logic
   tests and the monorepo-wide Qt 4 QML compile check (`tools/qml4check`, which proves syntax, not layout).
3. **Trust and TLS gaps in the phone layer:** relay certificate is pinned on first use by SHA-1 with no way to see or reset it
   (`phone/pinning.h:65-68`); a grep found **no `QSslSocket::supportsSsl()` check** anywhere outside vendored code, so a phone
   without a working Qt TLS stack fails with generic errors in direct mode.
4. **Feature gaps against the official app** (section 3): threads and forum channels are hidden, attachments other than photos,
   custom emoji/stickers as images, profiles, search, friend requests/new DM, synced notification settings, light theme,
   font size, multi-account, embed/link previews (audit).
5. **Monolith files** (`direct.js`, `Client.qml`, `ChatPage.qml`) where a bug in one corner can break another. CLAUDE.md already
   warns that a top-level function name collision in `direct.js` "silently replaces the earlier one".
6. **Voice is second class in direct mode** (no Opus), the one place the two modes differ on purpose.

**What is already right (do not "fix"):** protocol parity rule with parity tests; ES3-safe JS; no rich-text auto-detect on remote
strings; allow-listed media hosts; pairing server limits; token redaction; outbox with nonces; strict Base64 on both sides;
Discord IDs kept as strings (32-bit `qreal` on Symbian). These are good reasons to leave the architecture alone.

## 1. Rules of engagement

1. Work in `~/symbian-monorepo/apps/discord` on branch `quality/discord` from a clean `main` (the checkout may be on another app's
   branch; check `git status` first). **A push to `main` that touches `apps/discord/relay/` auto-deploys the production relay**
   (`.github/workflows/discord-deploy-relay.yml`, shared server, forced-command deploy with rollback) **and** a push that touches
   `apps/discord/phone/` builds a `.sis` that Symstore will serve. So: no merge, no push, no PR unless the owner asks; never touch
   `relay/deploy/` or the server unit; never widen the deploy key.
2. **Protocol parity is the first law.** Any change to `relay/symrelay/render.py` or a route in `relay/symrelay/api.py` needs the same change in
   `phone/qml/js/direct.js`, a parity test in `phone/tests/direct.test.js`, and a line in `docs/PROTOCOL.md` (and `docs/DIRECT-MODE.md`
   if the modes differ on purpose). The few deliberate differences go in one table in `docs/DIRECT-MODE.md`.
3. **Say what is and is not verified.** Use exactly three words in every status table and in the final report:
   *compile-checked* (CI .sis + `qml4check`), *rendered* (UI harness screenshot, desktop Qt 6), *verified on N8* (owner only; an agent never
   writes this). Nothing under `phone/` can run here.
4. No Discord token, relay key (`RELAY_KEY`), `relay/.env` or QR secret in chat, logs, tests or git. `*.token*` stays gitignored. The relay key is never baked into the `.sis`.
5. Ban risk is the owner's accepted trade-off but it must stay honest: no automation, no scraping, human-paced sends, `@everyone`/role pings blocked.
   **Every new feature that adds calls (search, profiles, friend requests, threads) gets a rate limit and a line in the README's ban-risk section.**
6. Keep ES3-style JS in QML (no `let/const/=>`, no template strings), QtQuick 1.1 / `com.nokia.symbian 1.1`, no `Qt.binding`. Timestamps and IDs are strings.
   `Text.PlainText` for anything remote; only relay-rendered `bodyHtml`/`reactLine` use `StyledText`.
7. Third-party code: MIT/BSD/ISC/Apache may be adapted with notice; **GPL/AGPL/source-available repos are read for ideas only** (Symbiscord is MIT).
   Never copy from endcord (source-available, forks not allowed) or from any repo without a license.
8. Commits: `Area: what changed` (`Relay:`, `Phone:`, `Direct mode:`, `Docs:`, `CI:`), with tests and docs in the same commit, ending with
   `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Update README, PROTOCOL, DIRECT-MODE, phone/README hardware checklist,
   JOURNAL and ROADMAP in the commit that changes the feature.
9. Leave small decision points with working defaults (owner is learning; CLAUDE.md lists the existing ones). List them in the final report. Do not block on them.
10. Never touch `phone/3rdparty/` (vendored mbedtls and qrcodegen).

## 2. Curated reference library (what to read, what to take, what is allowed)

Legend: **L** = license rule. "Take" = idea or protocol fact; "Copy" is only allowed for MIT/BSD/ISC/Apache.

### 2A. The same app for Symbian or its direct ancestors
| Repo | L | Take |
|---|---|---|
| [ruslang02/discord-symbian](https://github.com/ruslang02/discord-symbian) + [discord-symbian-server](https://github.com/ruslang02/discord-symbian-server) | GPL-3.0 per GitHub (older notes: none; **check the file**) | TypeScript-to-QML client with a Node proxy: how an earlier design handled channel lists, history paging and image sizing. Compare its feature list for gaps. Ideas only. |
| [CommunityPokeOrg/symbian-discord](https://github.com/CommunityPokeOrg/symbian-discord) | MIT | PyS60 + relay with `--mock`: simple demo-data layout; long-poll event shape. Copy allowed, but the code is small and old. |

### 2B. APIs and protocol documentation (usable even though not made for Symbian)
| Repo | L | Take |
|---|---|---|
| [discord-userdoccers](https://github.com/discord-userdoccers/discord-userdoccers) | docs ("other") | **The user-API reference.** Read before building anything below. Pages to read (`pages/resources/`): `channel.mdx` (threads, forum channels, message search), `message.mdx` (types, flags, embeds, stickers, polls, components), `user.mdx` (profile with mutual guilds), `relationships.mdx` (friend requests, blocking), `user-settings.mdx` + `user-settings-proto.mdx` (mute and notification settings that sync), `notification-center.mdx`, `emoji.mdx`, `sticker.mdx`, `presence.mdx`, `voice.mdx` (voice messages), plus authentication and gateway pages (identify, resume, `READY_SUPPLEMENTAL`, capabilities, read states, `zlib-stream`). Endpoint names listed below are from memory of this structure; **verify each against the page before coding** and record the check in `docs/VERIFY-LIVE.md`. |
| [dolfies/discord.py-self](https://github.com/dolfies/discord.py-self) | MIT | Already used by the relay. Compare its handling of threads, read states (`ReadState`), `user_guild_settings`, and `ack`/`mark unread` with `discord_bridge.py`. |
| [Rapptz/discord.py](https://github.com/Rapptz/discord.py) | MIT | Thread, forum, sticker and poll model classes: field names and types. |
| [bwmarrin/discordgo](https://github.com/bwmarrin/discordgo) | BSD-3 | Typed structs for every gateway event; good cross-check for a field you only know from a trace. |
| [diamondburned/arikawa](https://github.com/diamondburned/arikawa) + [ningen](https://github.com/diamondburned/ningen) | ISC | `ningen` is built for client authors: **read-state tracking, mute handling, member list, "last viewed" logic**. Compare with `core.py`'s unread markers. Copyable (Go; port the idea, not the code). |
| [mautrix/discord](https://github.com/mautrix/discord) | AGPL-3.0 | How a maintained bridge backfills history and deals with thread/forum/edit/reaction events. Reading only. |

### 2C. Comparable apps on weak hardware (the best source of *what to cut and what to keep*)
| Repo | L | Take |
|---|---|---|
| [gtrxAC/discord-j2me](https://github.com/gtrxAC/discord-j2me) (455 stars) | MIT | Discord on feature phones through a gateway proxy (the same shape as the relay). Its honest "not implemented" list is a ready-made risk list; its settings list (message count to load, avatar size, 12/24 h clock, theme, date format) are cheap features to copy. |
| [gtrxAC/Discofi](https://github.com/gtrxAC/Discofi) | MIT | Proxyless successor: **inbox** (mentions and replies in one view, like Symbiscord's Mentions tab), jump-to-reply, multiple accounts, "Not planned" list (attachments, joining servers, friend requests): confirm which of those Symbiscord should also *refuse*. Lists Symbian + the nnproject TLS patch as supported, which backs direct mode's assumption. |
| [2b-zipper/TriCord](https://github.com/2b-zipper/TriCord) | GPL-3.0 | 3DS ARM11 client. QR and email login, replies, reactions, embeds, **forum threads**, themes (JSON), multi-account, libopus + CA bundle shipped. FAQ: **crashes with too many servers**. Take: a guild/channel cap with a "load more" and a memory test in direct mode. Ideas only. |
| [gtrxAC/discord-wap](https://github.com/gtrxAC/discord-wap), [leap0x7b/Droidcord](https://github.com/leap0x7b/Droidcord) | MIT | Ultra-light rendering of the same data; what a message list can drop. |
| [cyan-2048/Discord4KaiOS](https://github.com/cyan-2048/Discord4KaiOS) (AGPL), [diamondburned/kaicord](https://github.com/diamondburned/kaicord) (GPL-3.0) | | Keypad/low-RAM patterns for channel switching and long lists. Ideas only. |
| [likidu/qt-symbian-belle-starter](https://github.com/likidu/qt-symbian-belle-starter), [likidu/podin](https://github.com/likidu/podin) | MIT | Device lessons on Belle (SSL on C++ replies, data-caging `exists()`, QSYMSQL, artwork cache, never write `Audio.position`), a **Device Check page** and a self-test pattern. Copy allowed. |
| [Symnok/SimpleJabber-Symbian](https://github.com/Symnok/SimpleJabber-Symbian) | MIT | **Certificate trust dialog with SHA-256 fingerprint and a forget action.** Model for the relay pin (section 4.1). |
| [qtinsider/meegram2](https://github.com/qtinsider/meegram2) | MIT | Telegram for the N9: chat bubble layout, list virtualisation, media viewer. Copyable ideas for the image viewer and chat list filter chips. |
| [Symnok/Symbigram](https://github.com/Symnok/Symbigram) | GPL-3.0 | Telegram on Belle: how a direct, TLS-from-the-phone client is organised (`core` vs `app` vs `qml`). Ideas only. |
| [hpnkv/symbian-platform](https://github.com/hpnkv/symbian-platform) | Apache-2.0 (metadata) | A Symbian C++20 SDK with TLS 1.2/1.3 and WebSockets (bounded buffers, absolute deadlines). Not Qt; a checklist for network-layer timeouts and memory bounds. |
| The nnproject TLS patch (the org is [github.com/nnproject](https://github.com/nnproject); find the exact repo from Discofi's README, I did not verify its name) | check | Describes the TLS patch the direct mode assumes. Read it, link it from `docs/DIRECT-MODE.md`, check which TLS 1.2 cipher suites and root certificates it ships. |

### 2D. Richer clients (feature checklist and UX ideas)
| Repo | L | Take |
|---|---|---|
| [sparklost/endcord](https://github.com/sparklost/endcord) | **source-available, no forks that modify** | Read the README feature list only: forums/threads, folders, search, polls, role colours, GIF search, voice messages, notification settings, "assist" (completing channel/user/emoji), no ghost pings. **Do not copy code.** |
| [ayn2op/discordo](https://github.com/ayn2op/discordo) (5.9k stars), [chojs23/concord](https://github.com/chojs23/concord), [Bios-Marcel/cordless](https://github.com/Bios-Marcel/cordless) (BSD-3, archived) | GPL-3 / other / BSD-3 | Gateway handling, unread rules, message-list scrolling on tiny screens. |
| [ouwou/acheron](https://github.com/ouwou/acheron), [mak448a/Qtcord](https://github.com/mak448a/Qtcord) (MIT), [txtsd/kind](https://github.com/txtsd/kind) | GPL-3 / MIT / GPL-3 | What a Qt client keeps per guild in memory; Qtcord is MIT and a Qt model/view reference. |

## 3. Feature parity matrix vs the official Discord mobile app

*Have* = in the README or ROADMAP as built. *Audit* = I did not find it documented; the agent must check the code and write the answer into this table in the PR/report.
*Verified on N8* is **not** a column: nothing has been.

| Area | Official app | Symbiscord today | Plan |
|---|---|---|---|
| DMs, group DMs, servers, channel lists | yes | have | audit: categories, collapsed categories, channel order, private channels hidden correctly |
| Send, edit, delete, reply, forward | yes | have (swipe to reply/edit) | |
| Reactions (unicode + custom emoji by name) | yes | have (picker, quick set, server emoji by name) | M5: custom emoji as small images (cache, `sourceSize`) |
| Mentions inbox | yes | have (7 days, grouped) | audit paging |
| Pinned messages | yes | have | |
| Voice messages | yes | have (relay: Opus via ffmpeg; direct: file only) | M8: Opus in direct mode (X4) |
| Photos | yes | have (send, shrunk, EXIF removed) | |
| Other attachments (PDF, ZIP, video, audio) | yes | **missing** (only photos and recordings) | M5: show name+size+type icon; download via relay to `E:\Downloads` |
| GIFs | yes | have (picker, tap to play) | |
| Embeds / link previews | yes | **audit** (README does not say) | M5: title, description, thumbnail; cap size |
| Stickers | yes | **audit** | M5: show a still or name, never animated Lottie |
| Polls | yes | **audit** | M6: render read-only (question + answers + counts) |
| Threads | yes | **missing** (hidden) | M4 |
| Forum channels | yes | **missing** (hidden) | M4 (read + reply) |
| Message search | yes | **missing** | M6 (relay-side, rate-limited) |
| Profiles (avatar tap) | yes | **missing** | M6: name, status, roles, "Message" |
| Member list / role colours | yes | **audit** (ROADMAP does not list it) | M6: role colour for author names if cheap |
| Friend requests, new DM | yes | **missing** | M6 (new DM first; friend requests only with owner's yes: ban risk) |
| Notification settings that sync | yes | phone-only mute, **no sync** | M7: read user-guild-settings, write mute from phone |
| Presence/typing of others | yes | typing shown; presence **audit** | |
| Markdown rendering (headers, lists, spoilers, `-#` subtext, timestamps, code with language) | yes | **audit** (`render.py` is 343 lines) | M3: conformance table from `discord-userdoccers` message docs |
| Mark as read / unread | yes | read sync; "mark unread" **audit** | M3 |
| Multi-account | yes | **missing** | M9 (decide; see MULTI-USER.md) |
| Light theme, font size | yes | **missing** | M9 |
| Edit history / "edited" mark, deleted-while-viewing | yes | **audit** | |
| Jump to date / first message | yes | no | skip |
| Voice and video calls | yes | **never** (N8 cannot, ban risk) | never |

## 4. Quality workstreams (what to fix, with evidence and cure)

### 4.1 Trust and TLS (cheap, high value)
- **Evidence:** `phone/pinning.h:65-68` hashes the certificate with SHA-1 because Qt 4's `QCryptographicHash` has no SHA-256 (the comment says so);
  trust is silent on first use; no UI to show or reset the pin; no `supportsSsl()` check.
- **Fix:**
  1. Compute SHA-256 with the vendored mbedtls (`phone/native/racrypto.c` already has `ra_sha256()`), keep SHA-1 only to read old pins and migrate them.
  2. First connection to a relay shows a **trust dialog**: host, certificate common name/issuer, SHA-256 fingerprint in groups of 4, "Trust" / "Cancel" (pattern from SimpleJabber). The owner's own relay can still be one tap; the point is that it is no longer silent.
  3. Settings → Connection: "Relay certificate" row with the fingerprint and "Forget".
  4. A changed certificate stops the app with a clear message (not a generic error) and the same dialog.
  5. Direct mode: before connecting, check `QSslSocket::supportsSsl()` and run the probe from 4.2; show the Qt TLS patch hint.
- **Test:** host-side C test for SHA-256 against vectors; QML behaviour test for the dialog state machine; harness screenshot of the dialog.
- **Caveat:** whether Reborn's Qt TLS patch honours custom trust settings is unproven; test on a phone before relying on it (hardware table row).

### 4.2 Device Check page + mode probe
- Reference: likidu's starter self-test; Symstore "Test this phone"; Symchat `client/probe/BelleProbe`; Symspot `PhoneTestPage.qml` (548 lines).
- Build `DeviceCheckPage.qml` reachable from Setup and from You → About: shows pass/fail/skip rows for: `supportsSsl()`, TLS 1.2 handshake to
  `discord.com` and `gateway.discord.gg` (direct mode), HTTP to the relay `/health`, relay version and `ffmpeg` flag, WebSocket + zlib-stream
  round trip, SQLite/LocalStorage write, free heap, free disk on `E:`, QtMobility audio recording and playback, image provider decode of a 1280 px JPEG (peak memory),
  Opus decode (after M8). One button **"Copy report"** (plain text, no token) to paste into an issue.
- `SetupPage.chooseMode(found)` uses the same probe so the first-run choice (default: direct) is based on measurements shown to the user.

### 4.3 UI harness (X1) and the desktop loop
- Copy `apps/whatsapp/tools/uiharness` to `apps/discord/tools/uiharness` and adapt: scenarios `setup`, `login`, `home-chats`, `home-servers`, `home-mentions`, `home-you`,
  `channels`, `chat` (text, reply, reactions, image, GIF still, voice), `chat-long` (200 messages), `pins`, `photo-picker`, `gif-picker`, `thread`, `forum`, `search`,
  `profile`, `device-check`, `trust-dialog`, `settings`, `offline`, `error`. The relay already has `--demo`; extend `demo.py` with a thread, a forum, an embed, a PDF, a poll, a sticker and a deleted/edited message so the scenarios have data.
- **Fails on any QML error or warning.** Saves PNGs to `dist/ui/`. Add `.github/workflows/discord-ui-tests.yml` (copy `whatsapp-ui-tests.yml`).
- Run `tools/qml4check/run.sh` as well (Qt 4 syntax). Add Discord folders to the `phone-qml4check.yml` matrix if missing.
- README note: the harness is not the phone (Belle theme, fonts and Qt 4.7 differ).
- Optionally look at [edips/MeeGo-Harmattan-for-Qt6](https://github.com/edips/MeeGo-Harmattan-for-Qt6) to make screenshots look more like a Nokia phone (not checked; do not spend more than an hour on it).

### 4.4 Code health (X9): split with tests around the seams
- **`direct.js` (3132 lines):** split into files that Qt 4 QML can import with `.pragma library` or `Qt.include`: `direct/http.js`, `direct/gateway.js`, `direct/store.js`,
  `direct/render.js` (parity with `render.py`), `direct/routes.js`, `direct/media.js`, `direct/auth.js`. First write **characterization tests**: run the existing 90 tests, record route
  outputs for a fixed fake-Discord script, and fail if any byte changes. Keep exported names stable. Add a test that scans for duplicate top-level function names (the collision CLAUDE.md warns about).
- **`Client.qml` (1780):** extract pure logic to `js/` (outbox, unread merge, chat ranking, reconnect backoff) with Node tests; leave the QML as wiring.
- **`ChatPage.qml` (1378):** extract the composer (autocomplete, drafts, voice, attachments) and the message-menu into components. Respect `MessageDelegate.qml`'s header comment (performance critical).
- Rule: after each split the Qt 4 check and the harness must be green, and the file must be shorter than before.

### 4.5 Performance and memory (X8)
- Write `docs/PERFORMANCE.md` with a **budget**: cold start to first paint, time to open a 50-message channel from cache, max images per screen, max rows alive, JS heap cap
  (README mentions a 64 MB cap, confirm the number in code), max guilds fully loaded, max cached channels (Slack plan: 8).
- Set `Image.sourceSize` everywhere (Nokia's Qt 4.7 "QML Performance" page); audit `MessageDelegate.qml`, server icons, avatars, emoji pictures. Nothing animated in delegates.
- **TriCord lesson:** it crashes with too many servers on a 3DS. Add a synthetic "huge account" fixture (200 guilds, 5000 channels, 20k members) to the Node direct-mode tests and measure the in-memory size of the bootstrap; cap what direct mode keeps; load guild details lazily.
- Battery: ROADMAP says the hidden long-poll's drain is unmeasured. Add a setting "While hidden: normal / slow (60 s) / off" and a hardware row to measure per hour.

### 4.6 Errors, offline and diagnostics
- Replace generic errors with a small catalogue (`js/errors.js`): relay unreachable / wrong key / certificate changed / TLS unsupported / session ended / rate limited (with seconds) / Discord refused (code) / no space.
  Each maps to one sentence and one action button (Retry, Change relay, Trust, Sign in).
- A **"Diagnostics" page**: last 50 connection events with timestamps (no tokens, no message text), copyable. Redaction test.
- Offline: outbox exists; add a visible "N waiting to send" in the chat list and a "retry all". Test with the harness `offline` scenario.

### 4.7 Notifications (X5)
- Today: discreet popup + tone + vibration, per-profile tone; no pull-down shade entry. Pigler (GPL) is not allowed in an MIT app. Options: (a) keep popups and add the quick-reply popup idea (sender, text, Reply / Open / Mark read; "2 of 3" navigation) from `nokia-whatsapp`; (b) ask the owner whether relicensing Symbiscord to GPL to use Pigler is worth it (decision D6 in section 11); (c) research Belle's universal indicator plug-in as a clean-room C++ job (`CAknDiscreetPopup` is what we use now).
- Add "remind me about unread mentions" (repeat at most 3 times, 5 min apart) as an option; default off.

### 4.8 Relay hygiene (X6)
- `/health` already exists; add `ffmpeg`, `proto`, `uptime`, `gateway_connected`, `last_event_age`. Rotate logs, flush SQLite on SIGTERM, `--mock` alias for `--demo`, refuse start without `RELAY_KEY`, per-phone key rotation (MULTI-USER.md has the design: invites, session secret per phone, tokens encrypted with a phone-held key). Keep deploy untouched.

## 5. UX specification deltas (Belle idioms)

- Keep the Belle frame: native `StatusBar`, `ToolBar` with Back bottom-left and Options bottom-right, `ContextMenu` for long-press, `ListItem`/`ListItemText`, `ScrollDecorator`, `BusyIndicator`, `QueryDialog` for confirms.
- **Theme:** keep the dark default but read colours from `platformStyle`; add **Light** and **System**. Add font size (Small/Normal/Large), message density (Compact/Cozy), 12/24 h clock (from discord-j2me's settings list), image quality (Low/Normal).
- **Chat list ergonomics:** filter chips *All · Unread · Mentions · DMs* on the Chats tab, in-list search of names, long-press menu: Mark read/unread, Mute (and sync after M7), Copy link.
- **Image viewer** page with pinch zoom (Symchat's `ImageViewerPage.qml`, MIT).
- **Thread/forum UI:** thread rows in a channel show reply count and last activity; forum channel opens a post list (title, tags, replies, last activity); a post opens like a channel.
- **Attachments row:** icon by type, name, size, "Download" (relay) or "Open in browser" (direct mode link).
- **Embeds:** compact card; at most one thumbnail; tap opens link in the phone browser (links, phone numbers and e-mail addresses open the right handler).
- **Accessibility:** touch targets at least 48 px, no hover-only states, text at least 15 px, one-thumb reach for primary actions, Back always works.

## 6. Protocol additions (extend `docs/PROTOCOL.md`; every one needs a relay route, a direct.js handler and a parity test)

*Endpoint names in the right-hand column are the likely Discord user-API calls from memory of the `discord-userdoccers` structure; verify each before use.*

| Phone route (new) | Meaning | Discord call to verify |
|---|---|---|
| `GET /threads?channel&archived` | threads of a text channel; active threads of a guild for the channel list | channel threads search / guild active threads |
| `GET /forum?channel&sort&tag&cursor` | forum posts | thread search in a forum channel |
| `GET /thread/messages` | same shape as `/messages` with `thread` id | channel messages |
| `GET /search?q&channel/guild&author&has&cursor` | message search, 25 results/page, rate-limited to 1 per 2 s | guild or channel message search |
| `GET /user?id` | profile: name, global name, avatar, bio, roles in guild, mutual servers (cap), status | user profile |
| `POST /dm/open {user}` | open or create a DM | create DM channel |
| `GET /embeds` is not a route: embeds ride on the message JSON as `embeds[]` | title, description, url, thumb path, provider | message embeds |
| `GET /attachment?channel&msg&idx` (relay) | stream or download a file to the phone's `E:\Downloads` with size limit | attachment CDN URL (allow-list) |
| `GET /settings/notifications`, `POST /settings/mute` | read and write mute/notification overrides | user guild settings / channel overrides |
| `GET /emoji?id` (exists as named), `GET /sticker?id` | small PNG, cached, `sourceSize` | CDN emoji/sticker |
| `GET /poll?channel&msg` or poll on the message JSON | question, answers, counts, ends at | message poll object |
| `POST /unread-from` | mark unread from a message | read state / ack |

Rules: message JSON additions are **optional fields** so an older phone ignores them; bump `/health.proto`; direct mode must answer the same JSON byte-for-byte for render output.

## 7. Direct mode specifics

- Direct mode depends on the Qt TLS patch (Reborn CFW); the Discofi README confirms Symbian + the nnproject patch works for another Discord client.
- Cannot encode or decode Opus today (M8 changes that). Until then: send recording as an audio file, play only plain audio files; the UI must say so in one line, not hide it.
- Token lives on the phone: README's risk text stays accurate; add a **"Sign out and wipe"** button (deletes token, cache, avatars, drafts) in Settings.
- `AnimatedImage` cannot read from an image provider: direct mode loads GIFs by raw allowed URL; keep the allow-list.
- Memory: see 4.5 (huge-account fixture, caps).

## 8. Phase plan (each milestone ends with tests green, docs updated, a commit)

| # | Milestone | Work | Exit criteria |
|---|---|---|---|
| D0 | Baseline | Branch, run all existing tests and record the counts, run `tools/qml4check`, write `docs/HARDWARE.md` (X7) with every checklist row from `phone/README.md` and `docs/ROADMAP.md` "Now". | Table exists; counts in README match; nothing marked verified. |
| D1 | Harness | 4.3: copy and adapt harness, demo data additions, CI workflow. | `python tools/uiharness/run.py --scenario all` passes; screenshots in `dist/ui/`; qml4check green. |
| D2 | Trust and TLS | 4.1 + 4.2: SHA-256 pin, trust dialog, forget, supportsSsl, Device Check page. | C tests for SHA-256; behaviour tests; harness shots; docs. |
| D3 | Render fidelity | Markdown conformance table (headers, lists, spoilers, subtext, timestamps, code language, mentions of roles/channels, custom emoji as `:name:`), embeds, stickers, polls read-only, edited/deleted marks, mark unread. | Conformance vectors in `test_render.py` and the JS parity test; harness `chat` shows each. |
| D4 | Threads and forums | Section 6 routes in relay and direct; UI per section 5; read + reply; unread for threads. | pytest + Node parity tests; harness `thread`, `forum`. |
| D5 | Attachments and media | Attachment rows, download to `E:\Downloads`, custom emoji/sticker images, image viewer, GIF quality setting. | Allow-list tests; size-limit tests; harness. |
| D6 | Search, profiles, DM start | Search, profile page, new DM; friend requests **only if the owner says yes** (ban risk). Rate limits and README risk text. | Parity tests; limits tested. |
| D7 | Notification sync and notifications | Read Discord mutes on bootstrap, write mute from phone, per-channel overrides; quick-reply popup; repeat reminder option; background cadence setting. | Tests with fake settings; `docs/HARDWARE.md` rows. |
| D8 | Opus spike (X4) | Benchmark libopus (BSD-3) decode on N8 via a tiny test app and, in parallel, an encoder; if cheap enough, native `opusdecoder` + `opusencoder` wrappers; direct mode plays/records real voice messages. If too slow, document "relay only" and stop. | Spike report in `docs/opus-spike.md` with numbers or "not measured: needs N8". |
| D9 | Health and polish | 4.4 splits, 4.5 budget and huge-account test, 4.6 errors + diagnostics, light theme, font size, density, `Sign out and wipe`, 4.8 relay hygiene, optional multi-account design. | Files shorter; all tests; budget doc; README status table honest. |

Ordering note: D0-D3 are low risk and fix the foundation; do not start D4 before D1 is green because every later UI needs the harness.

## 9. Verification (what the executing agent must run and report)

1. Relay: `cd apps/discord/relay && uv venv && uv pip install -e '.[test]' && .venv/bin/python -m pytest -q`.
2. Phone JS: `node --test apps/discord/phone/tests/` (parity tests need `relay/.venv`).
3. Native C: the host-side `slim` and `ws` tests from CLAUDE.md, plus the new SHA-256 test.
4. `tools/qml4check/run.sh` (Qt 4 QML/JS syntax).
5. UI harness: `python tools/uiharness/run.py --scenario all`, and the JS unit tests under PySide6 if copied (`test_util_js.py`).
6. `relay` demo: `python -m symrelay --demo`, then `curl /health`, `/bootstrap`, and each new route against the PROTOCOL.md table.
7. CI `.sis` build: **suggest** a manual run of `discord-build-sis.yml` for the branch (costs a Windows runner); do not run it unasked.
8. Real Discord: owner-driven, `docs/VERIFY-LIVE.md`: sign in, compare the channel list and unread with the official app, thread/forum read and reply, search, profile, mute sync both ways, 1 hour of gateway uptime.
9. Hardware: owner fills `docs/HARDWARE.md`.

Final report must contain: milestones done, test counts before/after, screenshots listed, items that are *compile-checked only*, items that need hardware, license notes for any reference that influenced code, the decision points.

## 10. Hardware checklist additions (owner only; none verified)

Rows to add to `docs/HARDWARE.md`, besides the existing ones in `phone/README.md`:
Trust dialog (show, accept, forget, changed cert); Device Check results on stock Belle, Delight CFW and Reborn CFW; direct mode TLS to `discord.com` and Tenor; cold start time; open a 50-message channel; scroll 200 messages (fps feel, memory);
huge-account bootstrap (peak memory, no crash); thread/forum open; image viewer pinch; download an attachment to `E:`; Opus decode of a voice message; quick-reply popup; battery per hour hidden in each polling mode; split-screen keyboard; light theme legibility in daylight.

## 11. Open decisions for the owner (defaults in brackets; do not block)

- D1: Trust dialog on every first relay connection, or only when the relay is not the built-in address [always].
- D2: Friend requests from the phone [not built; ban risk].
- D3: Photo and voice uploads on by default [on, documented].
- D4: Multi-account [design only, not built].
- D5: Default for hidden polling [normal].
- D6: Relicense Symbiscord to GPL-3.0 to allow Pigler-style notification shade entries and copying from the GPL Discord clients [no; keep MIT].
- D7: Show thread/forum channels in the Chats tab or only inside the server [only inside the server].
- D8: Opus in direct mode if the spike says it is only just fast enough [off by default, a setting].

## 12. Definition of done

- Every milestone D0-D9 either complete with tests, or clearly marked unfinished in the README with what remains. No stubs that look finished.
- Parity tests cover every new route; protocol doc, direct-mode doc, README, phone/README, JOURNAL and ROADMAP are updated.
- Harness runs in CI and the Qt 4 check is green; screenshots of every new screen.
- No secrets in git (`git log -p | grep -iE 'token|RELAY_KEY'` reviewed), redaction tests pass.
- README status table says honestly: compile-checked / rendered / **not verified on N8** for each feature group.
- No push, no merge, no deployment.

## 13. Risks

- **Nothing has been seen on hardware.** All numbers are estimates. The Opus spike may fail; threads/forums may be slow on 200+ posts.
- **ToS and ban risk grows with every new call type.** Search and profile lookups are the most "scraper-like"; limit and document.
- Discord changes the user API without notice; `docs/VERIFY-LIVE.md` tracks the endpoints that were verified live and when.
- A large refactor of `direct.js` can silently change output: characterization tests first, or do not start.
- Reference repos change or disappear; copy a minimal fixture into `phone/tests/fixtures/` instead of linking.
- Deploy mistakes: the relay is shared and auto-deploys from `main`; never merge relay changes casually.

## 14. Reading appendix (do this before writing code)

1. `apps/discord/CLAUDE.md`, `docs/PROTOCOL.md`, `docs/DIRECT-MODE.md`, `docs/MULTI-USER.md`, `docs/ROADMAP.md`, `docs/JOURNAL.md`.
2. `phone/qml/MessageDelegate.qml` (header comment) and `phone/README.md` (hardware checklist, performance notes).
3. `relay/symrelay/core.py` (unread, event hub), `discord_bridge.py`, `render.py`, `phone/tests/direct.test.js`.
4. discord-userdoccers pages named in section 2B.
5. discord-j2me and Discofi READMEs; TriCord FAQ; endcord README feature list (no code).
6. SimpleJabber trust dialog code; likidu `DEVICE_NOTES.md`.
7. Nokia "QML Performance" for Qt 4.7.

## 15. Ideas parking lot (not in scope, do only if everything above is done)

- Home-screen widget with latest pings (Belle HS widget publishing API).
- "Catch up" view: since you were away, show mentions and unread counts per server.
- Saved quick replies editable on the phone.
- Compact mode for the N8's 360x640 plus landscape layout for the keyboard.
- Export a channel's cached messages to a text file on `E:`.
- Image upload quality presets with an estimate of the upload size on mobile data.
