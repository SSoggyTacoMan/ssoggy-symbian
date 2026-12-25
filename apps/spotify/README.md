# Symspot

Spotify for the Nokia N8, in the Symbian Belle design language.

Symspot has two parts:

- **The phone app** (Qt/QML, Symbian Belle) for Nokia N8 phones on Reborn CFW. It browses your library and controls playback, and it can play Spotify live on the phone itself.
- **The relay** (Python), which runs on a computer on your home network. It talks to Spotify over modern TLS, which the phone can't, and runs [librespot](https://github.com/librespot-org/librespot) as a Spotify Connect device called "N8". It streams that audio to the phone over your WLAN.

Sign-in starts like [Spotifast](https://github.com/crmne/spotifast): you register your own Spotify app. Then you sign in **once**: that one sign-in gives Symspot your library and also signs in the player on the phone. Only if Spotify won't take it for the player does the setup page ask for one more approval.

**Status:** feature-complete for a first phone test, but **it has never run on an N8**, and on the owner's N8 it
currently opens and closes again by itself (see [docs/HARDWARE.md §0](docs/HARDWARE.md#0-launch)). See
[PLAN.md](PLAN.md) for the design and the status table below for what is checked how.

### Status table

Three words, never mixed: **compile-checked** (CI builds the `.sis`, `tools/qml4check` compiles the QML with Qt 4.8),
**rendered** (a UI harness screenshot, Qt 6 on a desktop), **verified on N8** (the owner, in
[docs/HARDWARE.md](docs/HARDWARE.md)). Nothing below is verified on N8.

| Area | State | Tests |
|---|---|---|
| Launch on the N8 | **broken on the owner's phone**; start-up guard and safe build added, not verified on N8 | guard cases in `phone/tests/tst_phone_shell.cpp` (CI workflow added, not run) |
| Relay (sign-in, Web API, librespot, stream, pairing) | tested against fakes | relay pytest |
| Phone UI | compile-checked; not verified on N8 | qmlcheck, qml4check, Node tests |
| Word-timed lyrics on the relay (off by default), duets, background vocals, choice of sources (E1, E3, E4) | relay tested against fake mirrors; rendered (UI harness `main-08b`, `11c`, `11d`); word-by-word lighting (E2) not built; not verified on N8 | `relay/tests/test_wordlyrics.py` |
| Scrobbling to ListenBrainz and Last.fm (C4) | relay tested against fakes; no real account tried | `relay/tests/test_scrobble.py` |
| Lyrics cards, top picks, playlist reorder, song menu tiles, Replay cards, welcome screens (F3, G3, G5, G6, U3, U7, U8) | relay tested; rendered (UI harness); not verified on N8 | `relay/tests/test_card.py`, `test_commands.py`, harness |
| Relay key pinned by SHA-256, old SHA-1 pins moved over, Forget relay key (S9) | shell SHA-256 checked against FIPS vectors (clang locally; Qt test not run); relay tested; not verified on N8 | `tst_phone_shell.cpp`, `relay/tests/test_tls.py`, HARDWARE F11–F12 |
| Large lyrics (S9) | rendered (UI harness `main-08b2`); not verified on N8 | qmlcheck |
| Splits: `MeshBackdrop`, `TransportRow`, `LocalMode`, `id3tags.cpp`, `libraryscanner.cpp` (S9) | QML rendered and compiled on Qt 4.8; C++ compiled on Qt 4.8 and shell tests 21/21 on Qt 5 (arm64 Linux, with a larger scanner stack: 64 kB is under that platform's minimum); no Symbian build yet | qmlcheck, qml4check, harness, `tst_phone_shell.cpp` |
| Podcasts with resume, autoplay, per-device volume (S6) | tested against fakes; podcast page and device sliders rendered (UI harness); not verified on N8 | `relay/tests/test_podcasts.py`, `test_util.js`, harness `main-05b-podcast` |
| Spotify errors, old copies, `/v1/status`, librespot canary (S5) | tested against fakes; offline screens rendered (UI harness); not verified on N8 | `relay/tests/test_resilience.py`, `test_snapshot.js`, `test_util.js`, harness `--scenario offline` |

### Milestones (docs/quality-plans/SPOTIFY-QUALITY-PLAN.md)

| Milestone | State | Still open |
|---|---|---|
| S0–S4 | done on the stacked branches `stack/spotify-1` … `-6` (PRs #33–#38) | launch on the N8 unverified |
| S5 API resilience | done | N8 rows F4–F7 |
| S6 podcasts, autoplay, device volume | done; go-librespot: comparison report only (`docs/go-librespot-spike.md`) | owner decision on a second backend; N8 rows F8–F10 |
| S7 word-timed lyrics | E1, E3, E4 done | E2 word lighting (waits for N8 frame numbers); N8 rows M24–M25 |
| S8 scrobbling | ListenBrainz and Last.fm done; Pigler spike notes only | a real account (M26); owner decision on Pigler |
| S9 health and polish | SHA-256 pin + Forget, pairing audit, splits, large lyrics | light theme: built on `stack/spotify-13-light-theme`, not ported (owner decision); N8 rows F11–F12 |

Baseline test counts (S0, 2026-12-10): relay pytest 260 passed; phone host tests (`pytest ../phone/tests`) 5;
Node tests 4 scripts + 19 `node --test` cases; qmlcheck 42 QML files OK; qml4check (CI, main) 0 compile errors;
C++ shell tests not run (no Qt on the Mac, and no CI job ran them before this branch).

## What it does

- **Home**: recently played, your playlists, top artists and saved albums.
- **Search** as you type: songs, artists, albums, playlists, with "See all" lists.
- **Library**: Liked Songs, saved albums, followed artists, your playlists.
- **Playlists**: hold a song → *Add to playlist…* (or make a new one); in your own playlists, *Remove from this playlist*.
- **Now Playing**: big cover (swipe it to skip), like, seek bar, shuffle, repeat, volume bar, and a menu for the song.
- **Queue**: what's next; tap a song to jump to it, hold it for its menu. (Spotify lets apps add to the queue, but not remove or reorder.)
- **Play anywhere** (Spotify Connect): on the phone itself (streamed from the relay), or control any other Spotify device.
- Volume keys and headset buttons work, a call or alarm pauses the music, and a mini player sits above the toolbar on every screen.
- **Part of the phone**, like Belle's own Music player: a home screen widget with the cover and song (hold the home screen → *Add content* → Symspot), a small popup with each new song while Symspot is in the background, and the song on car stereos and Bluetooth headsets that have a display (AVRCP 1.3). Back on the main screen while music plays keeps Symspot running in the background, as Back does in Music; *Options → Exit* closes it.

## Requirements

- Spotify **Premium**. Spotify requires it for the account that owns the developer app, and for any playback control.
- A Nokia N8 (Symbian Belle; developed on Reborn CFW).
- A computer on the same WLAN to run the relay (macOS or Linux), with [uv](https://docs.astral.sh/uv/), and `librespot` (`brew install librespot`) for playback on the phone. `ffmpeg` is only needed for the MP3 sound option.

## Getting started

**With a relay on a server** (the usual way): install the `.sis` (step 3 below) and open Symspot. It connects to its built-in relay by itself (`phone/qml/js/config.js`) and shows a link and a QR code. Open that on a computer or another phone and press **Continue**. The site then walks you through registering your own Spotify app (as in Spotifast) and **Sign in with Spotify**, which also sets up playback on the phone. Setting up the server is in [relay/deploy/README.md](relay/deploy/README.md).

**With a relay on your own computer** (home WLAN only):

1. **Start the relay** on your computer:

   ```sh
   cd relay
   uv run --python 3.13 python -m symspot_relay
   ```

   It prints its setup page and the address the phone will use, for example `https://192.168.1.20:8801`. The phone talks to it over HTTPS with the relay's own certificate, which it pins when you pair (compare the key the phone shows with the setup page). To run the relay on a server instead, see [relay/deploy/README.md](relay/deploy/README.md).

2. **Set it up** in a browser on the same computer: open <http://127.0.0.1:8800/setup> and follow the steps. You register your own Spotify app (redirect URI `http://127.0.0.1:8800/login`) and sign in with Spotify, which also signs in the phone player. (If Spotify refuses that, the page shows an *Approve playback* step: librespot opens its own Spotify sign-in once.)

3. **Install the app**: get the newest `.sis` with `tools/fetch-sis.sh` (needs the GitHub CLI), or download the `symspot-sis` artifact from the latest **build-sis** run on the Actions tab. Copy it to the phone and open it. The phone asks you to confirm an untrusted app once.

4. **Pair**: open Symspot on the phone. It finds the relay on your WLAN (or type the address). It shows a code such as `KQ7M-4HXT`; approve the same code on the setup page.

   On a server, the relay can have a **setup site** instead (`https://symspot.example.com`, behind nginx with a real certificate). Anyone with a Symspot phone types its code there, which makes their own account and pairs the phone; everything else is set up from any computer's browser, with no SSH tunnel. See [relay/deploy/README.md](relay/deploy/README.md).

That's it. To play on the phone, open **Menu → Devices** and choose *this phone*, or just start something when no other device is active.

The package is self-signed with Symspot's own certificate ([`phone/signing/symspot.cer`](phone/signing/symspot.cer), valid 2010–2049); Reborn CFW allows self-signed apps. Builds from pull requests made in forks can't see the signing key, so they're signed with Qt's old test certificate (expired 2019) instead: install those only for testing.

## Testing on the phone

The app has a **Phone test** page (Settings → Phone test) that checks HTTPS, plays a test tone in each sound format and counts dropouts, counts key presses, and sends the results to the relay. [phone/TESTING.md](phone/TESTING.md) walks through the first test; the results table the owner fills is [docs/HARDWARE.md](docs/HARDWARE.md).

## Development

```sh
cd relay && uv run --python 3.13 --extra dev pytest    # relay tests
python3 phone/tools/qmlcheck.py phone/qml              # QML/JS syntax check + remote-text PlainText guard (needs node)
```

Test counts (local run, 2026-12-25): relay **507 passed**, `qmlcheck.py` **54 QML files OK** (syntax + PlainText + ES3 + sourceSize + import + lite-mode guards), **39 `node --test`** cases plus the `phone/tools/test_*.js` scripts, 27 phone tool pytest, UI harness `--scenario all` clean. qml4check (Qt 4.8) 0 compile errors; shell tests 21/21 (see the S9 row).

**Lite mode:** Settings → Appearance → "Reduce animation" (default **on** until the owner's N8 frame numbers say otherwise) makes every store-bound animation instant and stops the skeleton pulse and title marquee; only short press feedback stays. The budget, the kill list for < 20 fps and the frame meter are in [docs/PERFORMANCE.md](docs/PERFORMANCE.md). The phone ↔ relay HTTP API is documented in [docs/PROTOCOL.md](docs/PROTOCOL.md).

**Faster UI changes:** in a debug/dev build, create `E:\Data\Symspot\dev.txt` on the phone containing the relay's address (`http://192.168.1.20:8800`). The app then loads its screens from `phone/qml` on your computer instead of the copy built into the `.sis`, so a QML change needs only a restart of the app, not a new build. Delete the file to go back. Release `.sis` builds compile this out (`NDEBUG` in `tools/symbuild.py`), so a shipped app never loads QML from the memory card — same hardening as Symbiscord.

Icons that Belle doesn't have (shuffle, repeat, heart, …) are drawn by `phone/tools/make_icons.py`.

## How the phone app is built

GitHub Actions builds the `.sis` on a Windows runner (`.github/workflows/spotify-build-sis.yml`). It downloads the archived Qt 4.7.4 Belle SDK and GCCE 4.6.3 from the Internet Archive, verifies their checksums, and runs `phone/tools/symbuild.py`, a small build driver that replaces Nokia's Raptor build system. See `phone/toolchain/SOURCES.md`.

## Legal

Symspot is an independent project. It is not affiliated with or endorsed by Spotify; Spotify is a trademark of Spotify AB.

Library access and remote control use Spotify's official Web API, through a developer app you register yourself. Playback on the phone uses librespot, an unofficial open-source implementation of the Spotify Connect protocol, the same approach as Spotifast and other librespot-based clients. Use it only with your own Premium account, for personal use. The relay doesn't store or redistribute audio, and it is meant to listen only on your home network.

This repository contains no Nokia or Symbian SDK files. The build downloads the toolchain from the sources listed in `phone/toolchain/`.

## License

GPL-3.0-only, see [LICENSE](LICENSE). Parts are ported from [BitChord](https://github.com/kushagrasinghx/BitChord); see [NOTICE.md](NOTICE.md).
