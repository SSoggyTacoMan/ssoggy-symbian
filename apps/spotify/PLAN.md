# Symspot: Spotify for the Nokia N8 — build plan

A Spotify client for a Nokia N8 on **Reborn CFW** (Belle-based), working like
[Spotifast](https://github.com/crmne/spotifast): you sign in with **your own Spotify account** and
**hear Spotify live on the phone** through librespot. The UI uses the **Symbian Belle design language**.
The phone app is built by **GitHub Actions on Windows runners** in a **public repo**.

The phone can't run librespot (Rust, modern TLS, Ogg Vorbis decoding), so a small **relay** does that
work and the phone is the remote and the speaker.

Status (2026-12-04): M0–M3 built together, ahead of the first phone test. The relay
(sign-in, Web API, librespot, PCM/MP3 stream, pairing, discovery) has 58 passing tests; the
phone app (C++ shell plus the full Belle QML UI) builds into a signed `.sis` on CI. Nothing
has run on a real N8 yet: the first full phone test decides D4 (PCM vs MP3) and what M4 fixes.
The M1 local-file player plays the phone's own MP3s (Library → On this phone): a C++ scan of
E:, F: and C:\Data with ID3 tags and covers, played through Qt Mobility's `Audio`. It uses
its own scan rather than `DocumentGallery`, and isn't tested on the phone yet.
The first phone test is scripted in [phone/TESTING.md](phone/TESTING.md), with a Phone test page in
the app and a test tone on the relay, so it doesn't depend on Spotify.

---

## 0. Decisions so far, and why

| # | Decision | Why |
|---|----------|-----|
| D1 | **Premium: yes.** The full scope (M0–M3) is on. | Spotify's Feb 2026 rules require Premium on the account that owns the developer app, and playback control returns `403 PREMIUM_REQUIRED` without it ([Spotify blog](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security)). Spotifast states the same: "Playback needs Spotify Premium". |
| D2 | **Works like Spotifast:** your own Spotify app (Client ID), a browser sign-in for library access, then a separate playback sign-in for librespot. The relay appears in Spotify as a Connect device named **"N8"**. | This is exactly Spotifast's model ([README, "Start listening"](https://github.com/crmne/spotifast#start-listening)): Client ID + redirect `http://127.0.0.1:8989/login`, then "Set up playback here", then the computer appears as a Connect device. We copy the flow and run it on the relay, with the phone as the screen and speaker. Picking "N8" plays on the phone; picking any other device makes the phone a remote. |
| D3 | **Phone audio is a live stream with "epochs".** | librespot plays in real time into a pipe, so there's no track file to seek in. Skip and seek go through Spotify; the relay bumps an *epoch*, and the phone drops its roughly 1.5 s buffer, so a skip is heard within about 2 s. |
| D4 | **The audio format comes from an M0 bake-off: PCM, MP3 or AAC.** | There's a reported Belle bug where MP3 streamed over HTTP cuts out at about 2:15 ([QTMOBILITY-2052](https://bugreports-test.qt.io/browse/QTMOBILITY-2052)). Raw PCM through `QAudioOutput` (1.4 Mbit/s on WLAN) gives full control of the buffer. MP3 or AAC is needed if the phone ever streams over mobile data (D8). |
| D5 | **App = thin C++ shell + QML UI.** While developing, the shell loads the QML from the relay over HTTP. | Volume keys, audio, the library and the widget need C++, but C++ rebuilds go through CI and take minutes. QML hot-reloads from the Mac in seconds. Release builds bundle the QML. |
| D6 | **Builds: public GitHub repo, GitHub Actions on a `windows-2025` runner.** Fallback: Phorepoc PDK on Linux (section 2). | Your call, and a good one: the Nokia Qt SDK is a Windows toolchain, and running it on its home OS avoids Wine and Linux-port surprises. Public repo = free minutes. |
| D7 | **Belle design language**, with Spotify green as the accent only. | It should feel like a first-party Belle app: Qt Quick Components for Symbian, the Belle toolbar and Options menu, Belle list styles and the system theme. Spotify's brand shows in the album art, the accent colour and the Now Playing screen, not in a web-style dark clone. |
| D8 | **Reborn CFW: the relay stays on the LAN for now. If the phone's TLS works (spike S6), it moves to a cloud server over HTTPS.** | Reborn ships updated HTTPS certificates, but TLS 1.2 support isn't confirmed. It may come from the separate nnproject "System SSL patch". If Qt apps on the phone can do TLS 1.2, the relay can run on a cloud VM behind HTTPS with a login token, and Symspot works away from home over mobile data. Until that's proven, the phone talks to the relay only on your home WLAN. Plain HTTP over the internet would expose control of your Spotify account. |
| D9 | **Phone ↔ relay "live sync" uses long-poll, not WebSockets.** | Qt Quick 1.1 has `XMLHttpRequest` but no WebSocket. `GET /v1/state?since=<rev>` held up to 25 s gives near-instant updates and resumes cleanly after a WLAN drop. |
| D10 | **Phase 1 (local MP3 player) stays in the plan, but shrinks.** | It builds the whole UI layer before Spotify is involved, and the phone stays useful with the relay off. It reuses the phone's own media index (`DocumentGallery`). |

---

## 1. Architecture

```mermaid
flowchart LR
  subgraph Phone["N8 · Reborn CFW (Belle)"]
    QML["QML UI\nQt Quick Components (Belle)"]
    Shell["C++ shell\naudio · volume keys\nlibrary · image cache"]
    QML <--> Shell
  end
  subgraph Relay["Relay (Python, aiohttp)"]
    API["HTTP API :8800\nJSON · long-poll · covers"]
    WAPI["Web API client\nyour Client ID · tokens"]
    LS["librespot\nConnect device 'N8'"]
    AUD["audio out\nPCM / MP3 · epochs"]
    LS -- "pipe s16le 44.1k" --> AUD
    LS -- "--onevent" --> API
    API --- WAPI
    API --- AUD
  end
  Phone -- "HTTP on home WLAN\n(HTTPS later, S6)" --> API
  WAPI -- TLS --> Spotify[(Spotify)]
  LS -- TLS --> Spotify
  Setup["Setup page in a browser\non the relay host"] -.-> API
```

### Where the relay runs
- **M0–M3: the Mac, on your home LAN.** Homebrew has `librespot` (0.8.0) and you already have ffmpeg.
- **Later, only if S6 passes:** a small always-on cloud VM (an arm64 box with Docker is plenty), behind Caddy with a real HTTPS certificate and a per-phone token. librespot has arm64 builds and uses little CPU; the PCM/MP3 encode adds a little.
- **Not** on shared hosting or 1 GB micro VMs.

### Relay: setup, copied from Spotifast
1. Open `http://127.0.0.1:8800/setup` in a browser **on the relay host**. Spotify only accepts `127.0.0.1` loopback or HTTPS redirect URIs ([docs](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri)).
2. The page walks you through **Create app** in the Spotify developer dashboard: redirect URI `http://127.0.0.1:8800/login`, Web API ticked. You paste the Client ID.
3. **Sign in with Spotify** (Authorization Code + PKCE). The refresh token is stored with mode 0600 in `~/.config/symspot/`.
4. **Set up playback**: a separate approval that signs librespot in through its OAuth flow, with credentials cached by librespot. Spotifast also keeps library access and playback as separate approvals.
5. Done: the "N8" device shows up in every Spotify app.

The phone shows a "Set up Symspot on your computer" screen with these steps until the relay reports that it is ready.

### Relay: runtime
- `librespot -n "N8" -b 320 --backend pipe --onevent hooks/event.py --initial-volume 100`, supervised and restarted on crash. Check the exact flags against `librespot -h` for 0.8.0.
- **State hub:** a single `PlayerState` with a revision counter. Inputs: librespot events, plus polling `GET /me/player` (1 s while playing, 10 s while idle). Spotifast does the same: push updates first, polling as the fallback.
- **Audio out:** PCM is fanned out directly; MP3/AAC goes through `ffmpeg`. On skip/seek it bumps the epoch, flushes the ring buffer and starts a new response.
- **Covers:** `/v1/img?u=…&s=200` → resized baseline JPEG, disk-cached.
- **Dev:** serves `phone/qml/` for hot reload.

### Phone ↔ relay API (v1, JSON)
```
GET  /v1/setup                       → {ready, steps_done}          (phone shows setup hints)
GET  /v1/state?since=<rev>           long-poll → {rev, track, pos_ms, at_ms, playing, device, volume, epoch}
POST /v1/cmd  {op: play|pause|next|prev|seek|volume|transfer|queue|shuffle|repeat, ...}
GET  /v1/home  /v1/playlists  /v1/playlist/<id>  /v1/album/<id>  /v1/artist/<id>
GET  /v1/liked  /v1/search?q=  /v1/devices  /v1/queue
GET  /v1/img?u=&s=200
GET  /v1/stream?fmt=pcm|mp3&epoch=   live audio when the "N8" device is active
GET  /v1/health
```

### Phone: C++ shell (Qt 4.7.4 or 4.8.x, whichever Reborn has; confirmed in M0)
- `AudioEngine`: `PcmStreamPlayer` (QAudioOutput + QNetworkReply + ring buffer), `MediaStreamPlayer` (QMediaPlayer), `LocalFilePlayer` (Phase 1). Exposes `position`, `state`, `buffering` and `epoch` to QML.
- `VolumeKeys`: RemCon (`CRemConCoreApiTarget`) maps the side keys to Symspot's volume while it's in the foreground. When "N8" is active that's the stream volume; otherwise it's the Spotify device volume.
- `Library`: `LocalLibrary` (`locallibrary.cpp`) walks the drives in a thread and reads ID3v1/v2 tags and covers itself, caching the result in `E:\Data\Symspot\library.dat`. (`DocumentGallery`, the phone's MdS index, was the first idea; a scan of our own avoids depending on its QML plugin.)
- `ImageCache`: async download, 200 px decode, LRU cache in `E:\Data\Symspot\covers\`.
- `Net`: pins the WLAN access point, reconnects quietly, and later handles the HTTPS/token logic for S6.

---

## 2. Build: GitHub Actions on Windows

**Repo:** public, on your GitHub account (name to confirm, e.g. `symspot`).

**Workflow `build-sis.yml` (runs on pushes touching `phone/shell/**`, and on tags `v*`):**
1. `runs-on: windows-2025`.
2. Restore the **toolchain cache** (`actions/cache`, key = hash of `phone/toolchain/manifest.json`). On a miss, download the archived installers listed in the manifest, check each one's SHA-256, and install silently to `C:\symbian`. That means the Nokia Qt SDK 1.2.1 Symbian parts (the Symbian^3 Qt 4.7.x/4.8 target, GCCE 4.4.1, `makesis`/`signsis`) plus Perl if the SDK needs it. Then save the cache.
3. `subst S: C:\symbian`, `EPOCROOT=\`. Symbian tools need the SDK and the project on the same drive and paths without spaces.
4. `qmake -spec symbian-sbsv2` (or `symbian-abld`), then `make release-gcce`, then `make sis`. Self-signed, with an unprotected UID `0xE…` (Reborn removes signing restrictions).
5. Upload the `.sis` as an artifact. On a tag, attach it to a GitHub Release.
6. A second Linux job runs the relay's `pytest`.

**On the Mac:** `tools/fetch-sis.sh` (wraps `gh run download`) gets the latest `.sis`; you copy it to the phone.

**The licence catch:** a public repo must not contain the Nokia SDK. The manifest only lists *where* to download each archive (Internet Archive mirrors, community re-uploads) and its checksum, and the runner fetches them at build time. The Actions cache is private to the repo. Each source URL and its licence status go in `phone/toolchain/SOURCES.md`.

**S2 result (2026-12-04):** the archived SDK (`Belle_SDK_for_QtSDK_v1.2.1_SymbianSR1Qt474.7z`, 84 MB) plus `Gcce4.6.3.zip` from the Internet Archive are enough, without the 1.9 GB Qt SDK installer. A leftover 2014 Raptor log inside the SDK gave the exact compile, link and `elf2e32` flags, so `phone/tools/symbuild.py` replaces Raptor. The original spike notes follow.

**Spike S2 (first thing in M0):** get a hello-world `.sis` from the Windows runner. Unknowns: whether the old 32-bit installers run silently on Windows Server 2025, and whether the downloads still exist. Debugging uses a `workflow_dispatch` run with a tmate/RDP debug step. **Fallback:** [Phorepoc PDK](https://github.com/Phorepoc/pdk), an actively maintained (Dec 2026) Linux/Docker toolchain (`phe image sis`) that says it works with stock Nokia Symbian phones and lets you distribute what you build under any licence. It would run on an `ubuntu-latest` runner. Its PhoneLab tool can also install straight to the phone over USB. If S2 stalls for more than a couple of days, switch to the PDK.

**Bonus for UI work:** the [EKA2L1](https://github.com/EKA2L1/EKA2L1) Symbian emulator might run the app on the Mac for quick UI checks (Symbian^3/Belle support is partial; unverified).

---

## 3. Milestones

Each one ends with an installable `.sis` from CI.

### M0: de-risk (about 1 week)
- [ ] Phone facts: `*#0000#` model, Reborn version, Qt version (from the shell's About screen), and whether nnproject's SSL patch is installed.
- [x] **S2 (CI half, done 2026-12-04):** the Windows Actions workflow builds a hello-world `.sis` in about 40 s: archive.org toolchain + `phone/tools/symbuild.py`, no Raptor or Perl. SIS v9 structure verified. Signed with Symspot's own self-signed certificate (DSA-1024/SHA-1 like Qt's, valid 2010–2049; key in the `SYMSPOT_SIGN_KEY` secret). **Still to do:** install it on the phone.
- [ ] The shell loads `main.qml` from the relay on the Mac and hot-reloads.
- [ ] Relay skeleton: `/v1/health`, static QML, `/v1/img`, `pytest` in CI.
- [ ] **S1 audio bake-off:** a 30-minute test stream as PCM, MP3 128k and AAC 96k. Measure: survives 30 minutes (the 2:15 bug), skip latency with an epoch flush, battery and CPU use. Pick a default.
- [ ] **S3:** volume keys through RemCon.
- [ ] **S6:** QML `XMLHttpRequest` to `https://` hosts on the relay (TLS 1.2 + ECDHE/AES-GCM, then a TLS 1.2 + RSA/AES-CBC fallback). Record which cipher suites work. This decides D8.

### M1: Phase 1, local player + the Belle UI shell (about 2 weeks)
- The Belle app frame: `PageStackWindow`, StatusBar, ToolBar with Back and Options, page transitions.
- Library (Albums grid / Artists / Songs / `.m3u`), Search, Album page, Now Playing, Queue, mini-player.
- Background library index, empty-card state, resume after a restart.

### M2: Spotify account + remote control (about 2 weeks)
- Relay setup flow (section 1), Web API client, state hub, long-poll.
- Phone: Home (recently played, your playlists), Library (Playlists, Liked Songs, Albums, Artists), Search, Album/Playlist/Artist pages, device picker, volume.
- Optimistic play/pause, "Reconnecting…" pill on WLAN drops, "no devices" hint.
- **Pairing token:** once the relay can control playback, every phone request carries a token. The phone gets it by showing a 4-digit code that you confirm on the relay's setup page. `/setup` only answers on `127.0.0.1`. (From the 2026-12-04 security review: the relay is otherwise unauthenticated on the LAN.)
- Cover cache gets an LRU size cap (about 200 MB).

### M3: live playback on the phone (about 1–2 weeks)
- librespot as "N8", the audio pipeline and epochs.
- Picking "N8" in the device picker, or starting playback from Symspot with no active device, makes the phone open `/v1/stream`.
- The scrubber shows a buffering state, skip and seek work, and the phone recovers if the stream drops.
- **Done when:** 30 minutes of listening with skips and seeks, and no dropouts other than ones you cause by walking out of WLAN range.

### M4: polish and stretch
- ~~Belle home-screen widget (HS Widget Publisher API).~~ Built, with background song popups and Bluetooth AVRCP 1.3 song info (`phone/shell/src/nowplaying.cpp`). Untested on the phone: S5 decides.
- If S6 passed: cloud relay on a VM + HTTPS + token, so Symspot works on mobile data (MP3/AAC audio).
- Lyrics (Spotify lyrics through the relay, LRCLIB fallback, like Spotifast).

---

## 4. Belle design language: how Symspot should look and feel

The model is a Nokia first-party Belle app (the Belle Music player, Social, Nokia Store) that happens to play Spotify.

**Structure**
- `PageStackWindow` from **Qt Quick Components for Symbian 1.1** (`import com.nokia.symbian 1.1`). The system StatusBar stays visible.
- Belle **ToolBar** at the bottom of every page: Back on the left (`toolbar-back`), page actions in the middle, **Options** on the right (`toolbar-menu`), which opens a Belle `Menu`.
- Top-level navigation is a Belle `TabBar` inside the ToolBar: **Home · Search · Library**. Now Playing is reached from the mini-player.
- Long-press on a row opens a Belle `ContextMenu` (Play next, Add to queue, Go to album, Go to artist).
- Pickers (devices, sort order) use `SelectionDialog`; confirmations use `QueryDialog`.

**Lists and grids**
- Rows are Belle `ListItem`s with `ListItemText` (title `Title` role, subtitle `SubTitle` role), with album art in a fixed 64 px square on the left. Section headers are `ListHeading`.
- The Albums view is a `GridView` of 3 columns × 112 px art with a one-line title, as in Belle Photos and Music.
- Scroll indicators and pull-down-to-refresh use the Belle components' own behaviour.

**Visual style**
- Colours come from `platformStyle` and follow the system theme (Belle dark by default on Reborn). No hard-coded backgrounds.
- **Accent `#1DB954` (Spotify green)** is used only for the progress bar, the play button highlight, the active-device indicator and the current track in lists.
- Text uses the system font (Nokia Pure on Belle) at `platformStyle` sizes.
- Icons come from the Belle theme toolbar set where one exists (play, pause, next, previous, search, menu, back), plus our own SVG→PNG set in the same flat Belle style for shuffle, repeat, device and queue.
- Spacing uses `platformStyle.paddingLarge/Medium`. Touch targets are at least 48 px. The ToolBar height is the Belle default.

**Now Playing (the heart of the app)**
- Big art (320 px) under the status bar, then title and artist, then a Belle `Slider`-style scrubber in green, then a large transport row. The ToolBar holds Back, queue, device and Options.
- Gestures: swipe the art left/right to skip; tap the art to show or hide the lyrics/details overlay; drag the scrubber to seek (applied on release).
- Opening from the mini-player: the art grows from the mini-player thumbnail to the hero spot (about 250 ms, `Easing.OutCubic`) while the page cross-fades in. Back reverses the same path. Other transitions use the standard Belle page transition, so it feels native.
- The progress bar runs one `NumberAnimation` from the current position to the end of the track, restarted only on seek, pause or a new epoch. No per-tick JavaScript.
- Heritage touch: Spotify's 2009–2014 Symbian app had its own Now Playing layout. Pull screenshots in M1 for reference.

**Performance rules**
- `ListView`/`GridView` with fixed cell sizes and `cacheBuffer` of about one screen. Images use `asynchronous: true`, `sourceSize` 200, and `smooth: !view.moving`.
- Pages are fetched 50 items at a time, the RAM image cache is capped at about 12 MB, and the queue and position are saved on every change.
- The local audio clock is read at most at 2 Hz, and only while Now Playing is visible.

**States**
- Relay not found ("Start Symspot on your computer", with the relay address).
- Setup incomplete (the steps from section 1).
- No devices ("Open Spotify somewhere, or play on this phone").
- Premium missing (librespot refuses to authenticate).
- Empty library / empty search.
- WLAN drop mid-song: keep playing the buffer, show a "Reconnecting…" pill, and resume.

---

## 5. Spikes and risks

| ID | Question | Fallback |
|----|----------|----------|
| S1 | Which live audio format plays stably for 30+ minutes? | PCM via QAudioOutput; worst case, 30 s chunks saved to the card |
| S2 | Does the archived Nokia Qt SDK install and build on a Windows Actions runner? | Phorepoc PDK on `ubuntu-latest` |
| S3 | Can RemCon volume keys be captured from a Qt app? | On-screen volume only |
| S4 | Is `DocumentGallery` complete and fast? | TagLib scanner → SQLite |
| S5 | Does the HS Widget API work for a self-signed app? | No widget |
| S6 | Can Qt on Reborn do TLS 1.2 to our own HTTPS endpoint, and with which ciphers? | Relay stays LAN-only |
| R1 | Spotify changes developer-mode terms again | All Spotify specifics live in one relay module; the phone protocol is ours |
| R2 | librespot breaks after a Spotify server change | Pin the version and update when upstream fixes it; remote control (M2) keeps working |
| R3 | Phone RAM pressure kills the app | Memory caps; state is saved continuously and restored on launch |

---

## 6. Repo layout

```
symspot/                         (public)
  README.md  PLAN.md  LICENSE (GPL-3.0)
  .github/workflows/build-sis.yml   windows-2025 → .sis artifact / release
  .github/workflows/relay.yml       ubuntu → pytest
  relay/  symspot_relay/{app,setup,auth,webapi,state,librespot,audio,images}.py
          hooks/event.py  tests/
  phone/
    shell/       C++ Qt shell (.pro, src/, sis/ .pkg template)
    qml/         Belle UI: main.qml, pages/, components/, theme/
    toolchain/   manifest.json (URLs + SHA-256, no SDK files), install.ps1, SOURCES.md
  tools/         fetch-sis.sh, test-stream generator, bake-off scripts
```

`.gitignore` from day one: `token.json`, librespot's credential cache, `*.sis`, `*.sisx`, `phone/shell/build*/`, `.env`.
The Spotify Client ID is typed into the setup page, so the repo has none.

---

## 7. Legal / scope note (goes into README)

Library access and remote control use Spotify's official Web API, with your own developer app.
Playback on the phone uses librespot, an unofficial open-source implementation of Spotify Connect.
That's the same model as Spotifast and every librespot-based client, and the same gray zone.
For personal use with your own Premium account only. The relay doesn't redistribute audio, listens only on your LAN (or behind HTTPS + a token after S6), and isn't affiliated with Spotify.

---

## 8. Open items

1. ~~Premium~~: **yes** (2026-12-02).
2. ~~Build~~: **GitHub Actions, Windows runner, public repo** (2026-12-03). Repo name and account to confirm before it's created.
3. ~~Relay host~~: **the Mac on the LAN**; a cloud VM later if S6 passes.
4. **Phone:** N8 on **Reborn CFW** (corrected from Delight). Confirm with `*#0000#` and note the Reborn version and whether the SSL patch is installed.
5. **Library (before M1):** roughly how many tracks? Cover art embedded in the files or in `folder.jpg`?
