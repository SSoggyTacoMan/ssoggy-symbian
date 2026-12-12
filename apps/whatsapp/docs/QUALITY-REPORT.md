# Symchat quality plan W0-W8: final report

Branch `quality/whatsapp` (local only: no upstream, never pushed, no PR, no CI build, nothing deployed;
`gateway/deploy.sh` and server config untouched). 29 commits (this report included) on top of `main` at `717b330`. Day-by-day detail and
every decision's reasoning: [JOURNAL.md](JOURNAL.md).

Verification words used throughout: **tested against the fake gateway**, **rendered (UI harness)**,
**compile-checked**, **not verified on N8**, **not verified with a real account**. Nothing in this branch has been run
on an N8 or against a real WhatsApp account.

## Milestones

| | What landed | How far it is checked |
|---|---|---|
| W0 | Baseline counts, [PROTOCOL.md](PROTOCOL.md), [HARDWARE.md](HARDWARE.md), journal | — |
| W1 | Redacted OpenWA recorder (numbers, keys, links, places, free text), log masking, [VERIFY-LIVE.md](VERIFY-LIVE.md) | tested against the fake gateway; redaction tests |
| W2 | Kill switch, slow mode, ban-risk watch, backup and restore, gateway README procedures | tested against the fake gateway; rendered (paused banner) |
| W3 | SHA-256 certificate pinning and trust dialog, HMAC-signed requests over http, pairing code, device check | tested against the fake gateway; rendered; C++ compile-checked; not verified on N8 |
| W4 | `app.py` split into `routes/` + `hooks.py` behind golden JSON tests, `ChatPage` split, [PERFORMANCE.md](PERFORMANCE.md) | tested against the fake gateway; rendered |
| W5 | Video, GIF, document, location, contact, poll, view once, mentions, SSRF-safe link previews | tested against the fake gateway; rendered; C++ compile-checked; field names not verified with a real account |
| W6 | Group info, starred messages, search excerpts | tested against the fake gateway; rendered |
| W7 | Hold to record with slide to cancel, voice preview, quick reply, quiet hours, reminders, save photo (1280 px, no EXIF), 5-minute cap fix | tested against the fake gateway (relay side); rendered; C++ compile-checked; not verified on N8 |
| W8 | Text size, Settings → Storage, theme contrast test, README status table, gateway README settings | rendered; contrast tested; C++ compile-checked; not verified on N8 |

Not done (listed in the README status table too): no voice playback speed; no recording level
meter. Landed after W8: unread-first sort (opt-in setting, tested) in place of the old gap; Landed after W8: D-W4c (100-message in-memory cap, `Util.trimModel`, unit-tested)
and D-W8c (relay media cache age limit, `RELAY_MEDIA_DAYS` default 30, daily sweep, tested). Landed 2026-12-12: local
(phone-only) archive — long-press "Archive on this phone" moves a chat out of the main list into a third model
(`localArchived`, pref `archivedChats`), the Archived page lists server- and phone-archived chats together
(long-press to unarchive the phone-only ones), search still finds them, a server refresh keeps them archived
(`local-archive` harness scenario + `Util.toggleInList` unit test).

## Test counts

| Suite | Before (W0) | After (W8) |
|---|---|---|
| Relay pytest (with ffmpeg) | 160 passed, 4 skipped | 293 passed, 4 skipped |
| of which isolation (key A never sees key B, 404 not 403) | in the above | 19 |
| `Util.js` unit tests | 92 | 134 |
| Native helpers (SHA-256, HMAC, etc. vs Python) | — | 59 |
| Theme contrast (WCAG AA) | — | 8 |
| Harness behaviour tests | 10 | 10 |
| Harness screenshots | 46 | 73 in 9 scenarios |
| qml4check (Qt 4.7 parser) | 0 errors, 7 run-time messages | 0 errors, 26 run-time messages (all `platformStyle`/`pageStack` missing in the stand-in stubs) |

The 4 relay skips: 3 need the Noto Color Emoji font, 1 needs an ffmpeg with AMR.

Harness note: in the full run `check` and `groups` each failed once (a timing check, and a Qt 6 ListView freeze);
both pass alone with 0 errors. The freeze was bisected to `positionViewAtEnd()` under Qt 6 in one data set; it is
harness-only until the owner checks H54.

## Screenshots (73)

- welcome (4): welcome, wrong-code, joined, link-qr
- open (4): setting-up, link-qr, linked, chats
- link (3): link-starting, link-qr, link-code
- pair (2): pair-code, paired
- main (36): chats, conversation, sending, read-and-incoming, slow-down, voice, photo, chats-after, group, settings,
  recording, voice-sending, voice-sent, photo-picker, photo-caption, photo-sending, media-sent, typing-in-list,
  search, unread-filter, typing-in-chat, search-hit-opened, jump-to-latest, search-nothing-found, swiping, reply-bar,
  reply-sent, react-picker, react-all, reactions, editing, edited, message-menu, forward-to, deleted-for-everyone,
  sending-paused
