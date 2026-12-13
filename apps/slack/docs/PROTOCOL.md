# Phone ⇄ relay protocol (v2)

Plain HTTP/1.1 + JSON on the LAN. Designed for Qt 4.7/4.8 `XMLHttpRequest` and PyS60 `httplib`.
The relay is `slackrelay` (`relay/slackrelay/api.py` is the source of truth for this page).
`/health` and `/bootstrap` carry `proto: 2`.

## Conventions

- **Auth:** `X-Relay-Key` header on every call. `/health` is open but only reveals details when
  authed. Wrong or missing key → `401 {"error":"bad_key"}`. Two modes, told apart by `/health`'s
  `mode`:
  - `key`: the header is the relay's `RELAY_KEY`. Pictures take it as `?key=` (QML `Image`
    cannot set headers).
  - `users` (`RELAY_KEY` empty): the header is the phone's own secret, from `POST /session`.
- Every response, including errors and media files, carries `X-Content-Type-Options: nosniff`.
    Pictures take `?key=<media_key>`, which opens `/media`, `/avatar` and `/emoji` only. On
    `401` the phone asks for a new secret and signs in again.
- **IDs are Slack strings.** A message's `id` is its `ts` (`"1700000000.000100"`). Keep them as
  strings: a 32-bit `qreal` on ARM can't hold them, and the phone compares them with `U.tsCmp`.
- **JSON is ASCII-only** (`\uXXXX` escapes). Unicode emoji become `:shortcodes:` on the relay
  (Symbian fonts have no emoji); the phone shows them as images from `/emoji`.
- **Errors:** `{"error": "<code>", "detail": "..."}` with a matching status.
- **Bodies:** JSON or form-encoded (handy for PyS60).
- Large responses are gzip-compressed when the client sends `Accept-Encoding: gzip`.
- **The Slack session never crosses this API** in either direction. Image paths (`avatar`,
  `thumb`, `full`, emoji `img`) are relay-relative: the phone prepends the relay URL and
  appends `&key=…`.

## Endpoints

