# Journal

What got built, when, and what was learned on the way. Newest first. Add an entry for each
meaningful batch of work; keep it short and say what is still unverified.

## 2027-01-02 — Rows that don't overlap, plainer wording (branch `ui/less-slop`)

- Channel, forum and settings rows drew their second line on top of the title. All three now stack the two lines;
  settings rows share the new `SettingRow.qml`, which grows with its text instead of cutting it off.
- Shorter settings hints and error messages that say what to do next. No protocol change.
- The UI harness's `settings` scenario now also shows the lower half of the You tab.
- Rendered in the Qt 6 harness only; not verified on N8.

## 2026-12-28 — One relay, several people

- `RELAY_USERS=2` or more: single-use invites (`symrelay --invite`), a session secret per phone,
  Discord tokens encrypted with it, and a separate connection, event log, limits and picture cache
  per person. Sign out ends the Discord account on every phone and revokes the token.
- The phone takes an invite code where it took the relay key. Single-user relays work as before.
- Evidence: relay pytest, Node and harness. Fake Discord only; not tried on an N8.

## 2026-12-25 — Sentry reports carry no private data (branch `sentry-privacy`)

- **Privacy bug fixed.** The Sentry reporting added on 2026-12-18 used the SDK's defaults. With a DSN set, an error
  sent the request body (message text), local variables, signed links from log lines and info lines to Sentry.
  Reproduced on sentry-sdk 3.1.0 with a recording transport. `observability.py` now switches that collection off
  and redacts what is left; `tests/test_observability.py` failed on the old code.
- **Ban risk fixed.** The SDK also added `sentry-trace` and `baggage` headers, which no real client sends, to every
  aiohttp request: sign-in, the token check, media downloads and uploads. discord.py-self's own API and gateway calls
  go through curl_cffi and never had them. Switched off and tested.
- `SENTRY_DSN` in `.env` was ignored, because Sentry started before the file was read. It works now.
- Known gap: an unhandled handler error is a Sentry log entry, not an issue (`api.py` middleware catches it first).
- Tests: relay 142 pytest, ruff clean. No phone or protocol change. Never tried against a real Sentry project.

## 2026-12-12 — Hygiene pass (branch `quality/continuous-all-apps`)

- **Packaging bug fixed:** 8 files were missing from `phone/symbiscord.qrc` —
  DeviceCheckPage, DiagnosticsPage, ForumPage, ImageViewerPage, SearchPage, TrustDialog,
  UserProfilePage and `js/errors.js` (imported by Client.qml). The release build loads
  `qrc:/qml/main.qml`, so on a phone the failed `js/errors.js` import alone would have
  dropped the app to the LoadError screen; the desktop harness copies the qml tree and
  never noticed. New `phone/tools/check_qml.sh` (import whitelist, ES3 scan, qrc
  completeness both directions) and `phone/tests/source-guards.test.js` (same guards in
  the Node suite, comments/strings/regexes stripped, plus a duplicate-top-level-name scan
  for the `.pragma library` files) keep it from regressing.
- **CI gap closed:** new `.github/workflows/discord-relay-tests.yml` runs ruff +
  compileall + the 98 relay pytest and the 124 Node phone tests on push/PR (previously
  only inside the main-branch deploy), plus a no-tokens/no-RELAY_KEY grep.
- Relay linted with ruff like the slack relay (7 findings fixed: unused import/loop vars,
  two stray f-strings); ruff added to the relay's test extra.
- Phone: `sourceSize` added where missing (chat GIF, QR code, GIF preview, image viewer
  capped at 2048 px for the 4x zoom cap); dead `str()` helper removed from direct.js.
- Tests: relay 98 pytest, phone 124 Node, C slim/ws OK, UI harness 19 scenarios 0 errors.
  Compile-checked + rendered; not verified on N8.

## 2026-12-12 (later) — more hygiene on `quality/continuous-all-apps`

- Relay: SIGTERM/SIGINT now reach the shutdown path (signal handlers set an event instead
  of `Event().wait()` forever), so the deploy script's stop flushes and closes SQLite and
  exits 0 — process-level test `tests/test_shutdown.py`. 99 pytest.
- Phone (whatsapp + ao3): `sourceSize` added where a network image lacked it — sticker
  (140), video-still card (card size), link QR (240), ao3 book cover (display size).
  WhatsApp harness `media` + `link`: 0 errors.

## 2026-12-11 — Quality plan D9: health and polish (branch `quality/discord`)

- Errors: `js/errors.js` catalogue (one sentence + one action per failure kind; tested to contain
  no secrets) now drives `failConnection` wording; new **Diagnostics** page (You → Diagnostics)
  lists the last 50 connection events (timestamp + status/code only) with a copy button.
- Offline: the home screen shows "N waiting to send — tap to retry all" (`waitingCount` /
  `retryAll`, outbox rev-bumped) on top of the existing per-message states.
- Theme: light theme (flips `platformInverted` too) and font size Small/Normal/Large via
  `theme.js apply()` at startup (pragma-library vars are shared but bindings don't re-evaluate,
  so a change applies on next start — the toast says so). Settings rows added.
- **Sign out and wipe** (You → …): signs out and drops the whole local kv store (token in direct
  mode goes with the logout), drafts, mutes, caches, voice files; next start shows setup.
- Relay hygiene: `/health` now reports `proto`, `uptime`, `ffmpeg`, `gateway_connected`,
  `last_event_age`; `--mock` is an alias of `--demo`; start still refuses to run without
  RELAY_KEY. Deploy untouched.
- Performance: `docs/PERFORMANCE.md` with budgets; huge-account fixture test (200 guilds /
  5000 channels / 20k members): bootstrap JSON 0.95 MiB, member map capped at 3000, no crash —
  the TriCord "too many servers" lesson covered by `direct.test.js`.
