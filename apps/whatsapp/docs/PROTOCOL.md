# Phone ⇄ relay protocol

The contract between Symchat on the phone (`client/app/qml`) and the relay (`relay/belle_relay`).
It grew out of the table in [PLAN.md §3](PLAN.md#3-phone--relay-api-v1); this file is now the reference.

Rules every change follows:

- **New fields are optional.** An old phone ignores what it does not know; a new phone treats a missing field as "not there".
- `/health` reports `version` (relay version) and `proto` (protocol level, an integer). Bump `proto` when a route or field is added.
- All routes except `/health`, `/dl*`, `/invite`, `/signup`, `/pair*` and `/hook/*` need the `X-Api-Key` header, or (proto 2) a signed request: see [Signed requests](#signed-requests-proto-2). The key is **never** in a URL.
- Every query is filtered by key → user. Someone else's chat, message or media answers **404, never 403** (`tests/test_isolation.py`).
- Compact JSON, timestamps in epoch seconds. Errors are `{"error": "...", ...extra}`; a 429 carries `retry_after` (s) and `reason`.

Verification words: every route here is *tested against the fake gateway* (`relay/tests/fake_openwa.py`) unless a row says otherwise.
None of it is verified with a real WhatsApp account yet (see [VERIFY-LIVE.md](VERIFY-LIVE.md)).

## Protocol levels

| proto | Relay version | What it added |
|---|---|---|
| 1 | 1.1.0 | Everything below the "Added later" headings (the routes the phone used before the quality plan). `/health` had no `proto` field before W2: a phone that sees none assumes 1. W2 added `proto` to `/health` and the 429 reason `paused`; neither needs a level of its own (an older phone shows a paused send as "Slow down"). |
| 2 | 1.1.0 (W3) | Signed requests over plain http (`X-Belle-*` headers); `/pair` and `/pair/poll`; `time` in `/health`; `ffmpeg` in `/me`. A phone signs only when the relay says 2 or more, so an old relay keeps getting `X-Api-Key`. |

## Public routes

| Method | Path | Answer |
|---|---|---|
| GET | `/health?n=` | `{ok, version, proto, tls, signup: "open"\|"invite", time, time_sig?}`; `time` (proto 2) is the relay's clock, epoch s; `time_sig` see below |
| GET | `/dl` | HTML install page |
| GET | `/dl/app.sis` | the uploaded `Symchat.sis`, or 404 |
| POST | `/invite` `{code}` | `{name, key}`. Wrong code 403; brute force capped (5 per IP per 10 min, 30 per hour in total) → 429. Over plain HTTP 403 `{enroll: "tls"}`: the key is never sent in clear, not even once |
| POST | `/signup` | Open servers only: `{name, key}`. Invite-only 403 `{signup: "invite"}`; full 403 `{signup: "full"}`; capped 429; plain HTTP 403 `{enroll: "tls"}` |
| POST | `/pair` | proto 2. `{code: "ABCD-EFGH", token, expires_in: 900, poll: 5}`. 5 per IP per hour, 30 per hour in total → 429 |
| POST | `/pair/poll` | proto 2. Token in `X-Pair-Token` or the JSON body `{token}`, never the URL. 202 `{state: "waiting"}`; 200 `{name, key}` once, after the owner ran `admin approve CODE`; 404 when expired, unknown or already collected; plain HTTP 403 `{enroll: "tls"}` |

## Signed requests (proto 2)

Over plain http (a home server on port 8080) `X-Api-Key` crosses the network in clear. From proto 2 the phone signs
each request instead and the key stays on the phone. Over https the phone keeps sending `X-Api-Key`.

```
secret = SHA-256("symchat-sign\n" + key)                 # 32 raw bytes; the relay stores it (users.sign_key)
id     = hex(SHA-256("symchat-id\n" + key))[:32]          # X-Belle-Id
string = METHOD "\n" target "\n" time "\n" nonce "\n" hex(SHA-256(body))
sig    = hex(HMAC-SHA-256(secret, string))                # X-Belle-Sig
```

- `target` is the path and query exactly as sent (`/messages?chat=31600000001%40c.us`), no scheme or host. Method and target are bound, so a signed `POST /link/start` cannot be re-targeted to `POST /link/reset` (which logs out) without invalidating the signature.
- Enrollment is TLS-only: `/invite`, `/signup` and `/pair/poll` answer 403 `{enroll: "tls"}` on a plain-HTTP request instead of returning the key, which an on-path reader could take from the response body. "TLS" means the relay terminates TLS itself (`RELAY_TLS=1`) or a trusted proxy (`RELAY_TRUST_PROXY=1`) reports `X-Forwarded-Proto: https`.
- `time` (`X-Belle-Time`) is epoch seconds by the relay's clock: the phone keeps the offset from `/health` `time`. More than 300 s off → 401.
- The phone trusts that clock only with proof. It asks `/health?n=NONCE` (16-64 letters and digits, fresh each time) with
  its `X-Belle-Id`; the relay adds `time_sig = hex(HMAC-SHA-256(secret, "symchat-time\n" time "\n" nonce))`. Without a valid
  `time_sig` the phone keeps its old offset, so a man in the middle on the Wi-Fi cannot move the phone's clock forward and
  collect requests signed for later. Each nonce is accepted once, and only within 60 s of asking. Nonces (here and in
  `X-Belle-Nonce`) are an HMAC with the phone's signing secret over time, a counter and a per-install start count, so
  nobody without the key can guess the next one and fetch its answer ahead of time. Over https (no signing) the time is not used.
- `nonce` (`X-Belle-Nonce`): 16-64 letters and digits, used once per user within 10 minutes. A replay → 401.
- Any wrong part answers 401 `invalid signature`, the same for an unknown id, so a guess learns nothing. The reason goes to the log; the signature does not.
- A signed body is read whole to hash it (at most 8 MB, else 413).
- `RELAY_HTTP_AUTH=signed` makes a relay without TLS refuse `X-Api-Key` (401 `signed requests only`). Default: both work.
- The phone remembers the highest level a relay address reported and never goes down for it, so a forged `/health` saying 1 on plain http cannot make it send the key again. Changing the server address resets it. The welcome *Test connection* still sends the typed key once, like an invite redemption.
- Old keys get `sign_key` filled on their first `X-Api-Key` request; `invite`, `approve` and a re-key change it with the key.
- The DB holds `sign_key`, so a copy of the DB can sign requests like the phone: keep backups as private as the keys.

Tested against the fake gateway (`relay/tests/test_signing.py`). The phone's code (`client/app/src/relay.cpp`,
`sha256.cpp`) is compile-checked with Qt 4.8 and its headers pass the relay's check (`tools/signcheck/`). Not verified on N8.

## Pairing (proto 2)

For a phone with no invite code. The phone shows an 8-letter code (no 0/O/1/I), the owner approves it on the server,
the phone collects its key:

1. Phone: `POST /pair` → code and token. It shows the code and polls `/pair/poll` every `poll` seconds.
2. Owner: `python -m belle_relay.admin approve ABCD-EFGH [name]` (`admin pairs` lists open requests). An existing name gets a fresh key, like `invite`; a revoked name is refused.
3. Phone: the next poll answers `{name, key}` once. Codes last 15 minutes; only hashes of code and token are stored.

Like `/invite`, the key travels once in clear on plain http.

## Account and linking

| Method | Path | Answer |
|---|---|---|
| GET | `/me` | `{name, state: ready\|linking\|connecting\|unlinked, gateway: up\|down, number, last_seq, ffmpeg}`; `number` (optional, string): a tag naming the linked WhatsApp number, `""` until known; `ffmpeg` (proto 2, bool): the server can convert voice notes |
| POST | `/link/start` | `{state}`; starts the gateway session in the background |
| POST | `/link/code` `{phone}` | `{code: "ABCD-EFGH"}` or `{state: "ready"}`. One request per 30 s (429) |
| GET | `/link/qr.png` | PNG, `Cache-Control: no-store`; 404 while there is none. The relay caches the PNG for 10 s per account (the phone polls every 15 s), so rapid re-asks don't hit the gateway |
| POST | `/link/reset` | `{state: "unlinked", seq}`: logs out and forgets the cached chats. One per 30 s per phone → 429 `retry_after` (a gateway logout is not free) |

## Chats

| Method | Path | Answer |
|---|---|---|
| GET | `/chats` | `{chats: [Chat]}` newest first, at most 150 |
| POST | `/chats/{id}/read` | `{ok}` |
| POST | `/chats/{id}/unread` | `{ok}` (mark as unread) |
| POST | `/chats/{id}/typing` `{state: typing\|recording\|paused}` | `{ok}`; throttled, not a send |
| POST | `/chats/{id}/mute` `{muted}` | `{ok, muted}` (relay-local) |
| DELETE | `/chats/{id}` | `{ok}`: hidden until a newer message arrives |
| GET | `/avatar/{id}?s=48` | round PNG, 404 when the chat has no picture |
| GET | `/groups/{id}` | `Group` (W6); 404 for a chat that is not this account's group, 409 when not linked. Kept 10 min per account |

**Chat** = `{id, name, initials, group, snippet, snippet_type, snippet_me, ts, unread, muted}`.

**Group** = `{name, desc, count, members: [{name, initials, admin, owner, me}], created?, announce?}`. Read only:
the relay offers no route that adds, removes or promotes anyone. `members` is capped at 256 (`count` is the real
size), admins first, then A–Z, this account last as *You*. Members without a name show as `+number`, as WhatsApp
shows them; ids never reach the phone. `announce: true` means only admins can send.

## Messages

| Method | Path | Answer |
|---|---|---|
| GET | `/messages?chat=&before=&limit=&around=` | `{messages: [Message] oldest first, more, newer_more?}`; `limit` ≤ 50 |
| GET | `/search?q=` | `{chats: [Chat], messages: [Message + chat_name, chat_initials, group, unread]}`; messages are texts, captions and (W6) document names, places and contacts; never view-once |
| POST | `/messages` `{chat, text, client_id, reply_to?, number?}` | 202 `Message`; 200 with the same `Message` for a repeated `client_id` |
| POST | `/messages/voice?chat=&client_id=&number=` body = recording | 202 `Message` (AMR/AAC/WAV → Opus voice note) |
| POST | `/messages/photo?chat=&client_id=&caption=&number=` body = JPEG/PNG | 202 `Message` (shrunk to 1600 px, EXIF removed) |
| DELETE | `/messages/{id}?everyone=` | delete for me `{ok}`, or for everyone (own, ≤ 2 days) `Message` |
| POST | `/messages/{id}/react` `{emoji}` | `Message`; `""` removes ours |
| POST | `/messages/{id}/edit` `{text}` | `Message` (own text, ≤ 15 min) |
| POST | `/messages/{id}/forward` `{to, client_id}` | 202 `Message`, only to chats that already exist |
| POST | `/messages/{id}/star` `{on: true\|false}` | `Message` (W6). Kept by the relay for this account only; nothing goes to WhatsApp, so it is not a send |
| GET | `/starred` | `{messages: [Message + chat_name, chat_initials, group]}`, newest star first, at most 200 |
| GET | `/media/{id}?w=320` | JPEG (image) or PNG (sticker), width 160/320/640, or 1280 for Save to phone (W7; older relays answer 640, the largest they have). Always upright, never EXIF |
| GET | `/media/{id}/audio` | AAC-LC `.m4a`, mono 32 kbit/s |
| GET | `/media/{id}/video` | `kind: video\|gif` only: H.264 Baseline 3.0 MP4, at most 360 lines and 25 fps, AAC stereo, moov first. 413 when the original is over 64 MB (open it on the main phone), 415 when it does not convert |
| GET | `/media/{id}/thumb` | `kind: video\|gif` only: first frame, JPEG at most 320 wide |
| GET | `/media/{id}/preview` | link preview picture, JPEG at most 160 px, when `preview.thumb` |
| GET | `/media/{id}/file` | `kind: file` only: the document as sent, `application/octet-stream`, `nosniff`, `Content-Disposition` with a name safe for the phone's file system (ASCII `filename` plus UTF-8 `filename*`). 413 over 25 MB |
| GET | `/emoji/{name}.png?s=32` | emoji picture rendered by the relay |

`number` on the three sends is optional: the tag `/me` gave when the message was queued. The relay answers 403 `written for another WhatsApp number` when another number is linked by now, and 409 `account not linked` when it cannot check. Without it the send goes out as before.

**Message** = `{id, chat, me, type: text|image|audio|sticker|other, body, ts}` plus, when they apply:
`ack` (own messages: `pending|sent|delivered|read|failed`), `author` (group sender), `client_id`, `quoted`, `edited: true`,
`reactions: [{e, n, me}]`.

`type: other` is a text label the phone shows as is: `[Document: x.pdf]`, `[Video]`, a location
(`Location: place\nhttps://maps.google.com/?q=lat,lon`) or a contact card (`Contact: name\n+31...`).

Optional fields (W5). A phone that does not know them keeps showing `type` and `body` as before; `type` stays
`other` for every new kind, so an older build never tries to load a picture for a video.

| Field | When | Shape |
|---|---|---|
| `kind` | the message is one of the kinds below | `video`, `gif`, `file`, `location`, `contact`, `poll`, `viewonce` |
| `video` | `kind: video\|gif` | `{size, gif, secs?}`; bytes as WhatsApp reported them (0 when unknown) |
| `file` | `kind: file` | `{name, size, mime}`; `name` already has no path in it |
| `location` | `kind: location` | `{lat, lon, label}`; out-of-range coordinates give no `kind` at all |
| `contact` | `kind: contact` | `{name, numbers: [≤ 5]}` |
| `poll` | `kind: poll` | `{q, options: [≤ 12], multi}`; read only, the phone cannot vote |
| `ephemeral` | a disappearing message | seconds the chat keeps messages; shown as a timer mark, nothing is deleted early |
| `mentions_me` | someone @-mentioned this account | `true`. `@number` in `body` is already replaced by `@Name` for people the chat has seen (`@you` for this account); raw ids never reach the phone |
| `starred` | this account starred it on the phone (W6) | `true`; absent otherwise |
| `preview` | a text with a link the relay could read | `{url, title, desc?, thumb?}`; `thumb: true` means `/media/{id}/preview` has a 160 px JPEG. The message first arrives without it and again (`msg` event) once the card is ready |

`kind: viewonce`: the relay keeps neither the media nor the caption; `body` is *View once message: open it on
your phone* and every `/media/{id}…` route answers 404. VERIFY-LIVE: the flag name (`isViewOnce`/`viewOnce`),
since OpenWA's Baileys mapper unwraps view-once wrappers and may hand over a plain image instead (then it is
shown like any image). GIF detection (`isGif`/`gifPlayback`, or `image/gif`) is likewise unverified.

