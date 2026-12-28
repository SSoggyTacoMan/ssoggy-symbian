# Phone ⇄ relay protocol (v1)

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:e11b5fb12bdb6216c28de152efa67c6d5e8e832490ae9a9ccf442f7c35498acd -->

Plain HTTP/1.1 + JSON on the LAN. Designed for Qt 4.7/4.8 `XMLHttpRequest` and PyS60 `httplib`.

The phone's [startup error screen and log](../phone/README.md#startup-recovery) are local diagnostics. They do not change v1 requests, responses, or events in either mode.

<!-- /coderabbit-ai-generated:v1 -->

## Conventions

- **Auth:** `X-Relay-Key: <RELAY_KEY>` header, or `?key=` in the query (QML `Image` cannot set headers). `/health` is open but only reveals details when authed. Wrong or missing key → `401 {"error":"bad_key"}`.
- **Several users** (`RELAY_USERS` of 2 or more, [MULTI-USER.md](MULTI-USER.md)): `X-Relay-Key` carries the phone's own session secret from `/login/session`, `?key=` is not accepted, and pictures (`GET /media`, `/avatar`, `/gif`, `/voice`, `/login/qr.png`) take `?m=<media_key>`, which opens nothing else. `/health` adds `multi: true`, and `/bootstrap` adds `media_key`. A session the relay doesn't know gets `401 {"error":"unknown_session"}` (not `bad_key`): the phone forgets it and asks for a new invite. A phone that is signed in can't sign in again (`409 already_signed_in`).
- **IDs are strings.** Discord snowflakes are 64-bit; JS numbers lose precision past 2^53.
- **JSON is ASCII-only** (`\uXXXX` escapes). Unicode emoji are converted to `:shortcodes:` on the relay (Symbian fonts have no emoji).
- **Errors:** `{"error": "<code>", "detail": "..."}` with a matching status.
- **Bodies:** JSON (`Content-Type: application/json`) or form-encoded (`application/x-www-form-urlencoded`, handy for PyS60).
- Large responses are gzip-compressed when the client sends `Accept-Encoding: gzip` (Qt's network stack does this automatically).
- Every response, including errors and media files, carries `X-Content-Type-Options: nosniff`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{ok, app:"symrelay", version, auth_required, authed, [ready, me, epoch, seq]}` |
| GET | `/bootstrap` | Everything for launch in one round trip: `{epoch, seq, ready, signed_in, me:{id,name,avatar,status}, guilds:[{id,name,icon,unread,mentions,has_unread, channels:[{id,name,kind,icon?,category,position,topic,guild,unread,mentions,has_unread}]}]}`. `signed_in:false` → show the sign-in page. Guild `"0"` holds DMs; `kind` is `text`, `dm`, `group` or `forum` (threads are not in the bootstrap list; they come from `/threads`); DM channels carry an `icon` (the other person's avatar, or a letter avatar). `me.status` is `online`, `idle`, `dnd` or `invisible`. |
| GET | `/guilds` | `{guilds:[...]}` (same objects as above, without channels) |
| GET | `/channels?guild=ID` | `{guild, channels:[...]}` |
| GET | `/messages?channel=ID[&before=ID│&after=ID][&limit=1..100]` | `{channel, messages:[...oldest first], more_before?, gap?}`. With `after`, `gap:true` means the phone fell too far behind: replace the list with the returned latest page. |
| POST | `/messages` | `{channel, content, nonce?, reply_to?}` → `{message}`. See *Sending*. |
| POST | `/edit` | `{channel, message, content}` → `{message}`. Your own messages only (`403 not_yours`); same content rules and rate limit as sending. |
| POST | `/delete` | `{channel, message}` → `{ok}`. Your own messages only. Already gone at Discord counts as done. Counts against the send limit (`429 rate_limited` when the burst is spent) |
| POST | `/react` | `{channel, message, emoji, on?}` → `{ok}`. `emoji` is a reaction `key` (the emoji itself, or `name:id` for a custom one); `on:false` removes yours. The change arrives as an `edit` event. `400 bad_emoji` for anything else. Counts against the send limit |
| POST | `/upload` | `multipart/form-data` with `channel`, `content?` (the caption), `nonce?`, `reply_to?` and `file` (a JPEG or PNG, ≤ 1 MiB) → `{message}`. The relay re-encodes anything that isn't already a clean JPEG (EXIF stripped, ≤ 2560 px). Same nonce and rate-limit rules as `/messages`. `400 bad_photo` for anything that isn't such a picture, `413 too_big`. Direct mode takes JSON instead, with `path` (a picture file on the phone) in place of `file`. |
| POST | `/voice` | `multipart/form-data` with `channel`, `nonce?`, `reply_to?` and `file` (a recording: AAC/M4A, AMR or WAV, ≤ 3 MiB, ≤ 5 min) → `{message}`. The relay converts it with ffmpeg to OGG/Opus, measures its length and waveform, and sends a real Discord **voice message**. Same nonce and rate-limit rules. `400 bad_audio` (not audio, too short), `501 no_ffmpeg`. Direct mode takes JSON with `path` instead and sends the recording as an audio file (it can't encode Opus). |
| GET | `/voice?u=<discord cdn url>` | A voice message or audio attachment as MP3 (mono, 32 kbit/s), which the N8 can play. Direct mode has no transcoder: it downloads plain audio files itself and can't play Opus voice messages. |
| GET | `/gifs[?q=text]` | GIF picker: Discord's own Tenor search, trending when `q` is empty → `{query, gifs:[{url, title, preview, src, w, h}]}`. Send `url` as a normal message (Discord turns it into the GIF); `preview` is a still for the grid, `src` the animation. |
| GET | `/gif?u=<url>&s=16..240` | An animated GIF shrunk for the phone (≤ 90 frames, ~1.5 MiB). Discord, Tenor and Giphy media hosts only. Direct mode loads the (already small) GIF itself. |
| POST | `/status` | `{status}` (`online`, `idle`, `dnd`, `invisible`) → `{status}`. Saved to the account's settings, like the official clients. Everyone's phones get a `presence` event. `400 bad_status` otherwise. |
| GET | `/mentions[?before=ID][&limit=1..50]` | Recent pings (Discord keeps a week), newest first: `{messages:[...], more, next}`; ask for `before=next` to page on (`next` can point past pings the phone can't open). Each message also has `where`: `"#general · Server"`, `"@Name"` for a DM, or a group DM's name. Only channels the phone can open. |
| POST | `/forward` | `{channel, message, to, nonce?}` → `{message}`: Discord's own forward of `message` into channel `to`. Counted against the send limit; a repeated `nonce` returns the same message. `404 unknown_channel` / `unknown_message`, `403 forbidden` if you can't send there |
| GET | `/emojis?channel=ID` | `{channel, emojis:[{key, label, animated}]}`: the custom emoji of the channel's server for the react picker, sorted by name (`[]` in DMs). `key` is `name:id`, ready for `/react`. Emoji Discord has switched off are left out; at most 500 |
| GET | `/pins?channel=ID` | `{channel, messages:[...]}`: the channel's pinned messages, most recently pinned first |
| POST | `/typing` | `{channel}`: shows "you are typing" on Discord for ~10 s. Counts against the send limit (typing pings are ban-sensitive), so `429 rate_limited` when the burst is spent |
| POST | `/read` | `{channel, message_id?}`: move the read marker (default: newest) → `{unread, mentions, has_unread}` |
| POST | `/unread-from` | `{channel, message_id?}`: Discord's "mark as unread" — the marker moves **back** to just before `message_id` (default: newest), and Discord gets the same via `read-states/ack` with `manual:true` → `{channel, unread, mentions, has_unread}` |
| GET | `/threads?guild=ID` | Active threads of a guild for the channel list: `{guild, threads:[thread]}` — active, non-archived only, each with `unread/mentions/has_unread` merged in. Rate-limited: burst 2, then 1 per 2 s (`429 rate_limited`) |
| GET | `/threads?channel=ID[&archived=1]` | Threads of one channel: `{channel, threads:[thread]}`; `archived=1` lists archived ones. Same rate limit |
| GET | `/forum?channel=ID[&sort=0|1][&tag=ID][&cursor=N]` | A forum channel's posts: `{channel, tags:[{id,name}], posts:[thread with kind "forum_post"], more, next}`. `sort`: 0 = latest activity, 1 = newest. Same rate limit |
| POST | `/thread/new` | A forum post `{channel, name, content, tag?, nonce?}` or a thread on a message of a server text channel `{channel, message, name, nonce?}` → `{thread}` (the object below). Counted against the send limit; a repeated `nonce` returns the same thread for 10 minutes, while the backend keeps running; it is not passed to Discord, so later repeats can create a second one. `502 unconfirmed` means Discord may have made it: the same nonce keeps answering that instead of creating again. `400 unknown_tag` if the forum no longer has `tag`. Names are cut to 100 characters. `400 missing_param` / `empty_message` / `too_long` / `bad_channel`, `404 unknown_channel` / `unknown_message`, `403 forbidden` |
| GET | `/thread/messages?channel=ID[&before&after&limit]` | Same shape as `/messages`, addressed to a thread id |
| GET | `/events?since=SEQ&epoch=E[&channel=ID][&timeout=0..30]` | Long-poll, see below |
| GET | `/media?u=<discord cdn url>&s=16..360[&shape=circle]` | Downscaled JPEG (q60 ≤160 px, q70 above; first frame of a GIF). Only Discord CDN hosts, Tenor/Giphy media for GIF stills, and one pinned Twemoji release's 72x72 PNGs (`https://cdn.jsdelivr.net/gh/jdecked/twemoji@17.0.3/assets/72x72/<code points>.png`, for the reaction bar's emoji the `.sis` doesn't bundle) are proxied. Discord CDN `emojis/<id>.png` URLs ride this too (custom emoji pictures, D5). |
| GET | `/attachment?channel=ID&msg=ID[&idx=0]` | One attachment's bytes (binary body, `X-File-Name` header carries the original name). Relay mode: the relay streams it from Discord's CDN (allow-listed) to the phone, which saves it to `E:\\Downloads\\Symbiscord`. ≤ 25 MiB (`413 too_big`), `400 bad_url` off the CDN, rate-limited like the listing routes. Direct mode answers JSON `{channel, msg, idx, url, name, size, content_type}` instead — no bytes — and the phone downloads the CDN URL itself (same allow-list in `native.cpp`). |
| GET | `/search?q=TEXT[&channel=ID│guild=ID][&author=ID][&has=link,…][&cursor=N]` | Message search, 25 per page, newest first: `{q, channel|guild, messages:[…], total, next}` (`next` = cursor for the next page or null). Own rate bucket: **1 per 2 s, no burst** (`429 rate_limited`) — search is the most scraper-like call this app makes. Relay mode asks Discord's search API; direct mode searches its local cache (see DIRECT-MODE.md). |
| GET | `/user?id=USER[&guild=GUILD]` | A profile card: `{id, name, username, avatar, bio, bot, status, roles:[{id,name,color}], mutual:[{id,name}], guild}` — roles capped at 12, mutual servers at 10. Read-rate-limited like listings. |
| POST | `/dm/open` | `{"user": ID}` → `{"channel": channel row}` — opens the existing DM or creates one. Counts against the send bucket (`429 rate_limited`); `404 unknown_user`. |
| GET | `/settings/mutes` | Synced notification mutes (D7): `{"guilds": {gid: {"muted", "until"}}, "channels": {cid: {"muted", "until"}}}` — from Discord's user-guild-settings (≤ 30 guilds). Read-rate-limited. |
| POST | `/settings/mute` | Write a mute back to Discord (D7): `{"id": ID, "kind": "guild"|"channel", "guild"?: ID, "on": bool}` → `{"kind", "id", "muted"}`. Counts against the send bucket. |
| GET | `/avatar?name=X&s=N` | Generated round letter avatar (JPEG) |
| GET | `/login` | `{signed_in, ready, user, qr:{state, serial, user?, error?, expires_in?}}`. QR states: `idle starting qr scanned done expired cancelled failed` |
| POST | `/login/qr` | Start a QR sign-in (no-op if one is running; `409` when already signed in) |
| POST | `/login/token` | `{token}`: sign in with a token typed on the phone (or sent from the phone's computer pairing page). The relay checks it with Discord first (`400 bad_token` if it isn't shaped like one, `400 token_refused` if Discord says no, `502` if Discord can't be asked), then stores it like a QR sign-in → the `/login` status. |
| POST | `/login/session` | Several users only (`404 single_user` otherwise), no auth: `{invite}` → `{session, media_key}`. `session` is shown this once. The invite is spent when a token is stored; asking again before that replaces the earlier session. `400 bad_invite` (unknown, spent or over 24 h old), `429 too_many` after 10 wrong codes in 15 minutes from one address, `503 relay_full` |
| GET | `/login/qr.png` | The current QR code (PNG, black on white), `404` unless state is `qr`. Add `?n=<serial>` to defeat image caching |
| POST | `/logout` | `{confirm:"yes"}`: delete the token and sign out. Everyone's phones get a `tree` event and re-bootstrap |
|  |  | With several users, `/logout` ends this Discord account on the relay: every phone signed in to it gets `401` from then on, the tokens are revoked at Discord and the folders deleted → `{signed_in:false, session_ended:true, revoked}`. `revoked:false` means a token couldn't be ended there (change the Discord password). A sign-in can also answer `503 relay_full` |

In relay mode the token never comes back out of this API, and the phone never stores it. It goes
in only once, on `/login/token`, when you type it on the phone instead of scanning a QR code.

### Direct mode

In direct mode the app answers this same API in process (`phone/qml/js/direct.js`, see
[DIRECT-MODE.md](DIRECT-MODE.md)); nothing goes over the network between the screens and it.
Differences:

- No relay key. `/health` adds `"direct": true`.
- `/media` and `/avatar` paths are not fetched over HTTP: `Client.mediaUrl` maps them to the
  `image://symbiscord/` provider. The QR code is `image://symbiscord/qr/<serial>`.
- QR state `preparing`: the phone is making its RSA key (up to a minute the first time).
- `POST /login/token` `{token}`: sign in with a typed token (the fallback for a captcha or no
  second phone). `400 bad_token` if it doesn't look like one.
- `POST /logout` also signs the token out at Discord, since it was stored on the phone.
- `PATCH` and `DELETE` (edit, delete, remove a reaction) go through `native.httpCustom`: Qt
  4.7's `XMLHttpRequest` only allows `GET`, `HEAD`, `POST` and `PUT`.
- Sends and history get Discord's own `429` (with `retry_after`) as well as the local limit;
  a dead token answers `409 signed_out` and the app shows the sign-in page.

### Message object

```json
{
  "id": "1577773807162911264", "channel": "…", "guild": "…",
  "author": {"id": "…", "name": "Aino", "avatar": "/media?s=40&u=…&shape=circle", "color": "#f47fff", "bot": false},
  "text": "plain text, mentions resolved (@Aino, #general, :emoji:)",
  "html": "StyledText subset: <b> <i> <u> <font color> <br>, already escaped",
  "ts": 1796240989, "edited": false, "mine": false, "highlight": false, "system": false,
  "nonce": null,
  "reply": {"id": "…", "author": "Ville", "text": "snippet"} | null,
  "attachments": [{"name": "img.jpg", "size": 12345, "image": true, "w": 800, "h": 600, "thumb": "/media?s=240&u=…", "url": "https://cdn.discordapp.com/attachments/…"}],  // url = CDN source for /attachment (D5)
  "embeds": [{"title": "…", "text": "…", "color": "#5865f2", "thumb": "/media?s=200&u=…" | null}],
  "reactions": [{"key": "👍", "label": ":thumbs_up:", "n": 3, "me": true}],
  "gif": {"src": "/gif?s=200&u=…", "thumb": "/media?s=240&u=…", "w": 498, "h": 280} | null,
  "voice": {"src": "/voice?u=…", "secs": 7, "wave": "1359753124…", "opus": true} | null,
  "emojis": [{"id": "940000000000000001", "name": "symbian", "img": "/media?s=32&u=…/emojis/ID.png"}],  // custom emoji in the text as static PNGs (D5); ≤ 8, deduped
  "poll": {"question": "…", "answers": [{"text": "…", "n": 3, "me": true}], "ends": "ISO time", "multi": false} | null,
  "stickers": [{"name": "happy", "thumb": "/media?s=160&u=…/stickers/ID.png" | null}],  // Lottie stickers: name only
  "raw": ":thumbs_up: content as sent, for the edit box (your own messages only)"
}
```

`html` renders a small markdown subset per line: `#`–`###` headers become `<b>`, `- `/`* `/`+ ` bullets
become `• `, ordered lists keep their number, and `-# ` subtext is dimmed (`render.to_html`; direct mode
mirrors it in `direct.js toHtml`, kept equal by a parity test). NUL bytes are stripped from
message text before rendering (they are the relay's internal stash markers; a message
containing them renders without them, both modes). Polls are read-only on the phone:
`poll` is `render.poll_view` of the raw poll (`question`, `answers` with `answer_id`/`poll_media.text`,
`results.answer_counts` `id`/`count`/`me_voted`, `expiry`, `allow_multiselect`).

`gif` is the message's first GIF (a `.gif` attachment, or a Tenor/Giphy embed mapped to a small
real GIF); a message that is only the GIF's link has empty `text`/`html`, like Discord shows it.
A forwarded message shows the original's text, attachments and embeds; its `html` starts with a dim
`<i>Forwarded</i>` line (`render.forwarded_html`), it has no `reply` and no `raw` (forwards can't be edited).
`voice` is a voice message or audio attachment: `wave` is 40 digits 1–9 (Discord's waveform),
`opus` says it is OGG/Opus (direct mode can't play those).

`reactions` changes arrive as `edit` events with the whole message; an `edit` event is not by
itself an edit (`edited` says that).

`highlight` is decided by `symrelay/highlight.py` (mirrored by `direct.js isHighlight`, kept equal
by tests on both sides): an @you or @your-real-account, a reply to one of your messages, or a
role ping on a role the account holds; `@everyone`/`@here` alone never highlights, and
`HIGHLIGHT_WORDS` match on whole words, case-insensitively.

`author.avatar`, `thumb` and guild `icon` are **relay-relative**: the phone prepends the relay base URL and appends `&key=…`.

### Thread / forum post object

```json
{
  "id": "…", "name": "post title or thread name", "kind": "thread" | "forum_post",
  "parent": "parent channel id", "guild": "…",
  "replies": 12, "members": 5, "last_message_id": "…" | null,
  "archived": false, "locked": false, "tags": [{"id": "…", "name": "announcement"}],
  "unread": 1, "mentions": 0, "has_unread": true
}
```

`thread` rows come from `/threads` (render.thread_view of the raw Discord thread channel; direct mode
mirrors it as `threadView`, parity-tested). A thread opens like any channel (`/thread/messages`,
`/messages` POST for replies); its unread state works like any other channel. Forum channels
(`kind: "forum"`) open as a post list (`/forum`); a post is a thread whose parent is the forum.

## Events (long-poll)

The relay keeps a numbered log (last 2000 events). The phone holds one `/events` request open at a time:

1. Start with `epoch` + `seq` from `/bootstrap`.
2. `GET /events?since=<seq>&epoch=<epoch>&channel=<open channel>&timeout=25`
3. The response arrives as soon as there's something relevant, or after the timeout with `events: []`. Store the returned `seq`, handle events, repeat.
4. `reset: true` means the relay restarted (new epoch) or you fell out of the buffer: call `/bootstrap` again and reload the open channel.
5. More than 64 concurrent `/events` long-polls in one relay process → `429 {"error":"busy"}`; retry shortly.

`channel` filters: `msg`, `edit`, `del` and `typing` only arrive for the open channel; `unread`, `status`, `presence` and `tree` always arrive.

| type | fields |
|---|---|
| `msg` | `channel, message` |
| `edit` | `channel, message` |
| `del` | `channel, id` |
| `typing` | `channel, user, user_id` (show for ~9 s) |
| `unread` | `channel, guild, unread, mentions, has_unread, ping?{author, text, channel_name, id}`. `ping` = play the mention tone |
| `status` | `ready`: is the relay's Discord gateway connected? |
| `presence` | `status`: your status changed (on this or another device) |
| `tree` | guilds/channels changed: re-bootstrap |

## Sending

- Content 1–2000 chars. `:shortcode:` names as the phone shows them (`:thumbs_up:`) become the emoji, for sends and edits. `@Name` for someone who recently spoke in the channel becomes a real ping (`<@id>`). `@everyone`/`@here`/role pings are **never** sent from the phone (`allowed_mentions`).
- **Rate limit:** token bucket (default burst 4, then 1 per 1.5 s). Over the limit → `429 {"error":"rate_limited","retry_after":1.23}` + `Retry-After` header. The phone shows an inline hint and retries itself.
- **Idempotency:** send a client `nonce` (≤64 chars). Retrying a POST with the same nonce within 10 minutes returns the original message instead of posting twice. That makes "retry after a WLAN drop" safe. The nonce is also passed to Discord and echoed back on the gateway `msg` event, so the phone can swap its pending bubble for the real message.

## Unread semantics

The relay keeps a per-channel read marker (SQLite) and follows Discord's read state: a channel read on another device (`MESSAGE_ACK`) moves the marker (forwards only) and emits `unread`, and `POST /read` acks the channel on Discord too. `POST /unread-from` is the explicit exception: it moves the marker **backwards** (forced) and acks Discord with `manual:true`, so "mark as unread" works from the phone. On first sight of a channel, existing history counts as read. `unread`/`mentions` count cached messages newer than the marker (excluding your own); `has_unread` also uses Discord's `last_message_id`, so the dot is right even for history the relay never cached.