- Not done (listed in README): the deep monolith splits of `direct.js` / `Client.qml` /
  `ChatPage.qml` — the Node behavior harness extracts methods by name from the monoliths, so a
  multi-file split needs the vm loader to concat libraries first; characterization tests exist and
  green, the split is mechanical follow-up.
- Tests: relay 98 pytest, phone 121 Node, harness 19 scenarios 0 errors. Compile-checked +
  rendered (UI harness); not verified on N8.

## 2026-12-11 — Quality plan D8: Opus spike (report only) (branch `quality/discord`)

- `docs/opus-spike.md`: the question (can the N8 decode/encode 21 kbit/s mono Opus voice in
  realtime), the evidence (TriCord on 3DS ARM11 bundles libopus), what was measured here —
  `phone/native/tests/opus_bench.c` on this Mac: 1112× realtime decode, 0.9 ms CPU per audio
  second, avg 21.4 kbit/s payload — **host arm64 numbers, not the N8**. All N8 rows (O1–O3) are
  "not measured: needs N8", with the decision rule for what gets built if they pass.
- No Opus code in the app: direct mode stays "recordings as audio files" until the N8 spike.

## 2026-12-11 — Quality plan D7: notification sync and alerts (branch `quality/discord`)

- Synced mutes, both modes, parity-tested: `GET /settings/mutes` (Discord user-guild-settings per
  guild, ≤ 30, read-limited; guild mutes + channel overrides with mute end times) merged into the
  phone's mute map on bootstrap, and `POST /settings/mute` (`{id, kind, guild?, on}`) writing back
  through PATCH — send-bucket limited, README ban-risk updated. Direct mode fetches the settings
  per guild over REST because `wire.c` drops `user_guild_settings` (memory); the difference is in
  `docs/DIRECT-MODE.md`. Endpoints verified vs userdoccers → `docs/VERIFY-LIVE.md`.
- Alerts: pings while the app is in the foreground now queue into a quick-action banner
  (sender + text, "n of m" ◀ ▶ navigation, **Open** / **Mark read**) — the nokia-whatsapp pop-up
  idea, in-app, since `CAknDiscreetPopup` has no buttons. Hidden, the system pop-up is unchanged,
  plus an optional "remind about unread mentions" (system pop-up repeated ≤ 3 times, 5 min apart,
  default off).
- Background cadence setting "While hidden: normal / slow / off": slow polls ~once a minute, off
  stops the long-poll while hidden (a 30 s timer re-checks so foregrounding resumes immediately).
  `docs/HARDWARE.md` H44 measures the battery per mode on the N8.
- Tests: relay 97 pytest, phone 117 Node (incl. qml-behavior updates for the banner/reminders).
  Compile-checked + rendered (UI harness); not verified on N8.

## 2026-12-11 — Quality plan D6: search, profiles, new DMs (branch `quality/discord`)

- New routes, both modes, parity-tested: `GET /search?q&channel|guild[&author][&has][&cursor]`
  (25/page, `{q, scope, messages, total, next}`), `GET /user?id[&guild]` (profile card: name,
  avatar, bio, status, roles ≤ 12, mutual guilds ≤ 10), `POST /dm/open {user}` → `{channel}`.
  Discord endpoints verified against userdoccers (channel/guild messages/search params
  content/author_id/has/limit 1–25/offset ≤ 9975; users profile mutual_guilds; create DM
  `POST /users/@me/channels`) — `docs/VERIFY-LIVE.md`.
- Rate limits (README ban-risk updated): search has its **own bucket, 1 per 2 s, no burst**
  (`Relay.search_bucket` / `direct.js searchBucket`); profiles use the read bucket; `dm/open`
  counts against the send bucket. Friend requests deliberately not built (plan decision D2).
- Deliberate direct-mode differences, documented in `docs/DIRECT-MODE.md`: search runs over the
  local message cache instead of Discord's search endpoint; profiles lack bio/status (not
  cached from the gateway); dm/open is identical.
- UI: chat menu "Search in channel…" → `SearchPage.qml` (results open the chat at the message);
  avatar tap → `UserProfilePage.qml` with a Message button that opens/creates the DM.
  Harness scenarios `search` and `profile` cover both.
- Tests: relay 96 pytest, phone 116 Node, harness 19 scenarios 0 errors. Compile-checked +
  rendered (UI harness); not verified on N8.

## 2026-12-11 — Quality plan D5: attachments and media (branch `quality/discord`)

- New route, both modes, parity-tested: `GET /attachment?channel&msg[&idx]`. Relay mode streams
  the bytes (Discord CDN allow-list, ≤ 25 MiB → `413 too_big`, `400 bad_url` off the CDN, rate
  limited like other listings, `X-File-Name` header); the phone's `native.saveAttachment` saves
  to `E:\\Downloads\\Symbiscord` with a sanitised name and aborts mid-stream over the cap. Direct
  mode answers JSON `{url, name, size, ...}` instead (no relay to proxy bytes) and the phone
  downloads the CDN URL itself with the same allow-list in `native.cpp`. The mode difference is in
  `docs/DIRECT-MODE.md`; README ban-risk covers the new call type.
- Message JSON: attachments gained `url` (CDN source), messages gained `emojis`
  (`render.emoji_view` / `direct.js emojiView`, parity via `render_parity.py`): custom emoji render
  as small static PNGs (`/media?s=32&u=…/emojis/<id>.png`, ≤ 8, deduped) in a row under the text —
  StyledText can't do inline images on Qt 4.7. Animated (`a_`) emoji get the static PNG.
