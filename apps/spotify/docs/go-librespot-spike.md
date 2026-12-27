# go-librespot beside librespot (S6b spike)

**Status: comparison only. Nothing was switched, and go-librespot was not run.** The relay host and this Mac
have no go-librespot (Homebrew offers 0.10.8), and running it needs a Spotify Premium sign-in, which an agent
does not have. Everything about go-librespot below comes from its repository on 2026-12-11 (README,
`API.md`, `api-spec.yml` at master, last commit 2026-12-07). Every row says where its claim comes from.
Nothing here is verified on the N8.

## What Symspot needs from the player

The relay runs one Connect device per account and turns its PCM into the phone's stream (`audio.py`). From
the player it needs: (1) raw PCM on a pipe; (2) signing in with the token from the relay's own Spotify
sign-in; (3) events for track changes, play/pause and errors; (4) a bounded disk cache; (5) no discovery on
the LAN (one device per account, named by the relay).

## Comparison

| | librespot 0.8.0 (today) | go-librespot (master) | Source for go-librespot |
|---|---|---|---|
| Licence | MIT | GPL-3.0 (same as Symspot) | repo |
| Raw PCM out | `--backend pipe` to stdout, `--format S16` (checked, `--help`) | `audio_backend: pipe`, `audio_output_pipe` (a FIFO path), `s16le`/`s32le`/`f32le`; `audio_output_pipe_wait_for_reader` | README |
| Sign-in with an existing token | relay passes credentials it made from the sign-in (`librespot.py`) | "Spotify access token" login flow listed; also interactive OAuth and device code (`GET /auth/code`) | README (token flow not read in detail) |
| Events | `--onevent` runs a program per event; errors only in the log (we parse "is not available", S5) | WebSocket `/events`: `metadata`, `playing`, `paused`, `seek`, `volume`, `queue`, and `playback_error` with `stage`, `kind` (`restricted`, `rate_limited`, …) and `unplayable` | `API.md` |
| Control | none: the relay controls through the Web API | REST `/player/*` (play, seek, volume, next, `add_to_queue`, `output`), `/connect/transfer` | `api-spec.yml` |
| Queue remove / reorder | no (Web API can't either) | **no** in upstream: only `GET /player/queue` and `POST /player/add_to_queue` | `api-spec.yml` routes |
| Gapless | on by default, `--disable-gapless` (checked) | not stated | — |
| Crossfade | no | `crossfade_duration` (ms); whether it reaches the pipe backend is **not verified** | README |
| Normalisation | `--enable-volume-normalisation`, `--normalisation-*` (checked) | on by default, −14 LUFS, `normalisation_pregain`, album gain | README |
| Autoplay | `--autoplay on\|off` (checked; relay passes it since S6) | `disable_autoplay` | README |
| Podcast resume | through the Web API (`resume_point`, S6) | "episodes pick up where you left off, and progress syncs back" | README |
| Library and search | relay uses the Web API (quota per account since 2026) | `/library/*`, `/context/tracks`, `/search/*` through Spotify's **internal** API with the session token, "not the rate-limited public Web API"; search is **experimental** (persisted query hashes break when Spotify rebuilds them) | README |
| Disk cache | `--cache`, `--cache-size-limit` | `cache.enabled`, `size_limit` (LRU), encrypted files | README |
| Bitrate | 320 | 96 / 160 / 320 (`bitrate`) | README |
| Firewalls | — | `prefer_firewall_friendly_ports`, `accesspoint_ports` | README |
| Runtime | Rust binary, ~one process per account | single Go binary; needs `libogg`, `libvorbis`, `flac`, `mpg123` at build | README |

## What switching would cost

- `librespot.py` (about 450 lines) and its tests would get a second implementation: write a `config.yml`
  per account instead of flags, read PCM from a FIFO instead of stdout (and handle the FIFO opening before
  `audio.py` reads), and take events from a WebSocket instead of the `--onevent` hook.
- The sign-in hand-over (S0/S1 flows in `setup.py`) has to be redone and tested against go-librespot's
  token flow.
- The deploy instructions, the librespot pin procedure and the canary (S5) would gain a second binary.
- Using the internal library and search API would cut Web API quota use, but it is the kind of
  unofficial path that breaks without notice. Symspot's rule is that Spotify specifics stay in one relay
  module; this would add a second one.

## What it would bring

- Structured `playback_error` events instead of matching log text (S5 had to parse "is not available").
- Crossfade and podcast progress sync on the player itself.
- A local REST API: transport commands without a Web API call each, so fewer 429s and quicker taps.

## Recommendation

Keep librespot as the player. Do not switch backends without the owner's yes (plan S6). If the owner wants to try:
1. Install go-librespot on the relay host only, beside librespot, behind a relay setting
   (`SYMSPOT_PLAYER=go-librespot`, default `librespot`), for one account.
2. Check, in this order: the PCM arrives on the FIFO with `s16le` at 44.1 kHz; the access-token sign-in works
   with the relay's token; `playback_error` fires for an unplayable song; crossfade is audible on the pipe.
3. Keep the library and search on the Web API. Use the internal API only for transport commands.

**Decision point for the owner:** try go-librespot as a second backend (steps above), or leave it.
Default: leave it.
