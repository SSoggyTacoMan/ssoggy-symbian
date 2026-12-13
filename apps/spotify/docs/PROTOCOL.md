# Symspot phone ↔ relay protocol (`/v1`, API level 1)

The phone (Qt Quick 1.1 app) talks only to the relay; it never sees a Spotify token. JSON
bodies are compact UTF-8; ids, URIs and timestamps stay strings (the phone's `qreal` is 32-bit
on ARM, so milliseconds-since-epoch numbers travel as strings where they could lose precision).

**Auth.** Every `/v1/` route except the public ones needs the paired phone's token, sent as the
`X-Symspot-Token` header. One exception: the token may also arrive as the `?t=` query parameter,
because the phone's native audio player (`/v1/stream`) cannot set request headers. Never put
`?t=` in a URL you share or log — the relay is meant for your home network, and the token is the
phone's whole access. Tokens are stored hashed in `~/.config/symspot/phones.json`; revoking one
(`admin`/setup page) kills it immediately.

Every response, including errors and audio bytes, carries `X-Content-Type-Options: nosniff`.

**Public routes (no token):** `GET /v1/health`, `POST /v1/pair`, `GET /v1/pair/{id}[/qr]`,
`POST /v1/browser-code`, `POST /v1/diag` (capped: 20 reports per window from unpaired senders).

## Pairing (how a phone gets its token)

1. `POST /v1/pair` `{name}` → `{id, code: "KQ7M-4HXT", link, code_link}`. One open request per
   source address; at most 5 pending overall (`pairing.MAX_PENDING`), requests expire after 10 min.
2. The owner approves the code on the relay computer's setup page (or the public setup site at
   `link`), optionally assigning an account.
3. The phone polls `GET /v1/pair/{id}` → `{"state": "pending"|"denied", code}` or, once approved,
   `{"state": "approved", "token}` — handed over exactly once, then forgotten.
   `GET /v1/pair/{id}/qr` is the code link as a QR PNG.
4. `POST /v1/browser-code` signs a browser into the same account (paired phones only).

## Routes

| Method | Route | What |
|---|---|---|
| GET | `/v1/health` | `{ok, name, version, api: 1, time_ms, paired, tls_port, tls?}` — `tls` reports the negotiated protocol/cipher of this very connection (phone test, S6) |
| GET | `/v1/state?since=N&wait=S` | Long-poll (wait ≤ 30 s) for the player state: `{rev, playing, track, device, position_ms, epoch, …}`; the phone sends its last `rev` |
| POST | `/v1/cmd` `{op, …}` | One command; see ops below. Errors: 400 `{ok:false, error, message}`. Rate-limited per account (burst 8, then 2/s): `429 {"error":"rate_limited","retry_after":…}` with a `Retry-After` header |
| GET | `/v1/home` `/v1/playlists` `/v1/playlist/{id}` `/v1/album/{id}` `/v1/artist/{id}` `/v1/liked` `/v1/albums` `/v1/artists` `/v1/history` | Browse sections (Spotify API shapes, cached; `?offset=`/`?after=` for paging) |
| GET | `/v1/search?q=&type=all\|track\|album\|artist\|playlist&offset=` | `q` capped at 100 chars; results cached per (type, offset, query). Upstream calls rate-limited per account: 1 per 2 s (cache hits free) → `429 {"error":"rate_limited","retry_after":2}` |
| GET | `/v1/devices` `/v1/queue` `/v1/saved` `/v1/replay` | Devices, queue, saved tracks, replay queue |
| GET | `/v1/img?u=&s=` | Cover art: `u` must be an https Spotify image URL (allow-list), `s` the box size (clamped); returns JPEG, cached on disk |
| GET | `/v1/mesh?u=&w=&h=` | Blurred cover backdrop, fixed mesh size |
| GET | `/v1/palette?u=` | Dominant colours of a cover |
| GET | `/v1/header?u=&w=&h=&fade=` | Header image with a fade to the page background |
| GET | `/v1/lyrics/{id}` | Synced lyrics for a track id |
| GET | `/v1/stream` | Audio stream of the current track (PCM s16le header `X-Symspot-Format`, or mp3/aac when configured). Token via `?t=` only here in practice |
| POST | `/v1/diag` | Phone-test report; saved server-side, capped for unpaired senders |
| POST | `/internal/event` | librespot `--onevent` hook, `X-Hook-Key` (per-account secret, compared with `secrets.compare_digest`) |

## Command ops (`POST /v1/cmd`)

Transport: `play` (optional `context_uri`/`uris`/`offset`/`offset_uri`), `resume`, `pause`,
`toggle`, `next`, `prev`, `skip_to` (`uri` or `position`), `seek` (`ms`), `volume` (`pct`),
`volume_step` (`delta`), `shuffle` (`on`), `repeat` (`off|context|track`), `transfer`
(`device_id`, `play`), `queue` (`uri`), `save` (`uri`/`uris`, `on`), `sleep` (`minutes`/`end_of_track`/`off`),
`playlist_add`/`playlist_remove`/`playlist_create`. Anything else → `400 bad_op`; the relay
checks the op against an explicit allowlist (`commands.OPS`), not just whether a handler exists.

## Setup site (browser pages, not the phone API)

The relay's own web UI, on the LAN (`/setup` and friends) and, when `public_url` is set, the
public site (`/`, `/c/{code}`, …): `GET /setup`, `/setup/status`, `POST /setup/client-id`,
`GET /setup/signin`, `GET /login` (OAuth callback), `POST /setup/signout`, `POST /setup/playback`
and `/setup/playback/forget`, `POST /setup/phones/{key}/revoke`, `POST /setup/pair/{id}/{action}`
(LAN) or, on the public site, `GET /`, `GET /c/{code}`, `POST /setup/code`, `POST /setup/logout`,
`POST /setup/account/delete`, `POST /setup/playback/callback`. These serve HTML/JSON to the
owner's browser; the phone never calls them.

## Rules the phone relies on

- JSON only; unknown fields ignored, so the relay can add fields without breaking old phones.
- Browsers/phones poll `/v1/state`; `rev` bumps on every change, `epoch` only for the relay's own
  player (lyrics use it to detect seeks from other devices).
- Errors are JSON `{ok: false, error, message}` with 400, or `401 {"error": "unpaired"}` when the
  token is unknown/revoked. Rate-limited Slack calls answer 429 with `retry_after`.
- Image routes allow-list https Spotify CDN URLs only — the relay never proxies arbitrary hosts.