- UI: attachment rows are tappable (`[file] name (size)` → download + toast), photos/GIF
  stills/stickers open the new pinch-zoom `ImageViewerPage.qml`, Settings gained GIF quality
  (Normal 200 px / Low 120 px stills, `util.gifSrc`). Harness `media` scenario covers download +
  viewer; demo data gained a PDF attachment and a custom-emoji message.
- Tests: relay 95 pytest, phone 114 Node, harness 17 scenarios 0 errors. All compile-checked +
  rendered (UI harness); not verified on N8.

## 2026-12-11 — Quality plan D4: threads and forums (branch `quality/discord`)

- New routes, both modes, parity-tested: `GET /threads?guild|channel[&archived]`,
  `GET /forum?channel[&sort&tag&cursor]`, `GET /thread/messages` (alias of `/messages`).
  Discord endpoints paper-verified against userdoccers (threads/active, threads/search with
  sort_order/tags/offset, threads/archived/public, guilds threads/active; thread channel types
  11/12/15, thread_metadata, applied_tags) — recorded in `docs/VERIFY-LIVE.md`.
- Channel kinds gained `forum` (15) and `thread` (11/12); thread rows carry
  replies/members/last_message_id/archived/locked/tags + merged unread. `render.thread_view` /
  `direct.js threadView` are parity-tested; snowflake `last_message_id` stays a string on the phone.
- Listing calls are a new call type, so they are rate-limited like sends: relay `read_bucket`
  (burst 2, 1 per 2 s, 429 rate_limited) and the same local bucket in direct.js; README
  ban-risk section says so.
- UI: thread rows under their parent in the channel list (└, "N replies"); forum rows open
  `ForumPage.qml` (post list with tag chips + sort, posts open like channels); chat header shows
  "Thread in #parent". Unread/reply in threads work through the normal channel paths.
- Harness: new `thread` and `forum` scenarios (16 total), all green. Relay 93 pytest, phone
  112 Node tests. Compile-checked / rendered (UI harness); **not verified on N8**.

## 2026-12-11 — Quality plan D3: render fidelity (branch `quality/discord`)

- `render.to_html` (and its `direct.js toHtml` port, parity-tested) now renders per-line
  markdown: `#`–`###` headers as bold, `-/*/+` bullets as `• `, ordered lists keep their
  number, `-# ` subtext dimmed. Caught by the parity corpus: a line starting with `* ` used
  to be emphasis-ish, now it's a bullet — same on both sides.
- Message object gains `poll` (read-only view: `render.poll_view` / `direct.js pollView`,
  parity-tested against the userdoccers-verified poll shape) and `stickers`
  (`render.sticker_view`: CDN still for PNG/APNG/GIF, name only for Lottie; max 3), and
  embeds gain `thumb` (thumbnail `proxy_url` preferred). MessageDelegate renders all three.
- **Mark as unread**: `POST /unread-from` on the relay (marker rewinds, forced —
  `Store.set_last_read(force=True)`; Discord gets `read-states/ack` `{message_id,
  manual:true}`, paper-verified against discord-userdoccers read-state docs, recorded in
  `docs/VERIFY-LIVE.md`). Phone: long-press a chat → "Mark as unread"; direct mode mirrors
  it (`direct.js markUnread` + parity route). Node + pytest cover both sides.
- Harness: chat/chat-long scenarios now assert all curated shapes incl. poll/sticker/header;
  14 scenarios, 0 errors. Demo sticker stills are generated avatars (no real CDN in demo).
- Relay 91 pytest, phone 110 Node tests. All of it compile-checked / rendered (UI harness);
  **not verified on N8**.

## 2026-12-09 — Quality plan D2: trust and TLS

- **Relay certificate pinning is SHA-256 now**, computed with the vendored mbedtls
  (`ra_sha256`), not Qt 4's SHA-1-only `QCryptographicHash`. Old SHA-1 pins are still read and
  migrated on first match (`phone/pinning.h`). Host test: `native/tests/sha256_main.c` +
  `sha256_test.py` (NIST vectors + 100 KB input vs hashlib) — passes.
- **First contact is no longer silent.** A relay certificate with no pin is recorded as
  pending and `certificateSeen()` opens the new `TrustDialog.qml`: host, CN/issuer, SHA-256 in
  groups of 4, Trust / Cancel. Only Trust pins; a changed certificate fails the request and
  shows the same dialog marked "changed" (`Native::noteCertSeen` / `pendingCertInfo` /
  `trustPendingCert` / `pinnedCertInfo`). Pattern after SimpleJabber-Symbian (MIT); nothing
  copied. Setup's Connection settings gained a "Relay certificate" row with the fingerprint
  and a Forget action.
- **Device check page** (`DeviceCheckPage.qml`, from Setup and You): 14 measured rows —
  `supportsSsl()`, TLS 1.2 to discord.com and gateway.discord.gg, relay reachable/version,
  direct-mode gateway + WebSocket/zlib, settings storage, free RAM (`HAL`) and disk E: (`RFs`),
  audio/profile modules, image pipeline, Opus (skip: D8). "Copy report" is plain text without
  key or token (harness checks). Direct mode now checks `supportsSsl()` via the probe page.
- Tests: 2 new Node behavior tests (trust dialog state machine, `U.groupHex`) — 108 pass; harness
  scenarios `trust-dialog` and `device-check` render green (screenshots in `dist/ui/`).
- **Rendered / compile-checked only:** the C++ compiles only in the CI `.sis` build (no Qt 4
  here); the SHA-256 pin path itself is host-tested. Not verified on N8: rows H34–H38 in
  [HARDWARE.md](HARDWARE.md).

## 2026-12-09 — Quality plan D1: UI harness

