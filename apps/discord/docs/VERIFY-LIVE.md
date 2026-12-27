# VERIFY-LIVE: endpoint/field checks against discord-userdoccers + what still needs a live N8

Discord endpoint names and payload fields used by this app were checked against
discord-userdoccers (github.com/discord-userdoccers/discord-userdoccers,
docs.discord.food) before coding them. "Live" rows still need a real account on a
real N8 (see HARDWARE.md) — this file records what is checked on paper and what is not
verified on N8.

## Checked against discord-userdoccers (paper check, date 2026-… see JOURNAL)

| Item | Used as | Source | Result |
|---|---|---|---|
| `POST /channels/{id}/read-states/ack` body `{message_id, manual}` | mark-as-unread (`POST /unread-from`, `Bridge.mark_unread`, direct.js `markUnread`) | docs.discord.food/topics/read-state | OK: `manual:true` is **required** when acking an id older than the latest acked (backwards marker = "mark as unread"); without it clients may ignore the ack |
| Poll object on a message | `render.poll_view` / `direct.js pollView` | docs.discord.food/resources/message + developers Poll resource | OK: `question`/`answers[].poll_media.text`, `answers[].answer_id`, `results.answer_counts[].{id,count,me_voted}`, `expiry` (ISO8601), `allow_multiselect` |
| `sticker_items` on a message | `render.sticker_view` / `direct.js stickerView` | developers Sticker resource + message `sticker_items` (partial sticker) | OK: `{id, name, format_type}` with `format_type` 1=PNG 2=APNG 3=LOTTIE 4=GIF; sticker CDN still `https://cdn.discordapp.com/stickers/{id}.png` for 1/2/4, Lottie (3) has no still |
| Embed `thumbnail` | embed `thumb` in bridge + direct.js | developers Message resource, embed object | OK: `thumbnail.proxy_url` (read-only, API-generated) preferred over `url` |
| Markdown subset is our own | `render.to_html` / `direct.js toHtml` | n/a (client-side rendering choice) | n/a: headers `#`–`###`, bullets, ordered lists, `-#` subtext are a deliberate subset, parity-tested between relay and phone |

| Thread listing (D4) | `GET /threads?channel&archived`, `GET /forum?channel&sort&tag&cursor`, `GET /thread/messages` | docs.discord.food/topics/threads + resources/channel | OK: `GET /channels/{id}/threads/active` (no pagination, id desc), `GET /channels/{id}/threads/search` (`limit` max 100, `offset`, `query`, `sort_order` 0=latest activity 1=creation date, `tags[]` up to 20, `archived`), `GET /guilds/{id}/threads/active`, archived via `/channels/{id}/threads/archived/{public,private}` (`before` cursor); forum posts = threads search on the forum channel; `available_tags` on the forum channel for the tag picker; messages in a thread = plain `GET /channels/{id}/messages` |
| Thread/forum object fields (D4) | `thread_view` in bridge + `direct.js threadView` | developers Channels resource | OK: thread channel `type` 11=public 12=private 15=forum; `thread_metadata{archived,archive_timestamp,auto_archive_duration,locked}`, `message_count`, `member_count`, `total_message_sent`, `applied_tags[]`, `parent_id`, `name` (post title in forums) |

| Attachment object fields (D5) | `/attachment` route reads `url`/`proxy_url`/`filename`/`size`/`content_type`/`width`/`height`; CDN `https://cdn.discordapp.com/attachments/{channel}/{message}/{id}/{filename}` | developers Message resource, attachment object + docs.discord.food/resources/message | OK: `proxy_url` (media.discordapp.net) exists only for width/height media; plain files download from `url` |
| Custom emoji CDN image (D5) | no new route: emoji pictures ride the existing `/media?s=32&u=https://cdn.discordapp.com/emojis/{id}.png` proxy (host already allow-listed); direct mode loads the same URL via the image provider (`imageprovider.cpp` allows `cdn.discordapp.com`) | developers Reference (CDN endpoints) + emoji resource | OK: `https://cdn.discordapp.com/emojis/{emoji_id}.png` (static) / `.gif` for animated (`a_` hash) — the phone uses the static PNG only |

| Message search (D6) | `GET /channels/{id}/messages/search` and `GET /guilds/{id}/messages/search` | docs.discord.food/resources/channel (message search) | OK (checked 2026-12-11): query params `content` (the search text), `author_id`, `has` (`image`/`link`/`embed`/`file`/`video`/`audio`/`media`/`pinned`…), `pinned`, `mentions`, `channel_id` (guild scope), `limit` 1–25 (default 25), `offset` (max 9975). Response: `{messages: [[message, context…], …], total_results, …}` — we take entry `[0]` of each hit |
| User profile (D6) | `GET /users/{id}/profile`; guild member via `GET /guilds/{id}/members/{id}` | docs.discord.food/resources/user | OK (checked 2026-12-11): returns `{user: {…full user object, bio?}, mutual_guilds: [{id, name, …}], premium_type?, …}`; mutual_guilds present when you share a guild |
| Create DM (D6) | `POST /users/@me/channels` body `{"recipient_id": "<id>"}` | docs.discord.food/resources/channel (create DM) | OK (checked 2026-12-11): returns the DM channel object; returns the **existing** channel if a DM is already open |

| User guild settings — read (D7) | `GET /users/@me/guilds/{guild_id}/settings` | docs.discord.food/resources/user-settings | OK (checked 2026-12-11): returns `{muted, mute_config: {end_time, selected_time_window}, message_notifications, channel_overrides: [{channel_id, muted, mute_config, message_notifications, ...}], ...}` |
| User guild settings — write (D7) | `PATCH /users/@me/guilds/{guild_id}/settings` body `{muted?}` or `{channel_overrides: [{channel_id, muted, ...}]}` | docs.discord.food/resources/user-settings (modify user guild settings) | OK (checked 2026-12-11): body fields `muted`, `mute_config`, `message_notifications`, `channel_overrides` (array of override objects, merged) |
| Start a thread / forum post (2026-12-25) | `POST /thread/new` | discord.py-self 2.x `http.start_thread_with_message` / `start_thread_in_forum` (`?use_nested_fields=true`) | Read from the library source, **not tried live**: thread on a message `{name, type: 11, auto_archive_duration, location}`; forum post `{name, applied_tags, message: {content}}`. A forum that requires a tag refuses a post without one |

## Endpoints planned for later milestones, checked the same way when coded

(D8+ — each gets a row here before its code lands.)

## Not verified on N8 (needs the owner's hardware + real account)

- Real TLS handshake against `discord.com` with the SHA-256 pins (D2 pins are compile-checked; first-contact pinning flow is rendered in the harness only) — HARDWARE.md rows.
- `read-states/ack` with `manual:true` against the live API — the call shape is paper-verified above, the live behaviour is not verified on N8.
- Poll rendering of a live poll (demo data only, rendered in the harness).
- Sticker image fetch from the real CDN (demo uses generated stills).
