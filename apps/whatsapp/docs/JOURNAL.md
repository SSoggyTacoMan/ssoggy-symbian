# Quality plan journal

Running log of the work on `docs/quality-plans/WHATSAPP-QUALITY-PLAN.md` (milestones W0-W8), branch `quality/whatsapp`.
Words used: *tested against the fake gateway*, *rendered* (UI harness), *compile-checked*, *not verified on N8*.

## 2026-12-09 — W0 baseline

Set-up: branch `quality/whatsapp` from `main` at `717b330`; the plan files (`docs/quality-plans/`, untracked on `main`) came along
in the first commit. Python 3.12 venv in `apps/whatsapp/.venv` (now git-ignored), CI's pins (`pytest==8.3.5`, `pytest-asyncio==0.26.0`,
`PySide6-Essentials==6.12.1`). Homebrew ffmpeg. `tools/qml4check` runs in podman (`ubuntu:18.04`), as its header says.

Baseline, before any change:

| Check | Result |
|---|---|
| relay pytest | 160 passed, 4 skipped (3 emoji-font tests: no Noto Color Emoji on this Mac; 1 AMR test: Homebrew ffmpeg cannot encode AMR) |
| `test_util_js.py` | 92 passed |
| `test_pr_ui.py` (harness behaviour) | 10 cases; `jump` timed out once while the full harness ran beside it, passed twice alone: a timing flake under load, not a failure |
| `run.py` (all scenarios) | exit 0, 46 screenshots, ~100 s on this Mac |
| qml4check (whatsapp) | ok: 0 compile errors, 7 run-time messages, all from the stand-in stubs (`uploader`/`recorder` signals, `pageStack` before the window exists) |

Facts found while reading (they correct the plan or old docs):

- The gateway engine is **Baileys** (`gateway/docker-compose.yml`: `ENGINE_TYPE=${ENGINE_TYPE:-baileys}`); `docs/PLAN.md` §1 said whatsapp-web.js (corrected in W0). README and `gateway/README.md` were right.
- `relay/belle_relay/app.py` is 1346 lines, `ChatPage.qml` 1189 (the plan says 1331 and 1271: it was measured on an older tree).
- Location and contact cards are already turned into text by the relay (`convert.location_text`, `convert.contact_text`); the phone shows them as `other` bubbles without tappable links. W5 builds on that.
- The pinned-certificate digest is SHA-1 (`client/app/src/relay.cpp`, `RelayNam::onSslErrors`), trusted silently on first use, as the plan says.
- A local branch `wip/whatsapp-outbox-failed` holds uncommitted outbox work rescued from an old worktree during a folder clean-up today (failed sends stay in the outbox for Retry). It is not part of this branch; see the final report.

Open "pending" items collected from README, PLAN.md and gateway/README.md (each now has a row in HARDWARE.md or VERIFY-LIVE.md):

1. Device test of the app on an N8 (README) → HARDWARE.md.
2. First run against a real WhatsApp account (README) → VERIFY-LIVE.md.
3. M0a: OpenWA linked with the owner's number, history real, pairing-code link (PLAN §6) → VERIFY-LIVE.md.
4. M0b: TLS 1.2 on Reborn, unsigned/self-signed installs (PLAN §1, §7) → HARDWARE.md H1, H4.
5. Opus playback on Belle "unverified, probably absent" (PLAN §3) → stays relay-converted (plan 4.9, X4).
6. `cacheBuffer` "tuned on the device" (PLAN §4) → PERFORMANCE.md (W4).
7. Battery cost of the background long-poll (PLAN §7) → HARDWARE.md H32.

## 2026-12-09 — W1 verification scaffolding

- `relay/belle_relay/redact.py`: one place that knows what must never reach a log or a file. `mask()` for log lines (phone-like digit
  runs become `31…78`, relay keys, long hex, `data:` URLs and header/secret values are dropped); the relay logger gets a filter that
  applies it. `Redactor` rewrites a whole OpenWA payload: numbers become stable fake numbers (`1000…`), names `Name N`, message
  text `[text N]`, media bytes and secrets go.
- `relay/belle_relay/record.py` + `RELAY_RECORD_DIR`: when set, every OpenWA response and every webhook (after the signature check)
  is appended, redacted, to `openwa-YYYYMMDD.jsonl`. Off by default. `gateway/docker-compose.record.yml` turns it on for a
  recording session without touching the main compose file.
- `tools/record_openwa.py check|fixtures|redact`: `check` refuses a recording that still holds a phone number or key (and prints
  where, never what); `fixtures` turns a clean recording into one example per webhook event and REST route, for the fake gateway.
- `# VERIFY-LIVE` markers on every place where the relay guesses at OpenWA's shapes (15); `docs/VERIFY-LIVE.md` is the owner's
  checklist L1-L24 that settles them.