- New `tools/uiharness/`: the phone's real QML rendered on desktop Qt 6 (PySide6, offscreen) with
  stand-ins for `com.nokia.symbian`/`com.nokia.extras`/`Symbiscord 1.0`/QtMobility (`mock/`), a Python
  `nativeApi`, and the **real relay in `--demo` mode, in-process**, so scenarios inject live gateway
  messages. Fails on any QML error or warning (Qt 6-only deprecation noise excepted). 12 scenarios,
  33 screenshots to `dist/ui/`: setup, login, home (4 tabs + live message), channels, chat, chat-long
  (200 messages), pins, photo-picker, gif-picker, settings, offline (pill + queued outbox), error.
- `relay/symrelay/demo.py` seeds curated messages (embed, PDF attachment, edited, GIF, voice, reply,
  custom-emoji reaction, mention) so the scenarios have every shape; `SYMRELAY_DEMO_LONG=1` seeds 200
  in #general. Harness drives it per scenario.
- `tools/uiharness/test_util_js.py`: util.js/mute.js unit tests in Qt 6's QJSEngine (6 tests).
- CI: `.github/workflows/discord-ui-tests.yml` (unit + harness + screenshot artifact), locked deps
  in `tools/uiharness/requirements-ci.in/.txt`.
- **Rendered, not verified on N8:** every screen above. qml4check still not run locally (needs the
  ubuntu:18.04 docker image; no container runtime on this machine — CI runs it).

## 2026-12-09 — Quality plan D0: baseline on quality/discord

- Branched `quality/discord` from a clean `main`; the quality plans under `docs/quality-plans/`
  came along (they are tracked on `main`).
- Baseline test run, all green: relay **87 pytest**, phone **106 Node tests** (`node --test phone/tests/`,
  incl. render parity against `relay/.venv`), native C host tests `slim` (3000 fuzz docs + READY slimming)
  and `ws` (WebSocket framing) pass. `tools/qml4check/run.sh` needs the ubuntu:18.04 docker image and
  no container runtime exists on this machine: **not run locally**, CI (`phone-qml4check.yml`) covers it.
- New [docs/HARDWARE.md](HARDWARE.md): every hardware-only row from `phone/README.md`, the ROADMAP
  "Now" pass, and the quality plan's section 10 (trust dialog, device check per firmware, cold start,
  50-message open, 200-message scroll, huge account, threads/forums, image viewer, attachment
  download, Opus, quick-reply popup, battery per polling mode, light theme). All rows `untested`;
  agents never mark them.
- **Unverified:** everything under `phone/` on a real N8, and qml4check locally (no Qt 4.8 here).


## 2026-12-07 — Behave like Symbian's own Messaging

- **Tap the pop-up, land in the chat.** The background pop-up now passes a command id and an
  observer (`PopupObserver` in `native.cpp`). A tap emits `native.notificationTapped(channel)`;
  `main.qml openFromPopup` brings the app forward (`TApaTask::BringToForeground`) and opens
  that conversation over Home, like a tap in Mentions. Not while signing in or setting up.
- **Back on Home hides instead of quitting** (`Native::sendToBackground`), like Messaging: the
  long-poll keeps running, so pings keep popping up. Options → Exit still quits. Decision point:
  `main.qml backAtHome()` (default `"hide"`). New libs: `apgrfx`, `ws32`.
- No protocol change, so relay and direct mode behave the same. Two QML behavior tests
  (`phone/tests/qml-behavior.test.js`): where a tapped pop-up lands (and that an unknown channel
  leaves the pages alone), and Back hiding or quitting. They check the QML logic only; the native
  side (`PopupObserver`, `TApaTask`) has no test.
- Only command ids Symbiscord handed out count as a tap, so Avkon's own close command can't
  bring the app forward.
- **Unverified:** the CI build compiled it; on hardware, whether the global pop-up really
  calls the observer, and the battery cost of staying connected.

## 2026-12-07 — Mute, and pings that behave more like Messaging

- **Mute** a DM, channel or whole server from the phone: long-press its row, or Options → Mute
  in the chat or server. Muted means no tone, buzz or pop-up, no unread dot, and a dimmed name;
  mentions still count. Kept in the phone's settings only (`js/mute.js`, 7 Node tests), cleared on
  sign-out. No protocol change, so relay and direct mode behave the same. Discord sync is next on
  the roadmap. Decision point left: `mute.js pingAllowed`.
- **Tone follows the phone profile** (`Profile.qml`, QtMobility systeminfo): none on Silent, still
  a buzz. Behind a `Loader`, so a missing module just means the tone always plays.
- **Background pop-up**: with the app in the background, a mention shows as a Belle discreet popup
  over the home screen (`Native::systemNotify`, `CAknDiscreetPopup::ShowGlobalPopupL`). In the
  foreground it's still the in-app banner.
- **Unverified:** all of it on hardware, and the Avkon call only compiles in CI. Whether tapping the
  pop-up brings the app forward is the least certain part. A server row's unread dot still counts
  its muted channels.

## 2026-12-07 — Wear OS-style home and one-tap reactions

- The DMs tab became **Chats**: every DM plus the server channels that pinged you or that you opened
  in the last week (at most 6). Kept to four tabs on purpose: the N8's screen is small.
  The order is a phone-side guess: Discord's DM order, moved by messages that arrive while the app
  runs (`Client.rankChats`, a decision point). Server channels have no "last message" time in the
  protocol, so they rank by when you opened them.
- **Reaction bar** at the top of the long-press menu: five emoji, your most used first
  (`ChatPage.rankEmoji`, a decision point), counted per account in settings.
- The phone has no emoji font, so 123 Twemoji pictures (jdecked/twemoji 17.0.3, CC-BY 4.0) are
  bundled at 32 px on black, 64 colours, 100 KB in all (`phone/tools/gen_emoji_pics.py`). Other emoji
  come from the same release through `/media`; the relay and `imageprovider.cpp` allow exactly that
  path, nothing else on jsDelivr. Server emoji use Discord's CDN, animated ones as a still.
