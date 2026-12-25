# Phone ⇄ relay protocol (`/v1`)

The phone never talks to Spotify. It talks to the relay over HTTP(S) with JSON; the relay keeps every
Spotify detail in `webapi.py`, `auth.py` and `commands.py` (PLAN.md risk R1). This file is the contract.
Changes are **additive**: new fields are optional, old phones ignore them, new phones must cope with a relay
that doesn't send them yet (check with `typeof` / `!== undefined` in QML).

Status words used below: *tested* = relay pytest covers it; *phone* = a QML consumer exists (compile-checked
only, **not verified on N8**).

## Transport and auth

- Plain HTTP on port 8800 (home WLAN) and HTTPS on 8801 with the relay's self-signed certificate. The phone pins
  the certificate's SHA-1 at pairing (`phone/shell/src/relaynet.cpp`); the setup page shows the same fingerprint.
- Every route under `/v1` except `health`, `pair`, `pair/<id>`, `pair/<id>/qr` and `diag` needs a paired phone:
  header `X-Symspot-Token: <token>` (or `?t=<token>` where a header can't be set, e.g. the MP3 stream through the
  phone's media player). Unknown or revoked token: `401 {"error": "unpaired", "message": "…"}`. (`diag` is the
  exception that proves it: unpaired requests are accepted there only from a LAN address, and are rate-limited.)
- The relay logs the route pattern only, never ids, tokens or query strings.

## Routes