- Found and fixed while testing: percent-encoded ids in paths (`%40c.us`) slipped past the redactor; the route is now unquoted
  and redacted.
- Tests: `tests/test_redaction.py` (10), including a scan of every tracked file for relay keys and private keys.
  Relay 170 passed, 4 skipped. Util.js 92, harness behaviour 10. Tested against the fake gateway only; no recording has been
  made against a real account (not verified).

Decision points: D-W1a recording is switched on by an overlay compose file, not in `docker-compose.yml` (deploy.sh untouched);
D-W1b the redactor also replaces message text and names, not only numbers and secrets, so a recording can be shared for fixtures.

Later the same day: a security review of the W1 commit flagged gaps in the recording redactor (links with tokens,
`key=value` credentials, coordinates and free text under keys it had no rule for, and a prefix check that let words
after a link through). Fixed in two commits, with tests and matching checks in `record_openwa.py check`.

## 2026-12-09 — W2 gateway safety net

- Kill switch: `admin sends off|on` (a `meta` row, no restart) and `RELAY_SENDS=off` (environment; the CLI cannot
  override it). Default on (plan D4). Checked in `charge()`, the one place every send passes, so it covers text, photo,
  voice, react, edit, forward and delete-for-everyone; a test runs each of those routes with the switch off. A paused send
  is `429 reason=paused, retry_after=300`, earns no strike and counts against nothing. The phone shows
  *Sending paused by the server* (Outbox `why = "paused"`, ChatPage banner, actions' status line). Older phones see "Slow down".
- Slow mode: `admin slow <name> on|off` (`users.slow`): 10 s gap, 20/hour, 100/day. Only ever stricter (tested).
- Ban-risk watch: new `watch` table (kept 30 days) records disconnects, logouts (a `session.status` that ends a ready
  link) and refused sends; `users.last_hook` is the last webhook time. `admin watch` prints counts and plain warnings.
- `admin status`: relay version and uptime, OpenWA version and engine (`GET /api/health`, marked VERIFY-LIVE: the fields
  are a guess), ffmpeg, send switch, users, database/media size, free disk, per-user state and last webhook. No keys or
  numbers (tested).
- `admin backup FILE [--slim] [--media]`: SQLite online backup while running, written 0600 through a `.part` file;
  restore procedure in `gateway/README.md` and a test that a restored copy keeps the phone's key working.
- Shutdown: the lifespan now checkpoints the WAL (`PRAGMA wal_checkpoint(TRUNCATE)`) and records `started`/`version` in
  `meta`. `/health` gained `proto: 1`.
- `gateway/README.md`: pausing and watching, backups and restore, log size limits, OpenWA update and roll-back procedure.
- Harness: `35-sending-paused` in the main scenario, with a check on the banner text.
- Banner waits over a minute read in minutes (`Util.waitText`, 9 cases): a paused send says "sending in 5 min", not "299 s".
- Tests: `tests/test_safety_net.py` (20). Totals: relay 192 passed, 4 skipped; Util.js 101; harness behaviour 10
  (`jump` timed out once more under load, passed on the rerun); harness 47 screenshots, exit 0; qml4check 0 compile errors.

Decision points: D-W2a status is CLI only (`admin status`), no `/admin/status` route, so no admin credential has to exist
on the network; D-W2b log rotation is documented (daemon.json or a `logging:` block), not applied, because
`docker-compose.yml` is server config; D-W2c risk thresholds (any logout, 5 disconnects/day, 20 refused/day, 80% of the
daily cap) are conservative guesses, constants at the top of `admin.py`; D-W2d the wuzapi spike (optional in 4.2) is not done.

## 2026-12-09 — W3 security and setup

- Certificate pin is now SHA-256 (`relay/pin256`). A phone with an old SHA-1 pin moves to SHA-256 by itself when the
  same certificate is seen again. Outside *Test connection* an unpinned certificate is refused and the phone asks:
  "Trust this server?" with the full fingerprint in four lines. A certificate different from the pinned one is refused
  with "Server certificate changed"; Settings → Certificate → Forget clears the pin. SHA-256 is our own FIPS 180-4 code
  (`client/app/src/sha256.cpp`, MIT like the rest), checked against Python's hashlib/hmac on the host (`test_native.py`).
- Signed requests (proto 2) on plain http: the key stays on the phone; HMAC over method, target, relay time, nonce and
  body hash. The phone signs only when `/health` says proto ≥ 2 and the URL is http; it uses the relay's clock offset.
  `RELAY_HTTP_AUTH=signed` refuses the plain key header on a relay without TLS. Old keys learn their signing secret on
  first use. `tools/signcheck/` builds `relay.cpp` with desktop Qt 4.8 (qml4check image) and the relay verifies its
  headers for 6 requests (GET with query, POST JSON, binary photo, DELETE): all pass.
- Security review fix: the phone's protocol level is sticky per relay address (only goes up; reset when the address
  changes). Otherwise a forged `/health` saying proto 1 on plain http would make the phone send `X-Api-Key` again.
  Cost: if an owner rolls a relay back to a pre-W3 build, phones keep signing and get 401 until the address is saved
  again in Settings.