Link previews are read by the relay, never the phone (`preview.py`): only the first http(s) link of a text that
arrived in the last 24 hours, ports 80/443, names that resolve only to public addresses (the connection goes to
the address that was checked), ≤ 3 redirects each checked again, ≤ 512 KB of `text/html`, ≤ 1 MB picture, 6 s in
all, 2 at a time per relay, 30 per account per hour. `RELAY_PREVIEWS=off` turns them off; `RELAY_PREVIEW_HOSTS`
limits them to listed sites. Links and pages are never logged.

A deleted (for me or for everyone) or revoked message loses its structured fields and preview, and the relay
removes every cached file of it.

Cached media also ages out (`RELAY_MEDIA_DAYS`, default 30). The relay fetches a swept file from the gateway again
when asked. Optional status: for a message older than that which the gateway no longer has either,
`/media/{id}`, `/audio`, `/video`, `/thumb` and `/file` answer **410** `{"error": "Expired: open it on your main
phone"}`. A phone that does not know 410 treats it as any failed download. `/preview` is not fetched again: it
answers 404 once swept, even though the message still says `thumb: true`, and the phone hides the picture.

### What counts as a send

Text, voice, photo, forward, react, edit and delete-for-everyone all pass the same per-key budget
(`limits.py`: 3 s gap, bucket of 5 refilled 1 per 12 s, 60 per hour, 300 per day; three ignored waits in 10 min → 15 min cool-down).
A refused send is 429 `{retry_after, reason}`. Typing indicators are throttled separately and are not sends.