- **Unverified on the N8:** a custom item inside Belle's `ContextMenu`, and the Chats list's live moves.

## 2026-12-07 — Plan: several people on one relay

- [MULTI-USER.md](MULTI-USER.md): invites, a session secret per phone, the Discord token
  encrypted with a key only the phone holds, a folder per user, idle accounts forgotten. A plan,
  **not built**: no code, protocol or test changed. The README now recommends self-hosting.
- **Unverified:** all of it. Open questions for the owner are at the end of the plan.

## 2026-12-07 — Relay media hardening

- First security pass over the relay. Already in place: a required 16+ character key compared in
  constant time, state changes only with the header key, media proxies limited to fixed hosts with
  no redirects and an 8 MB cap, no request log, 64 KB bodies, send limits.
- ffmpeg now reads only real audio containers from the temp file (`-format_whitelist`,
  `-protocol_whitelist file`). A crafted "audio" attachment (an HLS playlist or concat list) could
  otherwise make older ffmpeg builds open other files or URLs. Recent ffmpeg already refuses both,
  so a test checks the flags are always passed.
- Thumbnails refuse pictures over 30 megapixels before decoding (an 8 MB file can claim far more).
- **Open:** does nginx log `?key=` (used for images)? The server was unreachable from the Mac at
  the time (SSH and 9443 timed out, 443 answered), so it's unchecked.

## 2026-12-07 — Automatic relay deploys

- New workflow *Deploy relay*: on pushes to `main` touching `relay/` (or by hand) it runs the relay
  tests, then logs in with a deploy key and asks for `deploy <sha>`.
- The key is tied to `~/symbiscord/deploy.sh` by a forced command with `restrict`, so it can't run
  anything else. The script refuses commits not on `main`, keeps runtime files, reinstalls
  dependencies only when `pyproject.toml` changed, and rolls back if `/health` doesn't answer.
- Tested on the Mac with stubbed `flock`/`sudo`/`curl`: refusals, a real deploy from GitHub, and
  the rollback. **Unverified:** the first run on the server; needs the one-time setup in
  `relay/deploy/README.md` (deploy key, GitHub environment `relay` with three secrets).
- Build 23 (PR #4, forward + server emoji) released; the relay was not redeployed for it yet.

## 2026-12-06 — Forward

- Long-press → **Forward…** → a list of recent DMs, then this server's channels (not the message's
  own channel). It is Discord's own forward (`message_reference.type = 1`), so it shows as
  forwarded everywhere. `POST /forward` in both modes, with a nonce and the send limit.
- Received forwards were empty before: the content lives in `message_snapshots`. Both modes now
  show the original's text, pictures and embeds under a dim *Forwarded* line (parity-tested label).
- `Client.forwardTargets` is a decision point: which places are offered, in what order, how many.
- Review fixes: the relay passes the phone's nonce to Discord (`Message.forward()` by hand), a
  repeated nonce answers before the source channel is re-checked, a forward with no answer says
  "check the chat" instead of "not forwarded", late emoji answers after a sign-out are dropped,
  and forwarding a forward in demo mode keeps one label. CodeRabbit's Biome check is off: it
  can't parse QML's `.pragma library`.
- **Unverified:** the relay's snapshot rendering uses discord.py-self 2.1's `message_snapshots`, with
  no unit test against real Discord objects; the QML has not run on an N8.

## 2026-12-06 — React with server emoji

- The React dialog gets a last row, "Server emoji…", outside DMs. It lists the server's own
  custom emoji by `:name:` (animated ones marked, they need Nitro) and reacts with `name:id`.
- New route `GET /emojis?channel=ID`. The relay reads discord.py's cache; direct mode asks
  `GET /guilds/{id}/emojis` because `wire.c` drops the gateway's emoji lists. Both share one
  sort and filter (`render.emoji_choices` / `emojiChoices`), parity-tested. The phone keeps the
  list per server for the session.
- **Unverified on hardware:** the second dialog opens from the first one's accept handler.

## 2026-12-06 — First automatic build: voice recorder fix