- Pairing: Welcome → "No code? Pair this phone instead" shows `ABCD-EFGH`; the owner runs `admin approve CODE [name]`
  (`admin pairs` lists them); the phone polls and collects its key once. Code and token stored only as hashes; 15 min;
  5 per address per hour, 30 per hour overall.
- Device check (Settings → Device check): TLS support, connection kind, free space on E:, server version/level/latency,
  clock difference, account, gateway, server ffmpeg (`/me` gained `ffmpeg`), vibration and notification tests, and a
  copyable report without key or number (harness checks that). `Platform::freeSpaceMb` uses `RFs::Volume` on Symbian.
- Harness: new scenarios `check` (settings, device check, trust dialog, certificate changed, pinned settings) and `pair`.
- C++ (relay.cpp, sha256.cpp, platform.cpp) compile-checked with Qt 4.8 (`g++ -fsyntax-only -Wall -Wextra`, 0 warnings).
  The Symbian branch of `freeSpaceMb` is not compile-checked (no S60 SDK here). Not verified on N8: H37-H45.
- Totals: relay 220 passed, 4 skipped; Util.js + native 122; harness behaviour 10; harness 54 screenshots, exit 0
  (one run hung in `main` while the harness stand-in still emitted `changed` on every `/health`; with the sticky
  level it ran clean twice); qml4check 0 compile errors; signcheck 6/6.
- Not done from 4.4: free heap, image decode peak, audio record/play test, TLS version and cipher rows on the Device
  check (each needs native code that cannot be checked here). Listed in the README status table.

Decision points: D-W3a the welcome *Test connection* still pins silently (the user sees the fingerprint there); the
dialog is for a certificate met anywhere else. D-W3b signing is opt-in by the relay's level, and `X-Api-Key` stays
accepted by default so older builds keep working; strict mode is `RELAY_HTTP_AUTH=signed`. D-W3c the relay stores the
signing secret (not the key), so a DB copy can sign requests: documented with backups. D-W3d pairing hands the key over
once in clear on http, like invites; a key exchange (e.g. DH) was judged not worth the code on a 2011 phone.

## 2026-12-09 — W4 harness and code health

Picked up from a previous session that left W4 half done and uncommitted; finished and committed it.

- `relay/belle_relay/app.py` 1346 → 550 lines: shared state, auth and helpers stay; routes moved to
  `routes/{public,link,chats,messages,media,events}.py` and webhooks to `hooks.py`, each with `register(app, c)`.
  Characterization first: `tests/test_routes_golden.py` replays a scripted fake-gateway session over 31 routes and compares
  the JSON with `tests/golden/routes.json` (placeholders for clock, ids, keys). Same JSON after the move.
- `ChatPage.qml` 1189 → 778 lines: `ChatHeader`, `Composer`, `ReplyBar`, `MessageMenu`, `ReactionPicker`, `JumpButton`.
  The plan's `SearchBar.qml` does not apply: search lives in `ChatListPage`, not the chat page.
- ffmpeg: 2 at once (`media.FFMPEG_SLOTS`), killed after 60 s (`test_ffmpeg_limits.py`).
- Signed requests: the body is capped while it streams (chunked included), a bad `Content-Length` is 413 not 500, an
  unknown signer is refused before the body is read.
- Security fix: the phone took `/health` `time` on trust; on plain http a forged answer could move its clock and collect
  requests signed for later. Now `/health?n=NONCE` returns `time_sig` (HMAC over time and nonce) and the phone accepts the
  time only with it (`Config::acceptRelayTime`). `tools/signcheck` cross-checks the C++ proof against Python: 8/8.
- Harness flake found and fixed: `test_pr_ui.py` waited with `QTest.qWait`, which keeps Python's GIL while Qt waits, so the
  relay thread in the same process stalled and a case hung about 1 in 6 runs (faulthandler showed the relay thread inside a
  DB write, the main thread inside qWait). `pump()` sleeps between event rounds: outbox 12/12, suite 10/10 twice. The
  empty-list case had only passed because the relay was starved; it now waits for the first `/chats` answer.
- `docs/PERFORMANCE.md`: phone and relay budgets with where each lives and how far it is checked.
- Totals: relay 229 passed, 4 skipped; Util.js + native 122; harness behaviour 10; harness 54 screenshots, exit 0;
  qml4check 0 compile errors (8 run-time messages, all from stand-in stubs).
- Folder clean-up (owner asked): `~/Symbian/README.md` already maps the layout; deleted 12 local branches already merged into
  `main`; removed `quality/whatsapp`'s upstream link to `origin/main` (a bare `git push` could have aimed at main).

