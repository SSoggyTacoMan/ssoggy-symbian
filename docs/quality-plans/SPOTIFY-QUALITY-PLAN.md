# Symspot quality plan: prove it on the phone, then make it solid

> Written to be handed to a fresh agent as a `/goal`, same shape as the Slack plan (`SYMBSLACK-PLAN.md`).
> Read section 1 (rules) and section 12 (definition of done) first. Shared workstreams (X1-X9) and the license matrix are in
> [00-INDEX-AND-SHARED.md](00-INDEX-AND-SHARED.md); the parts you need are repeated here.
> Research date: 2026-12-09. Facts about the code come from reading `apps/spotify` (README, CLAUDE.md, PLAN.md, HANDOFF_PLAN.md,
> BITCHORD_PLAN.md, NOTICE.md, TESTING*.md, `relay/symspot_relay/{audio,librespot,tls,discovery,api}.py`, `phone/shell/src/relaynet.cpp`,
> file listings, greps). Nothing was built or run.

## 0. Context and honest state

**Symspot** = Spotify for the Nokia N8 (Symbian Belle, Qt 4.7, Qt Quick 1.1, 680 MHz ARM11). Two parts:
the **phone app** (QML + a C++ shell in `phone/shell/src`: `pcmplayer`, `streamproxy`, `relaynet`, `nowplaying`, `mediakeys`, `locallibrary`, `settings`) and the **relay**
(Python/aiohttp, 6.0k lines in `relay/symspot_relay`). The relay talks to Spotify's Web API (library, search, control), runs **librespot** as a Spotify Connect device called "N8"
with the `pipe` backend, and streams audio to the phone over HTTPS. Audio goes out as raw PCM (S16LE 44.1 kHz stereo, about 1.4 Mbit/s) or, on request, MP3 160 kbit/s or AAC 96 kbit/s through ffmpeg (`api.py` lines 38-39).
The phone talks to the relay with a self-signed certificate it pins at pairing; the setup page shows the same fingerprint to compare.
It is GPL-3.0-only because parts are ported from [BitChord](https://github.com/kushagrasinghx/BitChord) (see `NOTICE.md`).

Feature list (README): Home, Search, Library, Playlists (add/remove, create), Now Playing (swipe cover, like, seek, shuffle, repeat, volume), Queue (read, jump, add), Connect (play on the phone or control other devices),
volume keys and headset buttons, mini player, home-screen widget, popup for new songs, AVRCP 1.3 text for car stereos, background mode, lyrics (LRCLIB), sleep timer, song info, recent searches, haptic vocabulary, Replay, history, local-file library.

**What is wrong, in order of importance:**
1. **Nothing is verified on an N8.** README says "feature-complete for a first phone test (v0.2)". `BITCHORD_PLAN.md` marks relay items `[x]` but nearly every phone item `[~]` (built, not tried on the N8);
   Phase A (lyrics) and B (Now Playing polish) both end in an unticked "Check on the N8". `phone/TESTING.md` is a 1.5-hour test script that **answers the open M0 questions (S1 audio format stability, S3 volume keys, S6 TLS)**; nobody has recorded results.
   Fifteen-plus phone-side features stack motion (springs, backdrop crossfade, marquee, lyrics reflow) on a CPU where "every full-screen repaint costs": the risk is that each one is fine alone and unplayable together.
2. **No UI harness.** Only `phone/tools/qmlcheck.py` (Node syntax check), a few Node tests (`test_util.js`, `test_lyricclock.js`, `test_nowplayinglayout.js`, `test_root_back.js`), and the monorepo-wide Qt 4 QML check (`tools/qml4check`).
   Nothing renders a screen, so layout bugs, overlapping text and broken bindings are found only on the phone. Slack and WhatsApp have a harness.
3. **Audio is the product and it is the least proven part.** Open questions from `PLAN.md` section 5: S1 stable format for 30+ minutes, S3 key events, S6 TLS on Reborn. Plus things never measured: buffer underruns over WLAN vs 3G,
   behaviour when the relay or librespot restarts mid-song, gapless transitions, a call or alarm interrupting, battery drain with the screen off.
4. **Dependence on two moving targets.** Spotify's Web API changed again in Feb and July 2026 (Premium required for dev mode, search `limit` max 10, several endpoints removed, per-account quota, `429 QUOTA_EXCEEDED`).
   I checked `webapi.py` earlier in this research: the relay already follows the new rules (Feb endpoint migration, the `listable` fallback). Keep it that way and add user-facing messages and caching (section 4.5).
   librespot can break whenever Spotify changes its servers (risk R2 in PLAN.md); there is a pin-and-update procedure on paper but no automated check.
5. **Possible SNI trap on public relays.** Symspot's README describes a public setup site on a server behind nginx with a real certificate. The nnproject HTTPS patch for Symbian players is reported **not to send SNI**; if Reborn's Qt TLS patch also omits SNI, any shared nginx with several virtual hosts will serve the wrong certificate and every connection fails. Unknown for Qt: must be a Device-Check row (section 4.2).
6. **Large files and stacked features.** `NowPlayingPage.qml` 933 lines, `Store.qml` 845, `locallibrary.cpp` 753, `PhoneTestPage.qml` 548, `WelcomePage.qml` 592; `ReplayPage.qml` 427. The phone shell has C++ tests (`tst_phone_shell.cpp`) but they need Qt and their CI status was not checked.
7. **Feature gaps vs the official app** (section 3): podcasts and audiobooks, radio/autoplay after the queue ends, device volume control per device, queue removal and reordering (the Web API does not offer it), crossfade/gapless (librespot pipe backend), offline cache on the phone.

**Already good (do not redo):** relay tests (api, flows, queue, playlists, replay, sleep, lyrics, art, audio, tls, easy setup, diag), pairing with a code and fingerprint comparison, `QSslSocket::supportsSsl()` checked in `relaynet.cpp:319` and `main.cpp:76`,
a **Phone test page** (HTTPS, tone per format, dropouts, key presses) that posts results to the relay, a sensible budget attitude ("the relay does heavy work once; the phone draws flat images and text"), traps list in `HANDOFF_PLAN.md` section 6, dev loop through `E:\Data\Symspot\dev.txt`.

## 1. Rules of engagement

1. Work in `~/symbian-monorepo/apps/spotify` on branch `quality/spotify` from a clean `main`. A push to `main` touching `apps/spotify/phone/` builds a `.sis` that Symstore will serve; relay changes deploy automatically: `.github/workflows/spotify-relay.yml` runs the tests and, when they pass on `main` (push or "Run workflow"), its `deploy` job runs `apps/spotify/relay/deploy/update.sh` on the server. No manual deploy step exists.
   No push, no PR, no merge unless the owner asks.
2. **Respect the existing BitChord markers**: `[x]` done and tested, `[~]` built, not tried on the N8, `[ ]` not started. Never turn `[~]` into `[x]`; only the owner can after a hardware run.
3. **Three words, never mixed**: *compile-checked* (CI `.sis` + `tools/qml4check`), *rendered* (UI harness screenshot), *verified on N8* (owner only).
4. Keep all Spotify specifics in one relay module (`webapi.py`, `auth.py`, `commands.py`); the phone protocol is ours (risk R1). The phone never sees a Spotify token.
5. Never put client secrets, refresh tokens, the relay pairing key or librespot credentials in git, logs, tests or chat. Test redaction.
6. Spotify rules: Premium only, personal use, no audio redistribution, relay listens on the home network or behind the owner's own server. **Never add offline downloading or any bypass** of what librespot plays live. Unofficial lyric mirrors stay off by default.
7. ES5 JS in QML, `.pragma library` for `js/`, QtQuick 1.1, no `let/const/=>`, no `Array.prototype.find`; QML id must not equal a child's property name (trap: `lyricsModel` vs `lyrics`).
8. **GPL rule:** Symspot is GPL-3.0-only. You may adapt code from MIT/BSD/ISC/Apache-2.0 and from **GPL-3.0** projects (with credit in `NOTICE.md` and in the file header). **Not** from GPL-2.0-only (mobbler), no-license repos (cloudmusicqt, SpotWear) or source-available repos. Update `NOTICE.md` for every port.
9. Do not regenerate icons by hand; use `phone/tools/make_icons.py`. Do not commit the signing key.
10. Commits: `Area: what changed`, tests and docs together, ending with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Tick boxes in `BITCHORD_PLAN.md` honestly.
11. Leave small decision points with defaults; list them in the final report.

## 2. Curated reference library (what to read, what to take, what is allowed in a GPL-3.0 app)

### 2A. Same app, closest cousins (Spotify on a constrained phone)
| Repo | L | What it is | Take |
|---|---|---|---|
| [damianolampisti00/Jukeberry](https://github.com/damianolampisti00/Jukeberry) | GPL-3.0, **copy allowed** | BlackBerry 10 Spotify Connect client: go-librespot + a small gateway streaming Opus over one WebSocket (binary frames for audio and cover). | Queue editing via a small go-librespot patch (the Web API cannot); Bluetooth and lock-screen routing; reconnect state machine; audio framing; how the gateway sets buffer sizes. Read the gateway before changing streaming. |
| [kiriharareinanya-code/SpotWear](https://github.com/kiriharareinanya-code/SpotWear) | no license, ideas only | Wear OS player with librespot JNI | **Preview fallback when Spotify refuses an audio key** (`AudioKey(0,1)` errors): play the 30 s preview instead of a silent failure. Monet colours from cover. Sleep timer. |
| [Martinikaws/Astral](https://github.com/Martinikaws/Astral) | GPL-3.0 | Wear OS player with lyrics | Lyrics layout for tiny screens. |
| [rggammon/minuet](https://github.com/rggammon/minuet) | GPL-3.0 | Slint touchscreen player on go-librespot (REST + WebSocket on `127.0.0.1:3678`) | "Playback must not depend on the UI" (relay already follows this); a minimal state model. |
| [devgianlu/go-librespot](https://github.com/devgianlu/go-librespot) | GPL-3.0, copy allowed | Go Connect device with REST API + WebSocket events, on-disk cache, **crossfade, loudness normalisation, podcast resume, Jam/DJ** | Candidate replacement/second backend (section 8, S6b). Check that it has a `pipe` audio backend; I did not verify this. |
| [librespot-org/librespot](https://github.com/librespot-org/librespot) | MIT | what the relay runs today | `--help` flags to audit: `--autoplay`, `--normalisation-*`, `--gapless`, `--volume-ctrl`, `--cache-size-limit`, `--enable-volume-normalisation`. **Flags named from memory; verify against the installed version.** |
| [kokarare1212/librespot-python](https://github.com/kokarare1212/librespot-python) | Apache-2.0 | Python Spotify library | Alternative to a subprocess. Not recommended (maintenance risk), but good for reading how audio keys, track metadata and episodes are fetched. |

### 2B. Qt/QML Spotify clients on desktop (layout and queue UX, GPL-3.0 allowed)
| Repo | L | Take |
|---|---|---|
| [kraxarn/spotify-qt](https://github.com/kraxarn/spotify-qt) (1.5k stars) | GPL-3.0 | Library, queue and now-playing layout in Qt; device switching; playlist handling; lyrics; how it copes with rate limits. |
| [swiftify-org/swiftify](https://github.com/swiftify-org/swiftify), [fatyzzz/materialfy](https://github.com/fatyzzz/materialfy) | GPL-3.0 | QML Material-style Spotify layouts with librespot. |
| [Rigellute/spotify-tui](https://github.com/Rigellute/spotify-tui), [aome510/spotify-player](https://github.com/aome510/spotify-player) | MIT | Terminal clients: library navigation, device list, queue, error messages for the Web API quirks (empty devices, 204s, 403 Premium). Copyable. |

### 2C. Symbian audio, Belle patterns and traps (comparable apps)
| Repo | L | Take |
|---|---|---|
| [likidu/podin](https://github.com/likidu/podin) + [qt-symbian-belle-starter](https://github.com/likidu/qt-symbian-belle-starter) | MIT | Device-verified: **never write `Audio.position` (error -12014 kills audio until restart; seek in C++)**, QSYMSQL, `/private/<UID>` quirk, artwork cache rules (extension from `Content-Type`), SSL on C++ replies. Check each lesson against `Mp3Player.qml`, `LocalPlayer.qml` and `pcmplayer.cpp`. Copyable. |
| [Allstar12345/Star-Player-Symbian](https://github.com/Allstar12345/Star-Player-Symbian), [yeatse/RhythmBelle](https://github.com/yeatse/RhythmBelle) | MIT | Media-key handling, persistent volume, now-playing text for the lock screen. Copyable. |
| [msahincelen/belle-apps-AllYouNeed](https://github.com/msahincelen/belle-apps-AllYouNeed) `BelleMusic` | GPL-3.0, copy allowed | Local player UI and library scanning on Belle; Pigler use. |
| [piglerorg/pigler](https://github.com/piglerorg/pigler) | GPL-3.0, copy allowed | **Notification shade entries and a "now playing" notification on Belle.** Needs `All -Tcb` (hacked phone or developer certificate) and a bug can freeze the phone. Spike only (S8). |
| smpc (Symbian MPD client, repo not re-checked), [musikloud2](https://github.com/marxoft/musikloud2), cloudmusicqt (repo not re-checked) | mixed; cloudmusicqt has no license | Qt streaming players: buffering UI, error states, cover art, seek bar behaviour. Read the licenses before using any line. |
| QTMOBILITY-2052 (Qt bug tracker) | n/a | MP3 over HTTP stops after about 2:15 on Symbian (reported); `streamproxy.cpp` exists (local TCP proxy with a bounded queue) and is probably the cure. **Add a hardware row: MP3 and AAC play past 10 minutes.** |
| nnproject HTTPS player patch (see Discord plan 2C) | check | No SNI reported. Read before choosing a public hosting setup. |
| mobbler (Last.fm scrobbler for Symbian; repo location not re-checked in this pass) | **GPL-2.0-only: do not copy** | Last.fm scrobbler for Symbian; read to learn how scrobbling states work. |

### 2D. APIs and data
| Source | L | Take |
|---|---|---|
| Spotify Web API changelogs ([Feb 2026](https://developer.spotify.com/personal/documentation/web-api/references/changes/february-2026), [July 2026](https://developer.spotify.com/personal/documentation/web-api/references/changes/july-2026)) | docs | Read both (done 2026-12-09). Facts: dev mode needs Premium; search `limit` max 10; removed endpoints (several-X, artist top tracks, new releases, categories, ...); `Retry-After`; July: quota per account, up to 25 Client IDs per developer, new `429 QUOTA_EXCEEDED` body. March and May 2026 changelogs not read (March reverts some field removals). |
| [LRCLIB](https://lrclib.net) and clients | free API | Already used by `lyrics.py`. |
| ListenBrainz / Last.fm APIs | free | Scrobbling (BitChord C4); tokens live on the relay only. |
| [pipacs/o2](https://github.com/pipacs/o2) | BSD-2-Clause | Qt OAuth client; only if sign-in ever moves onto the phone. |
| [crmne/spotifast](https://github.com/crmne/spotifast) | check | The sign-in model Symspot borrowed; re-read when Spotify changes OAuth rules. |

### 2E. Ideas only (UI, motion, lyrics)
BitChord (GPL-3.0, already ported, see `NOTICE.md`), Spicetify extensions (lyrics, history, themes, GPL/MIT mixed: read the licenses), Spotify's own design for Replay and "Wrapped" cards.

## 3. Feature parity matrix vs the Spotify app

*Have* = in README/BITCHORD_PLAN. *Audit* = not documented; the agent must check. All phone items are **not verified on N8** unless the owner records it.

| Area | Spotify app | Symspot today | Plan |
|---|---|---|---|
| Playback on phone, remote control of other devices | yes | have | S2, S3 |
| Home, Search, Library | yes | have (search max 10 per type since Feb 2026) | S5 cache |
| Queue (view, jump, add) | yes | have | remove/reorder impossible via Web API; S6b go-librespot/Jukeberry-style patch is a spike |
| Playlists (add, remove, create) | yes | have | reorder own playlists: `U3` later |
| Liked Songs, albums, artists | yes | have | follow artist needs scope not requested (documented) |
| Lyrics | yes (sync) | have line sync (LRCLIB); word sync planned (E1-E3) | S7 |
| Podcasts / shows / episodes | yes | **audit** (`episode` appears in relay and phone code: find out how far) | S6 |
| Audiobooks | yes | **missing** | out of scope unless owner asks |
| Radio / autoplay after the queue | yes | **missing** | S6 (`--autoplay` flag or `radio` endpoint: verify) |
| Crossfade, gapless | yes | not offered by the `pipe` backend (audit gapless) | S6b only if go-librespot is adopted |
| Volume normalisation | yes | have (`--enable-volume-normalisation`) | |
| Per-device volume, device list | yes | have (device list); volume slider on Devices page is U5 `[ ]` | S6 |
| Sleep timer | yes | have (`[~]`) | S2 |
| Offline downloads | yes | **never** (Premium rules) | never |
| Replay / history | yes | have (`[~]`) | |
| Scrobbling | third-party | **missing** | S8 |
| Car/Bluetooth metadata, media keys | yes | have (AVRCP 1.3, keys) | S2 hardware rows |
| Home-screen widget, popup | yes | have | |
| Local files library | no | have (nice extra) | |
| Notification shade player | yes | **missing** (needs Pigler; GPL OK) | S8 spike |
| Landscape Now Playing | yes | planned E5 | S7 |
| Light theme, font size | system | **audit** | S9 |
| Offline mode (last library visible) | yes | **audit** | S5 |
| Share, Jam, collaborative playlists | yes | **never** | |

## 4. Quality workstreams (what to fix, with evidence and cure)

### 4.1 The N8 gate (before any new feature)
- The owner already wrote the script: `phone/TESTING.md` (1.5 h: install, HTTPS, formats, 30-minute stability, keys) and `phone/TESTING_BACK.md` (Back/Exit/task switch/widget). Create `docs/HARDWARE.md` (X7) that merges both with the BitChord `[~]` list, one row per check: *Test, Steps, Expected, N8 result, Date, Firmware*.
- Add rows the existing scripts lack: **SNI** (connect to a relay on a shared nginx with two vhosts), **TLS 1.2 ciphers** (relay accepts TLS 1.0+; record what Reborn negotiates), MP3/AAC playback past 10 minutes (QTMOBILITY-2052), relay restart mid-song, librespot crash mid-song, WLAN loss and rejoin, a phone call during playback, alarm during playback, screen off for 30 minutes (battery %), headset buttons, car stereo text, lyrics at the start/middle/end of a song, backdrop fade and cover spring frame feel, Now Playing with lyrics + sleep timer + queue open.
- Make the **Phone test page** print a one-screen summary the owner can photograph, and have the relay save results (it already does) in a format that `docs/HARDWARE.md` can quote.
- Agents never mark a row pass. Everything stays `[~]` until a human runs it.

### 4.2 Device Check additions (X2)
- `PhoneTestPage.qml` exists. Add: SNI test, cipher report, `supportsSsl()` result, free heap, free disk on `E:`, image decode peak (a 640 px JPEG), **frame meter** (a `FrameMeter.qml` that counts `Timer` ticks vs expected during an animation and reports average fps and worst frame) so the "is the motion OK" question has a number (D2 in the BitChord plan: "can the N8 slide a full page at 30 fps?").
- Show the results as pass/fail rows plus "Copy/Send report" (no tokens).

### 4.3 UI harness (X1) and mock relay
- Copy `apps/whatsapp/tools/uiharness` to `apps/spotify/tools/uiharness`. Audit whether the relay has a demo mode; if not, add `python -m symspot_relay --demo` with a fake Spotify upstream (library, playlists, a queue, lyrics fixture with synced lines, history, replay, a device list, a podcast show) so the real relay code serves the harness.
- Scenarios: `welcome`, `pairing`, `home`, `search`, `library`, `playlist`, `album`, `artist`, `now-playing` (cover only, with lyrics, with sleep timer open, long title, explicit badge), `queue`, `devices`, `settings`, `replay`, `history`, `phone-test`, `local`, `offline`, `error`.
- Fail on any QML error/warning; save PNGs to `dist/ui/`; add `.github/workflows/spotify-ui-tests.yml` (copy the WhatsApp one); keep `tools/qml4check` green.
- Honest limit: it does not measure speed. Frame numbers come only from the N8 (4.2).

### 4.4 Performance gate ("lite mode first")
- Problem: BITCHORD phases B, D, G add backdrop crossfade, cover breathing, marquee, title slide, skeleton rows, floating mini player with fade scrim, lyrics reflow... none tried on the N8.
- Add a **Reduce animation / Lite mode** switch now (it is D6 in the plan) and default it **on** until a hardware run says otherwise. Lite mode: no backdrop crossfade, no marquee, no breathing, short fades only.
- Write `docs/PERFORMANCE.md`: budget (cold start, time to first Now Playing, max images per screen, one full-screen image at most, nothing animating while hidden, no per-frame JS), and a **kill list** of effects to remove if the frame meter says <20 fps.
- Re-check `Image.sourceSize`, `cache`, `smooth`, `clip` in `MediaRow.qml`, `MediaTile.qml`, `Cover.qml`, `HeroHeader.qml`, `MiniPlayer.qml` (Nokia QML Performance page).
- Do not start D2 (page slide), D4 (conveyor motion) or E2 (word-by-word `Flow`) before the owner's frame numbers exist.

### 4.5 Spotify API and relay resilience
- **Messages:** `429` with `Retry-After`, `429 QUOTA_EXCEEDED` (July 2026 body), `403` Premium required, `401` token revoked, search limit message ("Spotify shows at most 10 results per type now"). Each maps to one plain sentence on the phone.
- **Cache:** relay-side cache of library lists and playlists with ETag/`snapshot_id` where possible, to cut calls (quota is per account now); phone-side last-known library snapshot (SQLite `LocalStorage`) so the app opens offline with "last updated" text.
- **Health:** `/health` (or `/v1/diag`; `diag.py` exists) reports `librespot` version, `ffmpeg`, API quota hints, last 429 time, Python version, free disk for the audio cache (1 GB limit set in `librespot.py`).
- **librespot canary:** a relay self-test that starts the player, requests a known track, checks for audio bytes within N seconds, and reports `librespot: broken` on failure; document the "pin version and update" procedure (R2) in `relay/deploy/README.md`.
- **Preview fallback** (SpotWear idea): when librespot returns an audio-key or availability error for a track, offer the 30 s preview if the API still returns one, else skip with a message instead of silence.

### 4.6 Audio robustness
- Measure and expose: buffer fill, underruns per hour, reconnect count, current format and bitrate (phone `nowplaying.cpp` / relay `audio.py`).
- Adaptive format: Phone test already compares formats; add a **Streaming quality** setting: Auto (PCM on LAN, MP3 160 on public relay), High, Low (AAC 64 or 96), with a one-line data-use estimate. Verify AAC 64 kbit/s with ffmpeg HE-AAC support before offering it.
- `LEAD` (2.0 s) and `CLIENT_MAX_BEHIND` (8 s) in `audio.py` are constants; make them settings with safe ranges for WLAN vs 3G and record what the N8 needed.
- Make skip/seek epoch changes visible in the test page (time between tap and first audio) because that is how the app will feel.
- Interruptions: call, alarm, headset unplug, Bluetooth disconnect: pause and resume correctly; rows in `docs/HARDWARE.md`.
- Seek rule from likidu: no QML `Audio.position` writes; seek in C++ (audit `LocalPlayer.qml`, `Mp3Player.qml`).

### 4.7 Trust, pairing and public hosting (X3)
- `relaynet.cpp:122` pins by SHA-1 and accepts the cert only if the pinned digest matches; pairing shows a code and fingerprint. Add: SHA-256 using mbedtls or `QCryptographicHash` replacement (Discord's `racrypto.c` has `ra_sha256`; the Symspot shell does not vendor mbedtls, so decide whether to add it or compute the digest in the relay and show both), "Relay certificate" row in Settings with fingerprint and **Forget**, and a clear message if the cert changes.
- Public setup site (real certificate on nginx): document that the phone must send SNI; test row.
- Pairing code and relay URL rules: keep the code short-lived and one-use; rate-limit wrong codes (audit `pairing.py`).

### 4.8 Code health (X9)
- Split with tests first: `NowPlayingPage.qml` → components (`CoverStage`, `TransportRow`, `LyricsPane`, `SleepAndQueueBar`); `Store.qml` → state in `js/` + thin QML; `locallibrary.cpp` → scanner, model, queue.
- Add Node tests for `Store.qml`'s pure logic once extracted; C++ shell tests (`phone/tests`): confirm they build in CI with Qt and are run; if not, make a workflow or document why not.
- Ruff must stay clean (UP/SIM/RUF), one commit per item, `NOTICE.md` kept current.

### 4.9 Notifications and "part of the phone"
- Keep widget, popup, AVRCP text. Spike a **Pigler** now-playing entry in the notification shade (GPL-3.0, allowed). Risks: capability `All -Tcb` (hacked phone / developer certificate) and a reported freeze bug: ship behind a setting and a warning, off by default.
- Lock-screen/car: verify AVRCP 1.3 text, track duration and playback state (hardware rows).

## 5. UX specification deltas
- Keep Belle frame rules (native status bar, toolbar with Back left and Options right, `ContextMenu`, `ListItem`).
- **Lite mode** (4.4) and **Theme**: follow `platformStyle` where possible; keep the dark default; add font size. Consider a "high contrast" for daylight (the N8's AMOLED is hard to read in sun).
- **Streaming quality** and **Sleep timer** discoverable from Now Playing's menu.
- **Offline/empty states** for every list ("Can't reach relay: showing what was saved at 14:02").
- **Error catalogue** (4.5) with one action button per error.
- **Podcast UI** (S6): show page, episode rows with progress bar and "resumed at 12:03".
- Accessibility: 48 px targets, text at least 15 px, no hover-only states.

## 6. Protocol additions (phone ⇄ relay, `/v1`)
Extend the existing API; document in PLAN.md or a new `docs/PROTOCOL.md` (there is none: create it as part of S0).
- `GET /v1/diag` additions (versions, quota hints, canary result), `GET /v1/library/snapshot?since=` (cache), `GET /v1/shows`, `GET /v1/show?id`, `GET /v1/episode?id`, `POST /v1/radio {seed}` or autoplay flag, `GET/POST /v1/quality` (format, lead, max behind), `GET /v1/scrobble/status`, `POST /v1/preview-fallback` (or part of player state), `POST /v1/device/volume`.
- Player state adds: `format`, `bitrate`, `underruns`, `buffer_ms`, `degraded` reason.
Each addition: relay route + test + QML consumer + hardware row.

## 7. Phase plan (each milestone ends with tests green, boxes ticked honestly, docs updated, a commit)

| # | Milestone | Work | Exit criteria |
|---|---|---|---|
| S0 | Baseline | Branch; run relay pytest, `qmlcheck.py`, `tools/qml4check`, Node tests; record counts; write `docs/HARDWARE.md` and `docs/PROTOCOL.md`; list every `[~]` item. | Counts in README; table exists; no row marked pass. |
| S1 | Harness | 4.3 (+ `--demo` upstream if missing), CI workflow, screenshots of every screen. | `run.py --scenario all` green; screenshots listed. |
| S2 | **N8 gate** (owner) | Agent prepares `TESTING.md` additions (SNI, TLS, formats, interruptions, frame meter, battery) and the results template; **stops and asks the owner to run it**. Work that does not depend on it may continue (S3-S5), but no motion/new UI. | Owner's results in `docs/HARDWARE.md`; failing rows become issues in the next milestone. |
| S3 | Audio robustness | 4.6: metrics, quality setting, interruption handling review, seek rule audit. | Relay tests for format switch and epoch; Node tests; hardware rows added. |
| S4 | Lite mode and performance doc | 4.4. | Switch works in harness; `PERFORMANCE.md` written; default on. |
| S5 | API resilience | 4.5: error catalogue, cache, snapshot, health, canary, preview fallback. | Fake-Spotify tests for 429/QUOTA_EXCEEDED/403; offline harness scenario. |
| S6 | Podcasts, radio, device volume; S6b spike: go-librespot | Audit podcast support, finish shows/episodes with resume; autoplay/radio; per-device volume (`U5`). **Spike**: run go-librespot (verify `pipe` backend) beside librespot; compare crossfade, normalisation, queue control, REST/WS; write `docs/go-librespot-spike.md`. | Tests; spike report with a recommendation; **do not switch backends without the owner's yes**. |
| S7 | Lyrics round two | E1 (word timing from TTML sources, off by default, config switch `SYMSPOT_WORD_LYRICS`), E3, E4 settings, then E2/E5 only after frame numbers. | Fixture-based tests; sources clearly labelled unofficial. |
| S8 | Scrobbling and shade | C4 Last.fm/ListenBrainz on the relay (tokens on relay only, scrobble after half the song or 4 minutes); Pigler spike. | Fake-service tests; spike notes. |
| S9 | Health and polish | 4.7 SHA-256 + forget, 4.8 splits, light theme/font size, docs, README status table. | Files shorter; all tests; honest status table. |

## 8. Verification (what the executing agent must run and report)

1. Relay: `cd apps/spotify/relay && uv run --python 3.13 --extra dev pytest`; `uvx ruff check`.
2. Phone JS: `python3 phone/tools/qmlcheck.py phone/qml`; the Node tests in `phone/tools/test_*.js` and `phone/tests/*.cjs`; `tools/qml4check/run.sh`.
3. Harness: `python tools/uiharness/run.py --scenario all`.
4. C++ shell tests (`phone/tests/phone_shell_tests.pro`): run if Qt is available; otherwise state "not run" and why.
5. Relay manual: run with `--demo`, `curl` each new route, long-poll state while sending commands.
6. CI `.sis` build: suggest `spotify-build-sis.yml` for the branch; do not run it unasked.
7. Real Spotify (owner): sign in, library and search compare, a Premium device list, quota messages if reachable, 1 hour relay uptime, librespot restart.
8. Hardware (owner): `docs/HARDWARE.md`.

The final report lists: milestones done, test counts before/after, screenshots, `[~]` items still unverified, what needs the N8, license notes for each reference that influenced code, `NOTICE.md` changes, decisions needed.

## 9. Hardware checklist additions (owner only)
Everything in section 4.1, plus: sleep timer fade at the end of a song, lyrics offset control, queue jump while lyrics are open, Replay page opening time, local library scan of 2000 files (time, memory), widget update on song change, popup tap restores the right page, relay on a public server with two vhosts (SNI), AAC 64/96 and MP3 160 for 10+ minutes, battery per hour screen off.

## 10. Open decisions for the owner (defaults in brackets)
- Lite mode default [on until the owner's frame numbers say otherwise].
- Word-timed lyrics sources (unofficial Apple-style mirrors) [off; code present behind a config switch].
- Replace librespot with go-librespot [no; spike and report only].
- Add Pigler shade notification (needs `All -Tcb` capability) [off; spike only].
- Streaming quality default on a public relay [MP3 160].
- Scrobbling service [ListenBrainz first; Last.fm second].
- Audiobooks [not supported].

## 11. Risks
- **Hardware unknowns decide the plan.** If the N8 cannot play MP3/AAC from the proxy for long, the product has no audio path off the LAN.
- Spotify API terms change often (three changelogs in 2026); one relay module, canary, error catalogue.
- librespot or Spotify servers break playback with no warning; canary and pin procedure.
- Motion budget: the BitChord ports may be too heavy; lite mode and the frame meter are the safety net.
- Unofficial lyric mirrors may disappear or be legally grey; keep them off by default and isolated.
- GPL obligations when copying from Jukeberry, spotify-qt, go-librespot: keep notices in `NOTICE.md`.
- SNI/TLS on shared hosting (section 0.5); Pigler capability requirement and freeze risk.

## 12. Definition of done
- Milestones S0-S9 complete with tests or clearly marked unfinished (with a list of what remains); S2 results recorded by the owner or listed as pending.
- Harness in CI, Qt 4 check green, relay tests green, ruff clean.
- `docs/HARDWARE.md`, `docs/PROTOCOL.md`, `docs/PERFORMANCE.md` exist; README status table distinguishes compile-checked / rendered / **not verified on N8**.
- BITCHORD_PLAN boxes honest; NOTICE.md lists every new port.
- No secrets in git; no push, merge or deploy.

## 13. Reading appendix (before writing code)
1. `apps/spotify/CLAUDE.md`, `PLAN.md`, `HANDOFF_PLAN.md` (section 6: traps), `BITCHORD_PLAN.md`, `NOTICE.md`, `phone/TESTING.md`, `phone/TESTING_BACK.md`.
2. `relay/symspot_relay/audio.py`, `librespot.py`, `api.py`, `webapi.py`, `tls.py`, `commands.py`; `phone/shell/src/pcmplayer.cpp`, `streamproxy.cpp`, `relaynet.cpp`, `nowplaying.cpp`.
3. `phone/qml/pages/NowPlayingPage.qml`, `components/Store.qml`, `components/Mp3Player.qml`, `components/LocalPlayer.qml`.
4. Spotify changelogs (Feb, July 2026); go-librespot README and API docs; Jukeberry README and gateway source; spotify-qt `src/`.
5. likidu `DEVICE_NOTES.md`; Nokia "QML Performance" (Qt 4.7).

## 14. Ideas parking lot
- Cover-colour accent for the whole app from the palette endpoint on every page (cheap, relay-computed).
- "Sleep timer ends with the album" and "fade-out last 30 s" polish.
- Spotify Connect "transfer back to the phone" shortcut in the mini player.
- Export Replay as an image through the relay.
- Bluetooth-headset button remapping (long press = like).
- A tiny "now playing" mode that blanks the screen and shows large time + song for a bedside N8.