- The first push build on `main` (after PR #2) failed in `native/voicerecorder.cpp`: the header
  forward-declared `QAudioCaptureSource` / `QMediaRecorder` inside `QTM_BEGIN_NAMESPACE`, but the
  Qt SDK's Symbian QtMobility declares them in the global namespace, so the names clashed. Its
  `QTM_` macros still say `QtMobility`, so the code now uses plain class names and no `QTM_` macro
  (the second try, with `QTM_PREPEND_NAMESPACE`, failed in `main.cpp`). First compile of the voice code.

## 2026-12-06 — Releases from main

- `build-sis.yml` now also runs on pushes to `main` that touch `phone/` (or the build scripts),
  then a second job publishes the `.sis` as a GitHub release `build-<run number>` with generated
  notes. Manual runs of any branch still work and never release.
- Only the release job (Linux, no toolchain) gets `contents: write`; the Windows build keeps the
  read-only token. A newer push cancels an older build still running.
- **Unverified:** the release job hasn't run yet; the first merge to `main` will show it.

## 2026-12-06 — Swipe to reply, edit, go back

- The owner's design, after Discord's app: pull a message right-to-left a little to reply, much
  further (your own message) to edit; left-to-right goes back to the channel list. Only the touched
  row slides, and the gap shows a round icon: dim, then blurple with an arrow (Reply), then light
  grey with a pencil (Edit). Each zone gives a tick, Edit a stronger buzz.
- Swiping no longer hops channels; the header's `‹ ›` arrows still do.
- Built on the existing overscroll `Flickable`: the list cancels its sideways movement and only
  the touched row binds to `contentX`, so other rows don't re-evaluate per frame. The two icons are
  32 px PNGs drawn with Pillow (`qml/icons/`), since Belle has no reply or pencil icon.
- **Unverified:** QML only; the distances and the half-speed overshoot need the N8.

## 2026-12-06 — Replies that jump

- Tap the `↳ name: text` line of a reply to centre the original. If it isn't loaded, the chat
  pages back through history (40 at a time, at most `ChatPage.replyJumpPages` = 5 pages), then
  says "too far back" or "deleted". A search that fails quietly expires after 30 s, so a later
  scroll-up doesn't jump. Phone-only: `reply.id` was already in the protocol on both sides.
- The tap reuses the row's single `MouseArea` (hit-tested against the reply line), so rows stay
  as light as before.
- **Unverified:** QML only, needs the CI `.sis` build and the N8.

## 2026-12-06 — `#channel` autocomplete

- Typing `#ge` in a server channel offers that server's text channels as chips; a tap inserts
  `<#id>`, because Discord only links a channel by its raw mention (a typed `#general` stays text).
  Not offered in DMs. Phone-only: both modes already render `<#id>`, so the protocol is unchanged.
- New decision point `ChatPage.rankChannels` (default: prefix matches, then contains, sidebar order).
- **Unverified:** QML only, needs the CI `.sis` build and the N8.

## 2026-12-06 — "Discord mobile lite": sign-in, GIFs, voice, composer

Goal from the owner: install the app, it finds the relay or direct mode by itself, sign in
three ways, then servers, channels, mentions, unreads, DMs, avatars, status, voice messages
both ways, GIFs, images, good text input and some animation, all live.

- **First run picks the mode.** `SetupPage` probes discord.com and the built-in relay
  (`js/config.js`, `DEFAULT_RELAY`) in parallel and picks direct if Discord is reachable,
  else relay. The relay key is never baked into the `.sis`.
- **Three ways to sign in** (`LoginPage` tabs): QR code (as before), **token** typed on the
  phone (relay: new `POST /login/token`, checked with Discord before it is kept, never stored on
  the phone), and **from a computer** like Discord's Wear OS app: `native/pairserver.cpp` serves
  `http://<wlan-ip>:8686/<6-digit code>` with one form, and the pasted token comes back to QML.
- **GIFs.** Relay: Discord's own GIF search (`GET /gifs`), Tenor/Giphy mapping to a still plus an
  animation, `GET /gif` proxy that shrinks GIFs (≤90 frames, ~1.5 MB). Phone: `GifPickerPage`
  (trending, search with a 700 ms pause, tap to send, hold to preview); in chat a still with a
  "GIF" tag, tap to play, one at a time.
- **Voice messages, both ways.** Relay converts with ffmpeg: phone recording → OGG/Opus with
  Discord's waveform and duration, sent as a real voice message (upload URL flow, flags 8192);
  Discord voice → MP3 for the N8 (`GET /voice`). Phone: `native/voicerecorder.cpp` (AAC/AMR/WAV,
  5-minute cap), `VoicePlayer.qml`, waveform row with progress. Direct mode sends the recording
  as an audio file and can't play Opus: no Opus codec on the phone.
- **Composer.** `@name` and `:emoji:` suggestion chips; "Voice" replaces Send
  when the box is empty; a recording bar with a pulsing dot.
- **Animations.** New messages slide in, animated typing dots, badges pop on new mentions.
- Tests: relay 65 passing, Node 65 passing (GIF, voice and token parity added).
- Security review follow-up: the pairing page listens on the WLAN address only and closes
  after one token; the page warns that the token crosses the WLAN unencrypted (no WebCrypto
  on plain-http pages, so it can't be encrypted there). Voice downloads abort as soon as they
  pass 6 MB, and the public voice folder is emptied on every launch as well as on sign-out.
- **Unverified:** all new C++/QML (no Qt 4 on the Mac; needs the CI `.sis` build and the N8),
  QtMobility multimedia in the CI SDK, ffmpeg on the production relay.
- Lessons: Python's lenient `b64decode` vs a strict JS decoder disagreed on bad waveforms, so
  both sides are strict now. A second `B64` helper in `direct.js` silently replaced the first
  and broke an unrelated test. A temporary `Native()` object cleared state in its destructor,
  so `voiceFolder()` became static.

## 2026-12-04 / 05 — Mobile-app shape: home tabs, status, mentions, pins, photos

- Home screen with **DMs, Servers, Mentions, You** tabs, like Discord's app.
- **Set status** (online, idle, DND, invisible), saved to the account.
- **Mentions inbox** (past week, grouped by conversation), with paging past hidden channels.
- **Pinned messages**, one date heading per day.
- **Quick replies** (Wear OS style) and **photo sending**: shrunk and re-encoded on the phone,
  so no EXIF leaves it.
- **Reactions, edit, delete** in both modes; many race fixes (stale callbacks, history
  replies from a previous connection, reactions during history loads, drafts capped at 30).
- Review rounds from CodeRabbit and Sonar fixed in place (JSON length check, image peak memory,
  composer guard, mention pagination, DM ordering).

## 2026-12-03 — Personal account, direct mode, CI

- The owner switched from a bot to **their own account** (accepted ban risk; README section).
  Relay sign-in by **QR code** (Discord remote auth) or `--set-token` on the server; rejected
  tokens are deleted; a stale session can't sign out a new one.
- **Direct mode**: the relay protocol answered inside the app (`js/direct.js`) on a native layer
  (TLS WebSocket with zlib-stream, QR sign-in RSA through vendored mbedtls, image provider).
  Symbian rejects data relocations to `memset`, so mbedtls gets its own `platform_zeroize`.
- **CI builds the `.sis`** natively on a Windows runner from a community SDK layer checked by
  digest (Wine on Linux hung). Manual trigger only.
- Phone restyled as a native Belle app (status bar, toolbar, list rows, menus).

## 2026-12-02 — The first version

- Relay core: SQLite cache, numbered event log with one global long-poll, unread markers, send
  limiter with nonces, demo backend, media proxy that pre-bakes round avatars.
- QML client: bootstrap, long-poll, outbox, optimistic send, message delegate tuned for the
  680 MHz CPU, swipe between channels.
- PyS60 pipe test, protocol doc, README with the deviations from the brief.
- Hardening: no rich-text auto-detection on remote strings, no QML loaded from the memory card
  in release builds, relay certificate pinned on first use.

## 2026-12-12 — Highlight policy decided (was TODO(you))

- `symrelay/highlight.py is_highlight` now follows Discord's own default notification settings:
  an @you / @your-real-account (`HIGHLIGHT_USER_IDS`), a reply to one of your phone-sent
  messages, or a role ping on a role the account holds all highlight; `@everyone`/`@here`
  alone never does; `HIGHLIGHT_WORDS` match on whole words, case-insensitively, via
  lookarounds so keywords ending in punctuation (`c++`) still match.
- Mirrored in `direct.js isHighlight` (direct mode passes the account's own guild roles;
  keyword words stay relay-only — the phone has no `HIGHLIGHT_WORDS` of its own), with a
  parity test on each side (`relay/tests/test_highlight.py`, `direct.test.js`). PROTOCOL.md
  documents the `highlight` flag's meaning. `mute.js` comment updated.
- Evidence: relay 110 pytest passed, phone 128 node tests passed, ruff clean,
  `check_qml.sh` ok. Not verified on N8.

## 2026-12-12 — Reduce animation (Lite mode), default on

Home menu (next to Theme/Font size) gains "Reduce animation: On/Off" — `Client.qml liteMode`,
persisted as the `liteMode` setting, default **on** until the owner's N8 frame numbers say
otherwise; applies at once (Behavior.enabled is reactive). Gates every animation: the message
arrive slide (`MessageDelegate`), badge pop (`Badge.lite`), status-pill fade/pulse
(`StatusPill`), recording-dot pulse (`ChatPage`), skeleton pulse (`Skeleton.lite`).
`check_qml.sh` gained a lite guard (ungated `Behavior on …` or ungated `Animation.Infinite`
fails; negative-tested). docs/PERFORMANCE.md updated.
- Evidence: relay 111 pytest passed, phone 130 node tests passed, ruff clean, `check_qml.sh`
  ok (28 QML, 11 JS), UI harness all scenarios exit 0 (49 screenshots, 0 QML errors).
  Rendered; not verified on N8.

## 2026-12-12 — rate-limit parity + log redaction (quality/continuous-all-apps)

- `/typing`, `/react` and `/delete` now draw from the send bucket like sends/edits/forwards
  (`core.py`), and direct mode does the same in `js/direct.js` (`sendBucketOr429`), so a
  burst of typing pings can't flag the account from either mode. Tests:
  `test_typing_shares_send_rate_limit`, `test_react_and_delete_share_send_rate_limit`,
  direct.test.js "typing/react/delete share the send bucket".
- `redact.py` (new) scrubs `Authorization`/`Bearer`/`X-Relay-Key`/`token=`/`mfa.` from every
  log record including exception tracebacks; installed on the root handlers in `__main__`.
  Tests: `test_redact.py` (8).
- Evidence: relay 122 pytest passed, phone 131 node tests, ruff clean, `check_qml.sh` ok,
  UI harness all scenarios exit 0 (49 screenshots, 0 QML errors). Rendered; not verified on N8.

## 2026-12-12 — hold fire-and-forget tasks (quality/continuous-all-apps)

- `Relay._spawn` keeps a strong reference to every background task until it finishes
  (a bare `create_task` with no reference can be garbage-collected mid-run, silently
  dropping the work). `mark_read`/`mark_unread` acks and the session-failure sign-out
  now go through it; the demo autoplay response holds its task in `_bg`.
  Tests: `test_spawn.py` (2) — task held while running, released after, failures logged.
- Evidence: relay 124 pytest passed (was 122), phone 131 node tests, ruff clean,
  `check_qml.sh` ok. Rendered; not verified on N8.

## 2026-12-12 — phone guard: relay key never in a request URL (quality/continuous-all-apps)

- `tests/source-guards.test.js` gains a guard that fails if any `request()` /
  `xhr.open()` ever builds a URL with `[?&]key=` in it — the key rides the
  X-Relay-Key header on calls and the query only on GET image URLs (QML Image
  can't send headers); the relay already refuses `?key=` on POSTs. Matching is
  line-scoped so nested calls (`url(p)+"?key="+k`) are caught; negative-checked.
  Same guard added to slack `guards.test.mjs`; new spotify `tests/token_guard.test.cjs`
  for the pairing token (`?t=`).
- Evidence: discord node 132 passed (was 131), slack 51 (was 50), spotify 35 (was 34),
  all 0 fail; `check_qml.sh` ok; relay suites unchanged and green.

- 2026-12-12: memory hardening for the 64 MB heap: per-guild custom-emoji cache LRU-capped at 8 guilds
  (`S.emojiOrder`), mentions/forum capped at 200 rows, chat model hard-capped at 400 rows even
  while scrolled up (the soft 100-row trim only ran at the bottom). CodeRabbit re-review of
  quality/discord fixed: hidden + poll "off" sends no requests, ping banner keeps its visibility
  binding, sticker taps hit-tested in the full-row MouseArea, DeviceCheckPage rerun guard + TLS
  row passes on any HTTP answer + probe callback kept as plain JS (Qt 4.7 variant-property
  binding trap), relay `LoggedOut.channel_info_or_fetch` (404 not 500) and attachment lookup
  via permission-checked REST resolution for archived threads. Evidence: relay 126 passed,
  ruff clean, check_qml ok, node 132 passed.

- 2026-12-12: every relay response now carries `X-Content-Type-Options: nosniff` — the middleware
  stamps success responses, the 401/429/500 it answers itself, and HTTPExceptions raised inside
  handlers (400/404), so media files are covered too; documented in docs/PROTOCOL.md.
  Test `test_every_response_carries_nosniff` covers a 200, a middleware 401 and a raised 404.
  Evidence: relay 129 passed (was 128), node 133 passed, ruff clean, check_qml ok. README refreshed.

- 2026-12-12: concurrent `/events` long-polls are now capped at 64 per relay process
  (`Hub.MAX_WAITERS`); beyond that the relay answers `429 {"error":"busy"}` instead of
  letting waiters pile up (a key holder could open thousands of 30 s waits). Tests:
  `test_hub.py::test_hub_waiter_cap`, `test_events_longpoll_cap_answers_429`; PROTOCOL.md
  documents the 429. Evidence: relay 131 passed (was 129), node 133 passed, ruff clean,
  check_qml ok. README refreshed.

- 2026-12-12: the QR-login gateway socket no longer hangs forever on a silent peer:
  `ws_connect` now uses `heartbeat=30` (aiohttp closes dead connections) and an
  expiry watchdog closes the socket `EXPIRY_GRACE` (5 s) past Discord's QR `timeout_ms`.
  Test: `test_qr_silent_gateway_expires_instead_of_hanging` (silent fake gateway ends
  in state `expired`). Evidence: relay 132 passed (was 131), ruff clean. README refreshed.

- 2026-12-12: the bundled-emoji packaging test in `phone/tests/emojibar.test.js` now checks
  both directions: every `BUNDLED` name exists as `qml/emoji/<name>.png` and in
  `symbiscord.qrc`, and every png on disk / qrc entry is in `BUNDLED` (no orphans, nothing
  unpackaged). Evidence: phone 133 node tests (same count, stronger test), `node --test
  phone/tests/` green, check_qml.sh ok. README count unchanged.

## 2026-12-25 — Start threads and write forum posts

- "Start thread…" on a message in a server text channel, and a + button on a forum for a new
  post (`POST /thread/new`, both modes). Counted against the send limit; one nonce per form
  until its words change, so trying again after "No answer" doesn't post twice within 10 minutes (the
  nonce is remembered by the backend only, not by Discord).
- The relay uses discord.py-self's own calls (`start_thread_with_message`,
  `ForumChannel.create_thread`), which send what the official client sends.
- Evidence: relay 150 passed, node 134 passed, harness 19 scenarios 0 errors, qml4check clean.
  Not tried against real Discord (docs/VERIFY-LIVE.md) or on an N8.

## 2026-12-26 — the Symbian build works again

- The `.sis` build on `main` had failed since 14 December. Fixed: Qt 4.7's `subjectInfo` gives a
  `QString` (not a list); the free-RAM constant is `HALData::EMemoryRAMFree`; the `.pro` now links
  `efsrv` and `hal`.
- New `tools/qt47check`: type-checks the phone C++ against the Qt 4.7.4 headers on Linux (CI:
  `phone-qt47check.yml`). Symbian-only code still needs the Windows build.
- Evidence: the `.sis` builds in CI. Not installed or run on an N8.

## 2026-12-26 — taps on files, photos and avatars did nothing

- The chat row's full-size `MouseArea` sat on top of the smaller ones for attachments (D5), photos
  (D5) and avatars (D6), so those taps never arrived. The row now hit-tests them, as it already did
  for stickers.
- The harness missed it because it called the functions directly. The `media` scenario now sends
  real taps; on the old code it fails.

## 2026-12-26 — compact messages and a 12-hour clock (D9)

- You → Messages: Cozy / Compact (no avatars, closer rows; a tap on the name opens the profile).
- You → Clock: 24-hour / 12-hour for message times. Times written inside a message stay as they are.
- Both apply on the next start, like the theme and font size.
- Evidence: node 135 passed, harness `compact` scenario, qml4check clean. Not on an N8.

## 2026-12-26 — message menu split out, and four things that did nothing

- Quality plan 4.4: the long-press menu, its dialogs and quick replies moved from `ChatPage.qml`
  to `MessageMenu.qml`. `rankEmoji` (an owner decision point) moved with them.
- "More reactions…", "Server emoji…" and "Forward to" showed **blank rows**: Belle's
  `SelectionDialog` draws `modelData`, which only a one-role model has (checked against the SDK's
  own QML and Qt 4.8). `NameDialog.qml` draws the name itself.
- "Server emoji…" also threw before opening (`S.emojiOrder` was never declared), and "Mark as
  unread" threw too (`S.msgs` does not exist). `tools/check_js_members.py` now catches that kind
  of name for every app.
- The forum's tag chips used a colour that does not exist and came out white.
- Evidence: node, harness and qml4check clean. Not on an N8.

## 2026-12-26 — direct.js split undone

- The split into `js/direct/` is reverted: nine `Qt.include()`d files are nine reads and parses
  when direct mode starts on the phone, for no user-visible gain. It stays one file.

## 2026-12-26 — chat rows build only what they show

- The day line, emoji pictures, photo, voice player, embed, sticker and poll of a message row are
  in `Loader`s. A plain row creates 41 QML objects instead of 96 (counted in the harness), and the
  voice player's button and spinner no longer exist in every row.
- The Loaders have no size of their own: Qt 4 would stretch their item to it (checked on Qt 4.8).
- Evidence: node, harness (all scenarios) and qml4check clean. Scrolling not measured on an N8.