Decision points: D-W4a characterization by golden JSON, not per-route asserts (one file to review after an intended change,
`UPDATE_GOLDEN=1`); D-W4b `property Item composer` alias keeps every caller of `composer.*` working; D-W4c the 100-message
memory cap from PLAN.md is not enforced (trimming while the user scrolls up through history breaks the scroll position;
revisit with an N8 memory reading, H46).

## 2026-12-09 — W5 media types

- Relay: messages carry an optional `kind` (`video`, `gif`, `file`, `location`, `contact`, `poll`, `viewonce`) with
  structured fields in a new `messages.extra` JSON column; `type` stays `other`, so older phone builds keep their text
  label. Field names come from OpenWA's SDK types (MIT, read only); `isViewOnce`/`gifPlayback` are guesses (VERIFY-LIVE L28-L29).
- `/media/{id}/video` (360p H.264 Baseline 3.0, AAC, faststart), `/thumb`, `/file` (sanitised name, `nosniff`),
  `/preview`. Size caps checked before the download (WhatsApp's size) and during it (streamed, abandoned past the cap).
- View once: neither media nor caption is kept; every media route 404s.
- Mentions: `@number` becomes `@Name` for people the chat has seen, `@you` for this account, plus `mentions_me`.
- Link previews (`preview.py`, D2 on): SSRF guards (public addresses only, connection pinned to the checked address,
  NAT64/Teredo/6to4/mapped forms unwrapped or refused, 3 checked redirects, size and time caps), 30 per account per hour,
  never for history, never logged. `RELAY_PREVIEWS=off`, `RELAY_PREVIEW_HOSTS`.
- The automated security review flagged five things across three commits; all fixed with tests: revoked/deleted messages
  now lose extra, preview and every cached file; oversized downloads never reach disk; ffmpeg `-max_pixels` 4096² and
  a 1.5 GB address-space limit on Linux; NAT64 and Teredo; a preview finishing after its message was deleted keeps nothing.
- Phone: `KindCard.qml` (video/GIF still with play and length, document row, location, contact, poll read-only, view-once
  label) and `LinkCard.qml`; green edge for mentions; timer mark for disappearing chats. `src/downloads.cpp` saves videos
  to `E:\Videos\Symchat` and documents to `E:\Downloads\Symchat` (C:\Data\… without a card), streamed to disk, then
  `QDesktopServices::openUrl` (only for files it saved). Compile-checked against Qt 4.8 headers; not verified on N8 (H17, H18, H47).
- Glyphs from `make_icons.py`: doc, pin, contact, poll, timer, viewonce, download. Regenerating rewrote the old PNGs with
  identical pixels (newer Pillow encoder); those were left as they were.
- Harness: new `media` scenario (5 screenshots, checks for kinds, preview arrival, video and document hand-off, mention).
  The `check` scenario's "no number in the report" test matched the bare text `316` and failed once on an unrelated figure;
  it now looks for a phone number pattern.
- Totals: relay 287 passed, 4 skipped; Util.js 108; harness behaviour 10; harness 59 screenshots across 7 scenarios;
  qml4check 0 compile errors (11 run-time messages, all stand-in stubs).

Decision points: D-W5a `type` stays `other` for new kinds (old phones safe) rather than new `type` values; D-W5b previews
on by default (plan D2) with an allow-list switch; D-W5c the phone opens saved files only through `Downloads.open`, which
refuses anything it did not save; D-W5d no "Save to gallery" for photos yet (W7 save media).

## 2026-12-09 — W6 groups, stars, search

- Relay side landed earlier (`1ddca7e`): `/groups/{id}` (members, admins, owner, description), stars kept on the relay
  only (`/messages/{id}/star`, `/starred`; never sent to WhatsApp, never counted against the send budget) and message search.
- Phone: `GroupInfoPage.qml` (read-only: description, members with owner/admin badges, retry on error), opened from the
  chat header for groups. `StarredPage.qml` lists starred messages, unstar in place (put back with a status line when
  the relay refuses), tap opens the chat at that message. Star/Unstar in the message menu; a star glyph in the meta row.
- Search: message hits show an excerpt that starts just before the match (`Util.hitExcerpt`, lead 12 characters at a
  word start), so the match is on screen in a narrow row; tapping a hit opens the chat at that message.
- qml4check caught `{ on: x }`: `on` is a reserved word for the Qt 4.7 QML parser (Qt 6 accepts it). Keys are now quoted.
- Harness: new `groups` scenario (group info, star stored in the relay and nothing sent, unstar menu, starred list, open
  at the starred message, search excerpt).

Decision points: D-W6a stars are relay-local (no WhatsApp star sync: it would be a server-side action on the account);
D-W6b no highlight of the match in search rows: Qt 4.7 `Text.RichText` cannot elide, so the excerpt does the work;
D-W6c group info is read-only (no admin actions: they act on other people's accounts and are out of scope).

## 2026-12-09 — W7 voice and notification UX

- Hold to record: press and hold the mic (300 ms) to record, release to send; slide left past 110 px to cancel, up
  past 80 px to lock (then Send stops and sends). A quick tap still starts a locked recording, as before.
  `Util.holdGesture` decides; `MouseArea.preventStealing` keeps the list from taking the drag.
- Voice preview (Settings → Chats, off by default): a finished note waits in the composer with play/pause, length,
  discard and send. Discard deletes the file. Leaving the chat discards it too.
- Bug fixed: at the 5-minute cap `Recorder` stopped and the note was lost. It now emits `limitReached(path)`; the
  chat says "Voice notes stop at 5 minutes" and the note goes to the preview or out, like a normal stop.
- Notifications: popups for a photo show its caption. Quiet hours (presets: off, 22–07, 23–08, 00–07) keep the popup
  and silence tone and vibration. Reminders (off, 2, 5, 15 min; at most 3, plan D7 default off) while unread messages
  wait and the app is in the background.
- Quick reply: messages that popped up while the app was in the background wait in an inbox (max 20); coming back
  shows them on a card with "1 of 2" arrows, Reply, Open and Mark read. A reply goes through `app.outbox` exactly like
  a typed message, so it shares the send budget, waits while sends are paused and survives a lost connection (the
  harness proves it: paused → nothing sent and one item queued; unpaused → sent through POST /messages).
- Save to phone: received photos, 1280 px from the relay (new size step; EXIF already stripped, test added), saved
  to `E:\Images\Symchat` (C:\Data\Images without a card) as `Symchat-<hash>.jpg`, not opened.
- Harness: new `notify` scenario (6 screenshots), `Platform.active` can now go to the background, `Recorder.hit_limit`,
  `HARNESS_END` to stop a scenario early when bisecting. In Qt 6 only, opening Mila's chat right after the quick reply
  froze ListView in an endless relayout (any `onContentYChanged` handler hides it); the scenario opens another chat
  and HARDWARE H54 asks for the N8 check. The `groups` scenario hung once the same way and passed on rerun.
- Commits: the W6 changes to ChatPage, MessageMenu, Util.js and the harness share hunks with W7 and landed in the W7
  phone commit; the W6 commit alone has a header tap that calls a function from the next commit.

Decision points: D-W7a no recording level meter (QtMultimediaKit 1.1 on Belle exposes no input level); D-W7b quiet
hours and reminders as presets, not a time picker; D-W7c quick reply opens when the app comes to the foreground (a
Belle popup cannot carry a text field); D-W7d reminders off by default (D7); D-W7e saved photos are 1280 px, not the
original (the relay keeps only what it shrank, and the original's EXIF must not reach the phone).

## 2026-12-09 — W8 polish and docs

- Text size (Settings → Chats): Normal, Large, Larger add 0/2/4 px to bubble text and chat-list names and snippets;
  chat rows grow with it. Bubbles still shrink-wrap (the measuring Text shares the body's font).
- Settings → Storage: played voice notes and the pictures cache with their sizes, tap to clear; where saved photos,
  videos and files go (clearing never touches those); free space on E:. New `Storage` C++ class (portable Qt, no
  Symbian calls), which `RelayNam` now also asks for its cache folder. The old "Clear saved voice notes" row moved here.
- Theme check: `tools/uiharness/test_theme.py` reads the colours from the QML and asserts WCAG AA (4.5:1) for bubble
  text and times, list snippets, unread times and the quick-reply card on the dark Belle theme. All pass (lowest:
  outgoing time 6.1:1). A light or third-party theme stays a hardware check (H36).
- C++ compile check: `storage.cpp`, `relay.cpp`, `downloads.cpp`, `audiocache.cpp` with `g++ -fsyntax-only` against
  Qt 4.8 headers (the qml4check container); `recorder.cpp` against two small QtMobility stand-in headers (the container
  has no QtMobility), so only its own code is checked, not the QtMobility API. `platform.cpp` and `main.cpp` include
  Symbian headers and are left to the CI build.
- Docs: README status table per milestone with the four words and the list of what is not done; gateway README
  "Other settings" (poll timeout, access log and why it is off, proxy trust, recording) and what the relay keeps per
  user; PERFORMANCE rows for the phone's caches, text size and the relay media cache (no age limit: open).
- Branch history scanned for keys, tokens and phone numbers: only test values (`bc_signcheck-not-a-real-key-…`, fixture
  numbers like 31611111111). Nothing pushed; the branch has no upstream.

- Harness freeze bisected: opening Mila's chat right after a quick reply loops inside Qt 6's ListView only when
  `positionViewAtEnd()` runs (also with `positionViewAtIndex(count-1, ListView.End)`); with no positioning the chat
  renders normally (10 messages, 794 px). Animations, reactions, rich text and the `atBottom` geometry check are not
  involved. Qt 4.7's ListView positions differently, so this stays harness-only until H54 says otherwise; the scenario
  opens Sam's chat. In the full run `check` and `groups` each failed once (a timing check and the same freeze); both
  pass alone (5 screenshots, 0 errors each).

Decision points: D-W8a text size is a fixed offset, not a scale factor (Belle's fonts come in whole pixel sizes);
D-W8b storage clears only the app's own caches; D-W8c the relay media cache stays without an age limit for now
(deleting media under a phone that still shows the message needs a design: the phone would show a broken picture).

## 2026-12-09 — Media cache age limit

- `RELAY_MEDIA_DAYS` (default 30, `0` off): the hourly housekeeping removes cached files older than that from every
  account's media folder (`media.sweep`, in a thread). Emoji pictures and anything outside the numbered folders stay.
- D-M1, replaces D-W8c: drop everything, originals included. Keeping `.raw` and dropping only converted files would
  not bound the disk, since originals are the large ones (video up to 64 MB, documents up to 25 MB). A swept file is
  fetched from the gateway again; only when the gateway answers 404 for an old message (or there is no gateway id to
  ask with) does the phone get 410 *Expired: open it on your main phone*. Another account still gets 404.
- D-M2: age counts from when the relay wrote the file, not from the last view.
- Cost accepted: where the relay held the only copy (WhatsApp has dropped it), it is gone from the relay after 30
  days. It is still on the main phone.
- The phone shows the relay's text. Downloads and voice notes read the 410 directly. QML's `Image` does not give a
  status, so a picture that fails is asked for once more (`ExpiredNote.qml`): one extra request per failed picture,
  and nothing changes unless the answer is 410. Checked in the UI harness (`expired-media`); the two C++ lines are
  not compiled here, and nothing is verified on the N8. Link preview pictures just disappear.
- VERIFY-LIVE: what OpenWA answers for media WhatsApp no longer serves. Only 404 becomes 410; anything else stays 502.

## 2026-12-12 — Local (phone-only) archive

- Long-press a chat → "Archive on this phone": the row moves from `app.chats` to a third model
  `app.localArchived` (`main.qml`), persisted as one JSON array under the `archivedChats` key
  (`Store.archivedIds`/`setArchivedIds`, `Util.toggleInList`). Nothing is sent to the relay; unarchiving
  is the same action on the Archived page (long-press a phone-only row).
- The Archived page now lists WhatsApp-archived and phone-archived chats together (`combined` model,
  refilled on show/`chatsUpdated`/`localArchiveChanged`, phone-only rows flagged `localArch`); the chat
  list's "Archived (n)" footer counts both. Search still reaches phone-archived chats; the Unread/Groups
  chips and the plain list do not.
- `loadChats`/the chat cache re-place a locally archived chat into `localArchived` on every refresh
  (`upsertChat` target), so a server update never resurrects it into the main list.
- Gotcha found by the harness: a `ListModel.get()` map must be copied to a fresh object *before* `remove()`,
  and `insert()` needs that fresh object — passing the map through inserts an empty row.
- Tested: `test_toggle_in_list_adds_once_and_drops` (Util.js suite, 139 passed) and the `local-archive`
  UI scenario (archive → moves models + pref + footer count, search/chips, Archived page combined model,
  unarchive, server refresh keeps it archived); full phone suite 224 passed, relay 329 passed / 4 skipped,
  ruff clean. Not verified on N8.

## 2026-12-12 — star.png was missing from app.qrc

- `MessageDelegate.qml` shows `../images/star.png` for starred messages, but the file was
  never added to `app.qrc`: deployed in the .sis it would not exist, so the star would be a
  broken image on the phone. Added the `<file>` entry.
- New guard `test_qrc_lists_every_runtime_file_and_nothing_missing` in
  `tools/uiharness/test_util_js.py` checks both ways (a qrc entry without a file fails the
  resource compiler; a runtime file not in the qrc is not deployed). Audited all five apps'
  qrcs with the same rules: only this one was missing. Util suite 140 passed.

## 2026-12-12 — Archived-chat notification policy (was TODO(maaren))

- `notifyArchived` now returns true for @mentions (`m.mentions_me`, set by the relay's
  resolve_mentions): archived chats stay silent, but a mention still interrupts — matching
  WhatsApp. The rule also covers phone-only archived chats: `maybeNotify` now treats
  `isLocalArchived(m.chat)` like the relay's `m.archived`.
- Tested in the harness: archived-events (archived message silent, archived @mention pops,
  active message pops) and local-archive (phone-only archived silent, its @mention pops).

## 2026-12-12 — Relay security audit (pairing/invite brute force, webhook, media paths)

Audited `belle_relay` end to end; no gap found, no code change:

- `/pair` is capped 5 per IP per hour and 30 per hour in total (`pairing.start`); the 8-char
  code never crosses HTTP — approving is the owner's `admin approve` CLI — so there is no
  code-guessing surface. `/pair/poll` needs the 32-byte token (stored hashed, length capped
  at 100 in `pairing.collect`). Already covered by `test_pairing.py`.
- `/invite` guessing is capped 5 per IP per 10 min and 30 per hour globally
  (`routes/public.py`), covered by `test_invite.py::test_guessing_is_capped_per_ip_and_globally`.
- `/hook/{uid}` verifies the OpenWA HMAC-SHA256 signature with `hmac.compare_digest`.
- Media/avatar paths go through `media.cache_path`, which sha256-hashes the id — no path
  traversal. `/events` takes `since` as `Query(ge=0)` and detects a reset relay.
- All of the above is already documented in `docs/PROTOCOL.md`.
- Full local pass after the audit: relay 329 passed + 4 skipped, UI harness 228 passed,
  `test_util_js` 143 passed, `run.py --scenario all` exit 0. README test counts refreshed
  (were 142/226).

## 2026-12-12 — Reduce animation (Lite mode), default on

Settings gains an Appearance section with the switch (`Store.liteMode()`, persisted as the
`liteMode` pref, default **on** until the owner's N8 frame numbers say otherwise; applies on
next start). All 26 `Behavior` sites and all 3 endless animations across 13 QML files are
gated on it; finite one-shot fades (≤ 450 ms) stay. New guard
`test_animations_are_gated_on_lite_mode` (negative-tested), plus
`test_lite_mode_defaults_on_in_the_shipped_app` (the harness copy of Store.js flips the
default to false so the render check exercises the animations). docs/PERFORMANCE.md updated.
- Evidence: relay 329 passed + 4 skipped, uiharness 230 passed, `test_util_js` 145 passed,
  `run.py --scenario all` exit 0 (76 screenshots, 0 errors in all 9 scenarios).
  Rendered; not verified on N8.

## 2026-12-12 — hardening pass on the relay and the phone (quality/continuous-all-apps)

- Request bodies are capped on every path now: X-Api-Key auth reads through
  `read_capped(MAX_SIGNED_BODY)` like the signed path, and the unauthenticated
  `/invite` + `/pair/poll` cap at 4 KiB (declared Content-Length checked first).
  Tests: `test_invite_body_is_capped_before_reading`, `test_authed_body_is_capped_too`.
- The live SQLite DB is chmod'ed 0600 right after connect (it holds hook secrets and
  key hashes; only backups were 0600 before). Test: `test_db_file_is_created_0600`.
- `GET /link/qr.png` serves a cached PNG within a 10 s gap per account (the phone polls
  every 15 s), so a stuck phone can't flood the gateway; the cache is cleared on
  `/link/reset`. Test: `test_link_qr_is_served_from_cache_within_the_gap`.
- Image decoding checks the header before decoding (`_check_pixels`: 30 MP received,
  40 MP sent) in `shrink_image`/`avatar`/`photo_for_send` — PIL's backstop only fires at
  2x the cap. Test: `test_media_refuses_decompression_bombs`.
- The phone's `request()` aborts at 15 s by default and answers status 0 (the long-poll
  passes 0 and keeps its own 40 s watchdog), so a dead relay no longer hangs a screen.
- Evidence: relay 336 passed + 4 skipped, ruff clean; uiharness 231 passed
  (`test_util_js` 146, others 85), `run.py --scenario all` exit 0 (0 QML errors, 9 scenarios).
  README test counts refreshed.

## 2026-12-12 — cap the webhook body before reading it (quality/continuous-all-apps)

- `POST /hook/{uid}` read the whole body into memory before the HMAC check; an
  oversized post from anyone who can reach the port was a memory spike. The body now
  goes through `read_capped(MAX_HOOK_BODY)` (inline-media base64 size + 1 MB, ~86 MB
  ceiling; the declared Content-Length is checked first, so oversize is refused 413
  without reading). Test: `test_hook_body_is_capped_before_reading`.
- Evidence: relay 337 passed + 4 skipped (was 336), ruff clean. README count refreshed.

## 2026-12-12 — malformed webhooks can no longer 500 the gateway (quality/continuous-all-apps)

- `POST /hook/{uid}` dispatched events inline: any exception from a malformed payload
  (bad JSON, non-dict data, a KeyError in convert) answered 500, which makes the gateway
  retry the same broken event forever. The dispatch is now wrapped: bad JSON -> 400,
  non-dict payload/data tolerated, any handling error is logged and answered 200.
  `spawn()` now catches every Exception (was OpenWAError only), so a background task can
  never die as an unretrieved task exception. Test: `test_hook_survives_malformed_events`.
- Evidence: relay 338 passed + 4 skipped (was 337), ruff clean. README count refreshed.

## 2026-12-12 — private file modes for the data and recording dirs (quality/continuous-all-apps)

- The DB file was chmod'ed 0600, but the data dir itself (which also holds decrypted
  media) and the RELAY_RECORD_DIR folder (redacted chat traffic) were created with the
  default umask. Both are now 0700. Tests: `test_data_dir_is_created_0700`,
  `test_recording_dir_is_created_0700`.
- Evidence: relay 341 passed + 4 skipped (was 339), ruff clean. README count refreshed.

- 2026-12-12: reaction emoji in message rows now decode at `sourceSize` 16x16 (relay already draws
  them at s=40). Enrollment is TLS-only: `/invite`, `/signup`, `/pair/poll` answer
  403 {enroll: "tls"} on plain HTTP instead of returning the API key; the HMAC already binds
  method + full request target (documented in PROTOCOL.md, tamper-tested in test_signing.py).
  Evidence: relay 338 passed, ruff clean, qmlcheck OK, uiharness 231 passed.

- 2026-12-12: every response carries `X-Content-Type-Options: nosniff` via an `@app.middleware("http")`
  wrapper (covers the HTTPException handler's JSON and media routes too); documented in
  docs/PROTOCOL.md. Test `test_every_response_carries_nosniff` covers a 200, a 401 and a 404.
  Evidence: relay 343 passed + 4 skipped (was 342), ruff clean. README refreshed.

- 2026-12-12: concurrent `/events` long-polls are capped at 64 per relay process
  (`Hub.MAX_WAITERS`); beyond that `/events` answers `429 {"error":"busy"}`. Test:
  `test_hub_waiter_cap`; PROTOCOL.md documents the 429.
  Evidence: relay 344 passed + 4 skipped (was 343), ruff clean. README refreshed.

- 2026-12-12: the signed-request nonce set now keeps only SKEW (300 s) of entries instead of
  2*SKEW — a replay must carry a timestamp within ±300 s, so older nonces can never validate
  again — and is hard-capped at MAX_SEEN=100k entries (oldest evicted first under a flood).
  Replay protection inside the window is unchanged. Test: `test_nonce_window_is_skew_and_the_set_is_capped`.
  PROTOCOL.md now says 5 minutes. Evidence: relay 345 passed + 4 skipped (was 344), ruff clean.
  README refreshed.

- 2026-12-12: cross-language parity is now tested: the phone's real
  `client/app/qml/js/Emoji.js` runs under node and its `key()` must equal
  `belle_relay.emoji.key()` on astral/VS16/ZWJ/keycap/skin-tone vectors, and every
  `BUNDLED` entry's name must satisfy `key(emoji) === name`, so bundled pictures and
  `/emoji/<key>.png` URLs can never drift apart. Test:
  `test_phone_emoji_key_matches_the_relay` (skips when node is absent).
  Evidence: relay 346 passed + 4 skipped (was 345), ruff clean. README refreshed.

- 2026-12-12: the three places that name bundled emoji pictures must now agree:
  `BUNDLED` in `client/app/qml/js/Emoji.js`, the `client/app/emoji/*.png` files on
  disk, and the `<file>` entries in `client/app/app.qrc` (a missing png or qrc entry
  would 404/blank on the phone). Test:
  `test_bundled_pictures_exist_on_disk_and_are_packaged`.
  Evidence: relay 347 passed + 4 skipped (was 346), ruff clean. README refreshed.

- 2026-12-12: every relay path the phone calls must be a route the relay registers:
  `test_phone_parity.py` scans `client/app/qml` for path literals (28) and matches them
  against the relay's 39 routes, with concatenated prefixes/suffixes matching `{placeholder}`
  segments, so a renamed route cannot 404 on the phone silently.
  Evidence: relay 348 passed + 4 skipped (was 347), ruff clean. README refreshed.

- 2026-12-25 (branch `sentry-privacy`): the Sentry reporting added on 2026-12-18 used the SDK's defaults, so with a DSN
  set an error would have sent message text, phone numbers (path, exception text, gateway address), local variables and
  client addresses. Reproduced on sentry-sdk 3.1.0 with a recording transport. `observability.py` now switches that
  collection off and runs what is left through `mask()`; `tests/test_observability.py` failed on the old code. The compose
  file passed no `SENTRY_DSN` to the relay then, so nothing was sent from a deploy that used it unchanged. It passes it
  now (gateway/README.md), and the gateway's answers are kept out of exception messages and so out of reports. `tools/uiharness/requirements-ci.txt` was not regenerated when `sentry-sdk` was added: done now.
  Evidence: relay 364 passed + 4 skipped (was 354), ruff clean. Not tried against a real Sentry project.