`reason` is one of `too_fast`, `burst`, `hourly_cap`, `daily_cap` (wait and try again), `cooldown` (the phone ignored
too many waits), or `paused`: the server's kill switch is on (`admin sends off` or `RELAY_SENDS=off`). A paused send
gets `retry_after: 300`, counts against nothing and earns no strike; the phone keeps it queued and says
*Sending paused by the server*. A user in slow mode (`admin slow <name> on`) gets the same reasons with stricter
numbers: 10 s gap, 20 per hour, 100 per day.

## Live events

`GET /events?since=SEQ` long-polls up to 25 s. Answer `{events: [{seq, kind, data}], seq}`; `{reset: true}` when the relay's
database is older than the phone's cursor.

| kind | data |
|---|---|
| `msg` | `Message`, plus `new: true` for a message that was not stored before |
| `ack` | `{id, chat, ack}` |
| `del` | `{id, chat}` (deleted for me) |
| `chat` | `Chat` |
| `chat_hidden` | `{id}` |
| `session` | `{state}` |
| `typing` | `{chat, state: typing\|recording\|"", who}` |

## Gateway → relay (webhooks)

OpenWA posts to `/hook/{uid}` with `X-OpenWA-Signature: sha256=<HMAC of the body with the user's hook secret>`.
Handled events: `message.received`, `message.sent`, `message.ack`, `message.failed`, `message.revoked`, `message.edited`,
`message.reaction`, `presence.update`, `session.status`, `session.authenticated`, `session.disconnected`.
Repeated `deliveryId`s are dropped.