- check (5): settings, device-check, trust-dialog, certificate-changed, settings-pinned
- media (5): video-gif-document, location-contact-poll, link-preview, video-downloading, mention
- groups (5): group-info, starred-bubble, menu-unstar, starred-list, search-excerpt
- notify (9): quick-reply, quick-reply-next, hold-slide-to-cancel, voice-preview, settings-notifications,
  quiet-hours-presets, settings-storage, chats-larger-text, chat-larger-text

Run `.venv/bin/python tools/uiharness/run.py --out <dir>` to regenerate them.

## Tested only against the fake gateway

Everything on the relay side: every OpenWA field name and event shape for the new kinds (video, GIF, document,
location, contact, poll, view once, mentions), reactions and edits, group metadata, ack codes, pairing-code linking,
session recovery, the ban-risk counters' triggers, media conversion against real WhatsApp files, link-preview fetching
of real sites. `relay/tests/fake_openwa.py` answers what OpenWA's SDK types (MIT) say it should; the real gateway
may differ. VERIFY-LIVE L28-L29 (`isViewOnce`, `gifPlayback`) are guesses.

## Needs the owner

- [VERIFY-LIVE.md](VERIFY-LIVE.md) L1-L34: real-account checks, recorded with the redacting recorder.
- [HARDWARE.md](HARDWARE.md) H1-H54: N8 checks. The new ones from this branch include H24-H31 (hold to record,
  preview, quick reply, quiet hours), H35 font size, H36 light/third-party theme, H37-H39 pinning and signing, H46
  scroll memory, H47 video hand-off, H51 five-minute cap, H52 save a photo, H53 reminders, H54 chat after quick reply.
- `platform.cpp` and `main.cpp` use Symbian headers and are only built by CI (not run here: paid CI is the owner's
  call). `recorder.cpp` was compile-checked against two small QtMobility stand-in headers, so its use of the real
  QtMobility API is not checked.
- Merging to `main` deploys the relay and publishes a `.sis`: that and any push are the owner's call.

## Licence notes

Symchat is MIT. No code was copied from any outside project. Ideas only (read, not copied):
simpletoolsindia/nokia-whatsapp (no licence: signed http idea), WhatsBelle (GPL-3.0), wazapp/yowsup (GPL),
mautrix-whatsapp (AGPL-3.0: edge cases), whatsappgo (GPL-3.0), NIKINIKI (GPL-3.0: video black-screen note).
Field names came from OpenWA's SDK types and Baileys (both MIT), read only. The SHA-256/HMAC code in
`client/app/src/sha256.cpp` is written here, MIT like the rest, and checked against Python's `hashlib`/`hmac`.

## Decision points (each has a working default; change any of them)

D-W1a recording via an overlay compose file · D-W1b the redactor also replaces text and names · D-W2a status is
CLI-only · D-W2b log rotation documented, not automated · D-W2c ban-risk thresholds are guesses in `admin.py` ·
D-W2d wuzapi spike not done · D-W3a welcome *Test connection* pins silently · D-W3b signing is opt-in by relay level,
`X-Api-Key` stays · D-W3c/d key storage and pairing hand-over · D-W4a golden JSON characterization · D-W4b `composer`
alias kept · D-W4c done: 100-message in-memory cap (`ChatPage.maxMsgs` + `Util.trimModel`, unit-tested) · D-W5a new kinds keep `type: other` · D-W5b previews server-side ·
D-W5c files open only through `Downloads` · D-W5d (superseded by W7 save photo) · D-W6a stars are relay-local ·
D-W6b no match highlight · D-W6c group info read-only · D-W7a no level meter · D-W7b quiet-hours presets ·
D-W7c quick reply on foreground · D-W7d reminders off by default · D-W7e saved photos 1280 px · D-W8a text size as
fixed offsets · D-W8b storage clears only app caches · D-W8c done: media cache age limit via `RELAY_MEDIA_DAYS` (default 30) + daily sweep.

No bulk, broadcast, auto-reply, scheduled-send or scraping feature was added. Quick reply shares the existing send
budget (`app.outbox`) and is held while sends are paused; the harness proves it.

## Folder survey (local checkout, 2026-12-09)

- `/Users/maaren/symbian-monorepo`: main checkout. It was on `main` when this work started; at the end it is on
  `slack-signin-pairing` (switched outside this branch's work, left as it is), with 3 untracked or changed entries.
- `.claude/worktrees/cranky-bassi-5697d0`: this branch, `quality/whatsapp` (no upstream).
- `.claude/worktrees/elated-vaughan-074cbc`, `.claude/worktrees/quizzical-fermat-f23f7c`: branches `claude/…` at
  `717b330` (= `main`), nothing uncommitted; safe to remove when no session uses them.
- Branch `wip/whatsapp-outbox-failed`: outbox work rescued from an old worktree (failed sends stay for Retry); not
  merged into this branch.
- An earlier session deleted merged local branches and removed this branch's upstream.
- `/Users/maaren/Claude Code/Slack for Symbian`: session notes only, no code.

## Secrets

`git log -p main..quality/whatsapp` was scanned for Slack tokens, GitHub tokens, private keys, AWS keys, relay keys and
phone numbers. The only hits are test values: `bc_signcheck-not-a-real-key-…`, a fake key used as redaction-test
input, and patterned fixture numbers such as 31611111111.