| Route | What | Notes |
|---|---|---|
| `GET /v1/health` | `{ok, name, version, api, time_ms, paired, tls_port, tls}` | public; `tls` = protocol and cipher this connection negotiated (phone test S6) |
| `POST /v1/pair` `{name}` | starts pairing → `{id, code, link?, code_link?}` | public; code approved on the setup page |
| `GET /v1/pair/<id>` | `{state: pending|approved|denied|expired, token?}` | public |
| `GET /v1/pair/<id>/qr` | PNG of the code link | public |
| `POST /v1/browser-code` | code for signing in from another browser | paired token required |
| `GET /v1/state?since=<rev>&wait=<s≤30>` | long-poll; answers at once if `rev > since` or `since > rev` (relay restarted — resync), as soon as the revision changes, else after `wait` | see *State* |
| `POST /v1/cmd {op, …}` | playback and library commands | see *Commands* |
| `GET /v1/home`, `/v1/playlists?offset=`, `/v1/playlist/<id>?offset=`, `/v1/album/<id>`, `/v1/artist/<id>`, `/v1/liked?offset=`, `/v1/albums?offset=`, `/v1/artists?after=`, `/v1/history` | library pages, already shaped for the phone (`shapes.py`) | Spotify search shows at most 10 per type (Feb 2026 rule) |
| `GET /v1/search?q=&type=` | songs, artists, albums, playlists | |
| `GET /v1/devices`, `/v1/queue`, `/v1/saved?uris=` (≤ 40) | Connect devices, queue (read only: the Web API can't remove or reorder), liked flags | |
| `GET /v1/img?u=&s=` | cover resized to a baseline JPEG, disk-cached | Spotify CDN hosts only |
| `GET /v1/mesh?u=&w=&h=`, `/v1/palette?u=`, `/v1/header?u=&w=&h=&fade=` | BitChord-style backdrop, colours, header (`art.py`) | |
| `GET /v1/lyrics/<id>` | `{id, source, synced, instrumental, lines:[{t,x,w?,right?,bg?}|{t,gap}]}` | 404 unknown track, 502 `lyrics_unavailable`. `w`: `[[startMs, endMs, "word"], …]`; `right: 1`: the other singer of a duet; `bg`: the background vocal under the line. Only word-timed sources send them |
| `GET /v1/lyrics-sources` | `{sources:[{name, label, detail, words, on}]}` in the order they are asked | only LRCLIB unless the relay runs with `SYMSPOT_WORD_LYRICS=1` |
| `POST /v1/lyrics-sources {sources:[{name, on}]}` | the same list, reordered or switched; answers like the GET | 400 unless every source is named once |
| `POST /v1/lyrics-card {id, lines:[index, …]}` | a 9:16 picture of up to 8 lines → `{id, url, expires_s}` | `url` opens on any phone for an hour; 422 `no_font` if the relay can't draw the letters |
| `GET /v1/lyrics-card/<id>/qr` | `url` as a QR code (PNG) | 404 once it has expired |
| `GET /card/<id>` | the picture itself | not paired: the id is the key. On the public site too |
| `GET /v1/pick?u=&w=&h=` | a "Top picks" card's picture: the cover, its colours blurred at the foot | `GET /v1/home` lists them in `picks:[{…, why}]` |
| `GET /v1/replay?period=&tz=` | listening stats | |
| `GET /v1/scrobble/status` | `{services:[{name, user, rejected, approving, waiting}]}` for ListenBrainz and Last.fm | no keys or tokens; accounts are connected on the setup page |
| `GET /v1/stream?fmt=pcm|mp3|aac&epoch=&test=tone&minutes=` | live audio of the "N8" Connect device; header `X-Symspot-Epoch` | MP3/AAC need ffmpeg (503 otherwise) |
| `POST /v1/diag` | phone test report, saved under `~/.config/symspot/diag/` | no tokens in it; unpaired only from a LAN address |
| `POST /internal/event` | librespot `--onevent` hook | loopback only |

## Setup site (browser-facing, not the phone API)

The pairing/account web pages served by `setup.py` (loopback relay) or the same
routes on the public setup site (`/` and `/c/{code}` only exist there):

| Route | What |
|---|---|
| `GET /setup` | the setup page (sign-in state, phones, playback device) |
| `GET /setup/status` | JSON status for the page's own polling |
| `POST /setup/client-id` | save the Spotify client id |
| `GET /setup/signin` | start Spotify sign-in (redirect to Spotify) |
| `GET /login` | OAuth callback landing spot |
| `POST /setup/signout` | sign out of Spotify on this relay |
| `POST /setup/playback` | choose the playback device |
| `POST /setup/playback/forget` | forget the chosen playback device |
| `POST /setup/playback/callback` | playback-device callback (public site) |
| `POST /setup/phones/{key}/revoke` | revoke a paired phone |
| `POST /setup/pair/{id}/{action}` | approve/deny a pairing request (loopback) |
| `GET /` | public site home (public relays only) |
| `GET /c/{code}` | pairing code link landing page (public relays only) |
| `POST /setup/code` | enter a pairing code (public site) |
| `POST /setup/logout` | end the browser session (public site) |
| `POST /setup/account/delete` | delete the Spotify account link (public site) |

Demo mode additionally fakes the upstream endpoints the relay calls, so the
demo runs with no network: `POST /api/token` (Spotify accounts),
`GET /lrclib/api/get`, `GET /lrclib/api/search` and `GET /better/getLyrics` (lyrics) — see `demo.py`.

## State (`GET /v1/state`)

```json
{"rev": 42, "server_ms": 1765400000000,
 "playing": true, "track": {"uri": "…", "id": "…", "kind": "track", "name": "…", "artists": "…", "artist_id": "…", "album": "…", "album_id": "…", "ms": 215000, "img": "…", "explicit": false, "playable": true, "local": false},
 "pos_ms": 61000, "at_ms": 1765399999000, "device": {"id": "…", "name": "N8", "type": "…", "volume": 80, "active": true, "can_volume": true, "restricted": false, "is_phone": true},
 "shuffle": false, "repeat": "off|context|track", "context_uri": "…", "epoch": 7,
 "phone": {"status": "off|starting|ready|error", "detail": ""}, "signed_in": true, "error": "", "sleep": null}
```

- Times are relay wall-clock ms. The phone keeps `clockOffset = local − relay` (HANDOFF_PLAN §6).
- `epoch` changes on skip/seek: the phone drops its audio buffer and reopens the stream.

## Commands (`POST /v1/cmd`)

`play {uris|context_uri, offset_uri?|offset?}` (with neither `uris` nor `context_uri`, `play` resumes the current
playback — a lone `uri` is ignored and also resumes), `resume`, `pause`, `toggle`, `next`, `prev`, `skip_to {uri}`,
`seek {ms}`, `volume {pct}`, `volume_step {delta}`, `shuffle {on}`, `repeat {mode}`, `transfer {device_id, play?}`,
`queue {uri}`, `save {uri|uris, on}`, `sleep {minutes|end_of_track|off}`, `playlist_add {playlist, uris}`,
`playlist_remove {playlist, uris}`, `playlist_create {name, uris?}`, `playlist_move {playlist, from, to}` (places from 0: a playlist row's `pos`).
Answer: `{ok: true, …}` or `{ok: false, error: "<code>", message: "<one plain sentence>"}` with an HTTP status that matches.

## Additions from the quality plan

Each row lists relay route, test, phone consumer. Rows are added as the milestones land; see the README status table.

| Addition | Relay | Tested | Phone |
|---|---|---|---|
| `GET /v1/quality` → `{quality, lead_s, max_behind_s, format, kbps, estimate, ranges, qualities}` (S3) | `api.quality_get`, `quality.py` | `tests/test_quality.py` | — (Settings reads its own copy) |
| `POST /v1/quality {quality?, lead_s?, max_behind_s?}`: clamped (lead 1–6 s, drop-after 4–20 s), 400 on an unknown quality (S3) | `api.quality_set` | `tests/test_quality.py` | Settings → WLAN/Mobile buffer |
| `GET /v1/stream?…&br=<kbps>`: MP3 128/160/192/320 or AAC 96/128; others keep the default; 400 if not a number (S3) | `api.stream` | `tests/test_quality.py` | `Store.streamUrl` |
| State `stream: {format, kbps, clients, connects, dropped_behind, lead_s, max_behind_s, degraded}`; `degraded` is `""`, `no_audio`, `no_listener` or `fell_behind` (S3) | `AudioHub.stats` | `tests/test_quality.py` | Phone test, Now Playing hint (S5) |

## Setup website and browser routes

These serve the setup page in a browser (`symspot_relay/setup.py`), not the phone. Phones never call them.

| Route | What |
|---|---|
| `GET /` | setup site home (redirects to `/setup` when unpaired) |
| `GET /setup` | setup page |
| `GET /setup/status` | setup state as JSON |
| `POST /setup/client-id` `{client_id}` | store the Spotify app client ID |
| `GET /setup/signin` | start Spotify sign-in |
| `GET /login` | Spotify OAuth callback |
| `POST /setup/signout` | sign out of Spotify |
| `POST /setup/playback` | set up the playback device |
| `POST /setup/playback/forget` | forget the playback device |
| `POST /setup/playback/callback` `{url}` | finish playback sign-in from a pasted URL |
| `POST /setup/phones/{key}/revoke` | revoke one paired phone |
| `POST /setup/scrobble/listenbrainz` `{token}` | connect ListenBrainz |
| `POST /setup/scrobble/lastfm` `{key, secret}` | start connecting Last.fm; answers `{url}` to approve at |
| `POST /setup/scrobble/lastfm/finish` | finish once that page was approved |
| `POST /setup/scrobble/{service}/off` | disconnect `listenbrainz` or `lastfm` |
| `GET /c/{code}` | code link that fills in a pairing code |
| `POST /setup/code` `{code}` | approve a pairing code entered by hand |
| `POST /setup/logout` | log out the setup session |
| `POST /setup/account/delete` | delete the stored account data |
| `POST /setup/pair/{id}/{action}` | approve or deny a pending pairing |

Routes that exist only in `--demo` mode (`symspot_relay/demo.py`):

| Route | What |
|---|---|
| `GET /lrclib/api/get`, `GET /lrclib/api/search` | fake lyrics provider for the demo relay |
| `POST /api/token` | fake Spotify token endpoint for the demo relay |