### Start-up and lists

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{ok, app:"slackrelay", version, proto:2, mode, auth_required, authed, demo, [ready, me, epoch, seq, signed_in, media_key]}` |
| POST | `/session` | `users` mode only, no auth: `{key, media_key}` for a new phone. `/bootstrap` repeats `media_key`. `404` in `key` mode. |
| GET | `/bootstrap` | Everything for launch: `{proto, epoch, seq, ready, signed_in, me, team:{id,name,domain,icon}, presence, dnd:{active,until,snoozed}, sections:[{id,title,hidden,channels:[ids]}], top_emoji:[names], dm_guild, guilds:[{…, unread, mentions, has_unread, channels:[…]}]}`. `signed_in:false` → show the sign-in page. Channel rows carry `id, name, kind (text│private│dm│group), section, muted, private, member_count, topic, purpose, last_read, latest, preview, preview_ts, unread, mentions, has_unread` and, for DMs, `icon`, `user`, `presence`. |
| GET | `/guilds` | `{guilds:[…]}` without channels |
| GET | `/channels?guild=ID` | `{guild, channels:[…]}` |
| GET | `/sections` | `{sections:[…]}` (sidebar sections only, after a `sections` event) |

### Conversations

| Method | Path | Purpose |
|---|---|---|
| GET | `/messages?channel=ID[&before=TS│&after=TS][&limit=1..100]` | `{channel, messages:[…oldest first], more_before, last_read, gap?}`. With `after`, `gap:true` means the phone fell too far behind: replace the list. |
| GET | `/around?channel=ID&ts=TS[&limit=10..100]` | A window of history around one message (search results, activity, permalinks). |
| GET | `/thread?channel=ID&ts=ROOT[&cursor=C]` | `{root, messages:[replies…], cursor?}` |
| GET | `/pins?channel=ID` | `{channel, messages:[…]}`, most recently pinned first |
| GET | `/permalink?url=URL` | `{quote}`: a Slack message link as a quote card; `404 unknown_message` if this account can't see it |
| POST | `/messages` | `{channel, content, nonce?, thread_ts?, broadcast?}` → `{message}`. `broadcast` (also send to the channel) only with `thread_ts`. See *Sending*. |
| POST | `/upload` | `multipart/form-data`: `channel, content?, nonce?, thread_ts?, file` (JPEG/PNG ≤ 1 MiB) → `{message}`. Re-encoded on the relay (EXIF stripped). `400 bad_photo`, `413 too_big`. |
| POST | `/edit` | `{channel, ts, content}` → `{message}`. Your own messages only (`403 not_yours`). |
| POST | `/delete` | `{channel, ts}` → `{ok}`. Your own messages only. Counts against the send limit |
| POST | `/react` | `{channel, ts, emoji, on?}` → `{ok}`. `emoji` is a Slack name (`+1`, `partyparrot`, `wave::skin-tone-3`); `on:false` removes yours. The change arrives as an `edit` event. Counts against the send limit |
| POST | `/typing` | `{channel}`. No-op while the relay is polling (no Slack WebSocket). Counts against the send limit, so `429 rate_limited` when the burst is spent |
| POST | `/read` | `{channel, ts?}`: move the read marker (default: newest) → `{unread, mentions, has_unread}` |
| POST | `/unread-from` | `{channel, ts}`: mark unread from that message on |
| POST | `/close` | `{channel}`: close a DM (hide it from the list) |
| POST | `/mute` | `{channel, on?}`. Written back to Slack through the send limit (`429 rate_limited`) |

### Threads, activity, search

| Method | Path | Purpose |
|---|---|---|
| GET | `/threads[?cursor=C]` | The Threads inbox: followed threads with unread replies first. |
| POST | `/threads/read` | `{channel, thread_ts, ts?}` |
| POST | `/threads/follow` · `/threads/unfollow` | `{channel, thread_ts}` |
| GET | `/activity[?view=V][&cursor=C]` | `{entries:[{kind, …}], cursor?}`. Views from `/activity/views` (`all`, `mentions`, `threads`, `reactions`, …). |
| GET | `/activity/views` | `{views:[{id, label}]}` |
| POST | `/activity/read` · `/activity/unread` | `{entries:[…]}` |
| GET | `/mentions[?cursor=C]` | Alias of `/activity?view=mentions` |
| GET | `/search?q=Q[&module=messages│people│channels│files][&sort=score│timestamp][&cursor=C]` | Search results with `channel`, `ts`, `author`, `user`, `avatar` and a highlighted snippet. Rate-limited: 1 per 2 s, no burst (`429 rate_limited`) — the most scraper-like call this app makes |

### You

| Method | Path | Purpose |
|---|---|---|
| POST | `/status` | `{status: active│away}` → `{status}` |
| GET | `/dnd` · POST `/dnd` | `{minutes}` snoozes notifications; `minutes` empty, `0` or `off` resumes → `{active, until, snoozed}` |

### Images and emoji

| Method | Path | Purpose |
|---|---|---|
| GET | `/media?u=<Slack file or avatar URL>&s=16..360[&shape=circle]` | Downscaled JPEG. Only Slack hosts are proxied (`400 bad_url`). |
| GET | `/avatar?id=U&name=X&s=N` | Letter avatar (JPEG, round, corners baked black) |
| GET | `/emoji?name=N&s=N` | PNG. Custom workspace emoji first, then the standard set (from `RELAY_EMOJI_DIR` PNGs, else drawn with `RELAY_EMOJI_FONT`), else a lettered tile. |
| GET | `/emoji/list?limit=` | `{emoji:[{name, custom, alias_for, img}]}` (the workspace's custom emoji, aliases left out, at most 400) |
| GET | `/emoji/top` | `{emoji:[names]}` most used, for the picker and quick reactions |

### Sign-in (section 6 of the plan)

| Method | Path | Purpose |
|---|---|---|
| GET | `/login` | `{step, domain, team, team_id, sso, sso_required, email, error, message, handoff, handoff_expires, [page_url]}`. Steps: `idle team email_sent two_factor sso confirm done error`. `404` in demo mode. |
| POST | `/login/team` | `{domain}`: find the workspace (`name` or `name.slack.com`) |
| POST | `/login/email` | `{email}`: Slack emails a sign-in code/link |
| POST | `/login/code` | `{link, pin?}`: the code or link from the email; `pin` for two-factor |
| POST | `/login/sso` | Start an SSO hand-off: `handoff` is a short code |
| POST | `/login/handoff` | Open a hand-off for pasting a token on a computer |
| POST | `/login/confirm` | `users` mode: `{code}`, the 6 digits the computer page showed. Until then (`step:"confirm"`) nothing is signed in or saved. Three wrong codes, or 10 minutes, drop it. |
| POST | `/login/reset` | Back to the start. Sign-in errors include `workspace_not_allowed` (`SLACK_WORKSPACES`) and `relay_full` (`RELAY_MAX_USERS`). |
| GET | `/`, `/auth` | A box to type the code in; `?code=` redirects to its hand-off page. Wrong codes are capped: 5 per IP per 10 min, 30 per hour in total → 429 page |
| GET/POST | `/auth/<code>` | The hand-off page, opened in a computer's browser (not the phone). Unknown/used code 404, same wrong-code cap as the box → 429 |
| GET | `/auth/<code>/sso` | Redirects to a new SSO address (a SAML request works once); same cap |
| POST | `/logout` | `{confirm:"yes"}`: sign out at Slack and delete the session. Phones get a `tree` event. |

## Message object

```json
{
  "id": "1796722727.889158", "ts": "1796722727.889158", "channel": "C0GENERAL", "guild": "T0DEMO",
  "author": {"id": "U0PETTERI", "name": "Petteri", "avatar": "/avatar?s=32&id=U0PETTERI&name=Petteri", "color": "", "bot": false},
  "text": "plain text, mentions resolved (@Aino, #general, :emoji:)",
  "html": "StyledText subset: <b> <i> <s> <font color> <a> <br>, already escaped",
  "edited": false, "mine": false, "highlight": false, "system": false, "subtype": "", "app": false,
  "nonce": null, "thread_ts": "", "broadcast": false,
  "thread": {"ts": "…", "replies": 3, "latest": "…", "following": true, "unread": false, "users": ["U…"]},
  "quote": {"author": "Kaisa", "text": "…", "where": "#symbian-dev", "avatar": "…"},
  "files": [{"id": "F…", "name": "img.jpg", "size": 12345, "image": true, "w": 360, "h": 240,
             "thumb": "/media?s=240&u=…", "full": "/media?s=360&u=…"}],
  "attachments": [], "embeds": [{"title": "…", "text": "…", "color": "#5865f2"}],
  "reactions": [{"key": "+1", "n": 3, "me": true, "img": "/emoji?name=%2B1&s=20"}],
  "links": ["https://…"], "permalinks": [],
  "jumbo": ["/emoji?name=tada&s=40"], "emoji": ["partyparrot"],
  "raw": "your own messages only: the text as typed, for the edit box"
}
```

`thread`, `quote` are `null` when absent. `jumbo` is non-empty only for a message of 1–3 emoji
and nothing else: the phone draws those images big instead of the text. In `html`, `:shortcodes:`
come greyed (`emoji` names the workspace's own emoji among them, at most 20, which the phone
draws from `/emoji`) and unlabelled links are shortened to one line (`links` keeps the full URLs). Reaction changes arrive as `edit` events with the
whole message; an `edit` event is not by itself an edit (`edited` says that).

## Events (long-poll)

The relay keeps a numbered log (last 2000 events). The phone holds one `/events` request open:

1. Start with `epoch` + `seq` from `/bootstrap`.
2. `GET /events?since=<seq>&epoch=<epoch>&channel=<open channel>[&thread=<open thread ts>]&timeout=25`
3. The answer comes as soon as there's something relevant, or after the timeout with
   `events: []`. Store the returned `seq`, handle events, repeat.
4. `reset: true`: the relay restarted or you fell out of the buffer. Call `/bootstrap` again.
5. More than 64 concurrent `/events` long-polls in one relay process → `429 {"error":"busy"}`; retry shortly.

`msg`, `edit`, `del`, `typing` and `thread` only arrive for the open channel; the rest always.

| type | fields |
|---|---|
| `msg` · `edit` | `channel, message` |
| `del` | `channel, id` |
| `typing` | `channel, user, user_id` (show for ~9 s) |
| `thread` | `channel, ts, message` (a new reply; `edit:true` for an edited one) or `channel, ts, deleted`: for the open channel's thread rows and the open thread |
| `unread` | `channel, guild, unread, mentions, has_unread, ping?{author, text, channel_name, id, kind}`. `ping` = play the tone. `ping.kind` is one of `mention` (you were @mentioned, @here/@channel, or a highlight word matched), `dm` (a direct or group message), `thread` (a reply in a thread you follow), `channel` (anything else; only rings with 'All activity' on) |
| `activity` | the Activity badge changed |
| `presence` | your status, or a shown user's |
| `dnd` | `active, until, snoozed` |
| `emoji` | custom emoji changed: refetch `/emoji/list` when needed |
| `sections` | sidebar sections changed: refetch `/sections` |
| `status` | `ready`: is the relay's live link to Slack up |
| `tree` | channels changed or signed out: re-bootstrap |

The relay's live link to Slack is the web client's WebSocket (tier A) and, when that fails or
with `SLACK_LIVE=poll`, polling (`client.counts`, open channels, open threads) (tier B). The
phone sees the same events either way.

## Sending

- `content` 1–4000 chars. `:shortcode:` stays as-is (Slack understands it). `@Full Name` or
  `@name` of someone the relay knows becomes `<@U…>`; `#channel` becomes `<#C…>`.
  `@here`, `@channel` and `@everyone` are defused (a zero-width space): never sent from the phone.
- **Rate limit:** token bucket (`SEND_BURST`, default 4, then 1 per `SEND_INTERVAL` 1.5 s), plus
  Slack's own `429`. Over the limit → `429 {"error":"rate_limited","retry_after":1.23}` and a
  `Retry-After` header. The phone shows an inline hint and retries itself. Sends, edits, deletes, reactions, typing pings and mute write-backs all draw from the same bucket.
- **Idempotency:** a client `nonce` (≤ 64 chars); retrying with the same nonce within 10 minutes
  returns the original message instead of posting twice. Retry after a WLAN drop is safe.

## Unread semantics

The relay keeps a per-channel read marker (SQLite) and follows Slack's (`last_read`): a channel
read on another device moves the marker and emits `unread`; `POST /read` marks it read on Slack
too. Muted channels count mentions but never the dot.

## Direct mode

Not built yet (plan phase M6); see [DIRECT-MODE.md](DIRECT-MODE.md).
