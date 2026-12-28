# Symbiscord

A real Discord client for a Nokia N8 (Symbian Belle, Delight CFW), built as a passion project.

```mermaid
flowchart LR
  phone["N8: Symbiscord (Qt Quick 1.1)<br/>plain HTTP + JSON"] -- "home WLAN<br/>long-poll /events" --> relay["symrelay (Python 3)<br/>signed in as you · SQLite cache<br/>image shrinker · rate limiter"]
  relay -- "TLS + WebSocket gateway" --> discord["Discord"]
```

Stock Belle can't speak modern TLS, so in **relay mode** (the default) the phone never talks
to Discord: the relay does everything clever, and the phone is a fast, thin, good-looking
terminal. On a firmware with TLS 1.2 for Qt apps (Reborn CFW), **direct mode** runs the same
relay logic inside the app and needs no server at all ([docs/DIRECT-MODE.md](docs/DIRECT-MODE.md)).
Both modes have the same features; you pick one in Connection settings.

| Folder | What |
|---|---|
| [`relay/`](relay/README.md) | The relay. Sign-in, config, demo mode, tests |
| [`phone/`](phone/README.md) | The QML app, launcher, `.pro` for the `.sis`, dev loop |
| [`pys60/`](pys60/symbiscord_pipe.py) | PyS60 pipe test: proves phone → relay → Discord in 2 minutes, no SDK |
| [`tools/uiharness/`](tools/uiharness/run.py) | Desktop UI harness: renders the real QML on Qt 6 against the demo relay, fails on any QML error |
| [`docs/PROTOCOL.md`](docs/PROTOCOL.md) | The phone ⇄ relay API |
| [`docs/DIRECT-MODE.md`](docs/DIRECT-MODE.md) | Direct mode: the relay, inside the app |

## Quick start

1. **Relay, demo mode** (no Discord needed): `cd relay && uv venv && uv pip install -e . && .venv/bin/python -m symrelay --demo`
2. **Prove the pipe (M0):** copy `pys60/symbiscord_pipe.py` to the phone, run it from the Python
   shell, and enter the address the relay printed. You should see "Pipe OK!" and the demo chat.
3. **Real Discord:** run the relay ([relay/README.md](relay/README.md)), then sign in from the app.
4. **The app:** build the `.sis` once ([phone/README.md](phone/README.md)), install, enter relay address + key,
   then scan the QR code it shows with the Discord app on your other phone.
   From then on it opens straight into your last channel, already live.
5. **No relay (Reborn CFW):** on the first screen pick **Direct** instead, then scan the QR code.
   Read the direct-mode part of the ban-risk section first: the token is then stored on the phone.

## What v1 does

- **Install and go.** The first launch checks what works on this phone (Setup probes, and the
  **Device check** page — You tab or Setup — measures TLS, the relay, storage, disk and audio,
  with a copyable report): if it can reach Discord
  itself (TLS 1.2 firmware such as Reborn) it picks **direct** mode, otherwise your **relay**
  (its address is built in, `phone/qml/js/config.js`; you only type its key). Both stay selectable.
- Signs in as **your own account** three ways, like Discord-WearOS: scan a **QR code** with the
  Discord app, type or paste a **token** on the phone, or sign in **from a computer**: the phone
  shows `http://<its WLAN address>:8686/<code>`, you open that on a computer and paste the token
  (plain HTTP across your WLAN: use it only on a network you trust, never public Wi-Fi).
  Your DMs, group DMs and every server you're in. In relay mode the token is kept on the relay and
  never stored on the phone (direct mode: see below).
- Laid out like Discord's mobile app: **Chats**, **Servers**, **Mentions** and **You** tabs on the home
  screen; a server opens its channel list, a channel or DM the conversation. Belle's own status bar,
  toolbar (Back / Options), list rows and menus throughout.
- **Chats** works like Discord's Wear OS home: one list with every DM, plus the server channels
  that pinged you or that you opened in the last week (at most 6, so busy servers don't flood it).
  Pings come first, then unread, then whatever got a message most recently.
- **Set your status** (Online, Idle, Do Not Disturb, Invisible) on the You tab. It's saved to your
  account like the official apps do, so it sticks and shows on your other devices too.
<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:402760a48a2436d21dc22c914c2a0b896c5fed9fe209df1625ffe6ebf1235ac7 -->

- **Mentions inbox:** Browse the past week's pings from servers and DMs, newest first and grouped
  by conversation. Tap a ping to open its conversation and jump to the message if it's loaded.
  In an uncached conversation, older mentions may require scrolling back beyond the initial 50 messages.

<!-- /coderabbit-ai-generated:v1 -->
- **Pinned messages** of the open channel (Options → Pinned messages).
- **Quick replies** like Discord's Wear OS app: long-press a message → Quick reply… sends a canned
  answer as a reply in one tap; Options → Quick message… sends one on its own.
- **Voice messages, both ways.** They show with Discord's waveform and play in the app (the relay
  turns Discord's Opus into MP3, which the N8 can play). **Voice** (shown when the message box is
  empty) records; Send makes it a real Discord voice message. Direct mode can't encode or decode
  Opus: it sends your recording as an audio file and plays only plain audio files.
- **GIFs:** Tenor/Giphy GIFs and `.gif` attachments show a still; tap it to play (one at a time).
  `+` → GIF searches Discord's own GIF picker (trending first); tap to send, hold to preview.
- **Autocomplete** while typing: `@na` offers people in the conversation, `#ge` this server's
  channels (sent as a real channel link), `:fi` offers emoji names.
- Small animations: new messages slide in, typing dots, badges pop on a new ping, a pulsing record dot.
- **Send photos:** `+` next to the message box picks a picture from the phone; it's shrunk to at most
  1280 px / 900 KB and re-encoded on the phone, so no EXIF (camera model, location) ever leaves it.
- Read state syncs with Discord both ways: read on the N8 and your other devices clear it, and the other way round.
- Live updates over one long-poll connection: new messages, edits, deletes, typing indicator in the header.
- Unread dots + mention counts per server and channel. Mentions are highlighted in the chat, and a
  tone + vibration + banner fires when you're not looking at that channel. The tone follows the
  phone's profile (none on Silent). With the app in the background, a system pop-up shows the
  mention over the home screen or whatever app is open; tap it to jump straight into that
  conversation.
- **Stays running like Messaging**: Back on the home screen hides Symbiscord behind other apps
  instead of closing it, so pings keep arriving. Options → Exit really quits. Staying connected
  costs some battery (one open long-poll); `main.qml backAtHome()` switches Back to quitting.
- **Mute** a DM, channel or whole server: long-press it in a list, or Options → Mute. A muted
  conversation makes no sound, buzz or pop-up and loses its unread dot; mentions still count. Mutes
  are kept on this phone only: they don't sync with your Discord mute settings (yet).
- Optimistic send: your message appears instantly as *Sending…*, then becomes the real one.
  Offline? It waits in an outbox and goes out on reconnect. Rate-limited? Inline hint, auto-retry.
  Rejected? Tap to retry, or Discard from the long-press menu. Retries can't double-post (nonces).
- **One-tap reactions:** long-press a message and the menu opens with a row of five emoji pictures,
  your most used first (👍 ❤️ 😂 😮 😢 until you have favourites). Tap one to react, tap a ringed one
  to take it back. The phone has no emoji font, so 123 common
  [Twemoji](https://github.com/jdecked/twemoji) pictures (CC-BY 4.0) ship in the `.sis` (100 KB).
  Other emoji are fetched once from the same Twemoji release, and a server's own emoji from
  Discord (animated ones as a still).
- Long-press a message: timestamp, Reply, Quick reply, More reactions (your reactions show in the accent colour; quick set or the server's own custom emoji), Forward to a DM or a channel of this server, Edit and Delete for your own messages, Copy text, Mention author. Forwarded messages show with a dim *Forwarded* label.
- Tap the `↳` line of a reply to jump to the original message; older history loads (up to 200
  messages back) if it isn't on screen yet.
- Type `:thumbs_up:`-style shortcodes (the names the app shows emoji by) and they are sent as the emoji.
- **Swipe a message** right-to-left to reply to it, like Discord's app; swipe much further on your
  own message to edit it (a blurple arrow, then a grey pencil, shows which you'll get). Swipe
  left-to-right to go back. Tap `‹ ›` in the header to hop to the neighbouring channel. Drafts are kept per channel.
- Skeleton rows while loading, "No messages yet, say hi!", "N new messages ↓" when scrolled up,
  a small reconnecting/offline pill (never a dialog), and a clear "can't reach relay" screen with retry and change-relay buttons on launch.
- Avatars, server icons and image thumbnails, shrunk to exact display size by the relay.
- **Relay certificate trust is explicit:** the first HTTPS connection to your relay shows a
  trust dialog with the certificate's host, name/issuer and SHA-256 fingerprint; only your
  Trust pins it, a changed certificate stops the app with a clear message, and Connection
  settings shows the pinned fingerprint with a Forget action.

Not in v1: voice *calls* (never), Belle notification-shade
entries and a status-bar icon (those need a Symbian indicator plug-in; the tone + system pop-up cover it for now),
Discord-synced mute settings.

## Ban risk and Terms of Service: read this

- **Symbiscord signs in as your own Discord account.** Discord calls this a self-bot and its
  [rules forbid it](https://support.discord.com/hc/articles/115002192352): **the account can be terminated**.
  Discord-WearOS and other third-party clients carry the same risk. The owner chose this knowingly
  (the first version used a bot account to avoid it; see deviation 12).
- **Your token is your whole account.** It lives only in the relay's token file (owner-only, never in
  git, never on the phone). Anyone who gets into the relay's server, or learns the relay key, can act
  as you. Treat the relay key like a password.
- **Expect a security check on first sign-in.** The relay connects from a server's IP, not your home,
  so Discord may ask for phone verification or a password reset. That's Discord protecting you.
- **Behave like a person.** The relay only does what you do on the phone: no automation, a send rate
  limit, and `@everyone`/role pings are blocked from the phone.
- **Media uploads get accounts flagged.** The Discord-WearOS author ran into this. Symbiscord
  can send photos and voice messages because the owner asked for it, knowing this. It only ever uploads a photo or recording you
  picked and sent yourself, one at a time and rate-limited like messages. If you want the lowest
  risk, don't send photos.
- **Forwarding** is one forward per tap, to one place, and counts against the same send limit.
- **Listing calls are rate-limited too.** Thread listings, forum post lists, attachment
  downloads and profile lookups are new Discord calls, so they get their own token bucket
  (burst 2, then 1 per 2 s → `429 rate_limited`), same as sends. **Search is stricter: 1 per 2 s
  with no burst**, the most scraper-like call this app makes. Opening a DM counts against the
  send limit. Mute changes made on the phone are written back to Discord through the same
  bucket. Typing pings too — they are one of Discord's most ban-sensitive calls, so they
  share the send budget (the phone already pings at most once per 8 s while composing).
  Reactions and deletes of your own messages count against it as well.
- If Discord ever ends the session (password change, "log out all devices", a ban), the relay deletes
  the token and the app asks you to sign in again.

### One relay for a few people

A relay can hold up to `RELAY_USERS` accounts: its owner hands out single-use invite codes, and
each person signs in to their own Discord from their own phone
([how](relay/README.md#several-people-on-one-relay-optional)). Whoever runs a relay can read what
passes through it, so running your own stays the recommendation.

### Run your own relay (recommended)

**Only sign in through a relay you run yourself.** The relay has to hold your Discord token to keep
your account connected, so whoever runs the server, or breaks into it, can act as you: read your
DMs, send messages, leave servers. No setting or encryption can stop that person, because the relay
needs the working token in memory. A relay run by someone else is safe only if you'd hand them your
password.

- **Self-hosting is cheap.** A Raspberry Pi at home or a free cloud VM is plenty
  ([relay/README.md](relay/README.md)). At home, the phone can reach it over your WLAN, and Discord
  sees your own connection, not a data centre.
- **A relay serves one Discord account.** The first phone to sign in sets the account, and every phone
  with the relay key sees that account. Don't share the key.
- **The public `.sis` works for anyone.** It has the owner's relay address built in, which only
  matters for that one relay: using it needs the owner's key. With the same `.sis` you can type your
  own relay's address and key in **Connection settings**, or pick **Direct** mode. You can also build
  a `.sis` with your address in `phone/qml/js/config.js`.
- **No server at all:** on Reborn CFW, **Direct** mode talks to Discord from the phone (see below).

**Direct mode changes two things:**

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:d27a709abdd3dc7fb6fec9d5abfac9e8836b00dbd37c1536742231b24d9f4013 -->

- **The phone stores your Discord token** in its private settings database and sends it directly
  to Discord. On firmware with Open4All/InstallServer patches, including Reborn, other apps and USB
  file managers can read that folder. Anyone who obtains the token can take over your account.
  Signing out deletes the local token and attempts to revoke it at Discord, but the app cannot
  confirm revocation. Change your Discord password if revocation is unconfirmed or you lose the phone.

<!-- /coderabbit-ai-generated:v1 -->
- **The ban risk may be higher.** The phone copies the Discord web client's identify properties
  and headers, but its TLS fingerprint is not a browser's. It signs in from your own connection,
  though, so the "new location" security check is less likely than with a relay on a VPS.

## Where I deviated from the brief, and why

1. **One global long-poll (`/events?since=seq`) instead of per-channel polling.** A numbered event log
   gives unread badges for *every* channel over a single open request. Full message bodies come only
   for the channel on screen. An `epoch` tells the phone the relay restarted, so it can resync cleanly.
2. **`/bootstrap`**: servers + channels + unread state in one request, because round trips are the
   slow part on Symbian WLAN.
3. **Send nonces and idempotent POST.** After a WLAN drop the phone can't know whether a send
   landed. Retrying with the same nonce is always safe, which is what makes "no lost input" hold.
4. **The relay renders text.** Markdown → Qt `StyledText` subset, mention IDs → names, Unicode emoji →
   `:shortcodes:` (Symbian fonts have none), and `@Name` typed on the phone → a real ping. This keeps
   regex work off the 680 MHz CPU.
5. **Round avatars pre-baked into tiny JPEGs** (corners painted the chat background colour), plus generated
   letter avatars. QML 1.1 has no cheap circular clip, so the relay does it once and the phone just blits.
6. **Server list instead of an icon rail/grid.** At 360 px, a list with 48 px icons keeps names and
   counts readable and scales to many servers.
7. **Swipe = rubber-band overscroll.** A horizontal pager or a draggable item per row would cost
   memory and touch handling on every row. One overscroll `Flickable` reads the pull, and only the
   touched row binds to it and slides; one icon at page level fills the gap.
8. **PyS60 is a pipe test, not a prototype UI.** QML's XHR proved enough to build the real client
   directly. The PyS60 script still gives the "prove the pipe in 2 minutes" moment without the SDK.
9. **Read markers live on the relay** and follow Discord's own read state, so the phone gets instant
   unread counts without asking Discord, and still agrees with your other devices.
10. **Demo mode** (`--demo`) for building and testing the UI without an account, a token, or any rate limits.
11. **The launcher loads QML from the memory card when present** (dev builds only), so you compile once and iterate by copying files.
12. **Your own account instead of a bot (owner's decision).** The brief said "bot token, never a user
    token". The owner overrode that to get DMs and all servers, accepting the ban risk above.
    Sign-in is by QR code (Discord's own remote-auth flow) so the token is never typed on the phone;
    `symrelay --set-token` on the server is the fallback.
13. **DMs are a pseudo-server** ("Direct Messages", id `0`) at the top of the server list, so the phone
    reuses the channel list and chat screens unchanged.

## Status

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:3acaacf692f3b992314168306778a611fe340291842011bd723a19d23b45e435 -->

| Milestone | State |
|---|---|
| M0 pipe | Done: relay `/health`, PyS60 pipe test (its JSON decoder is tested against live relay output) |
| M1 read + live | Done: relay is tested end to end (87 tests, incl. QR sign-in against a fake gateway, token sign-in, GIFs, voice via ffmpeg); QML written, untested on hardware |
| M2 send | Done: rate limit with 429, nonces, failure states |
| M3 comfort | Done: unread, mention tone, avatars/media, polish. Phone-only mute (7 Node tests), profile-aware tone, background pop-ups that open the chat, and Back hiding like Messaging (2 Node tests) written, untested on hardware |
| M4 packaging | Done: the `.sis` builds in CI on a Windows runner; each successful build of a `phone/` change on `main` becomes a [release](../../releases) (a newer push cancels an older build) |
| Direct mode | Built: in-app relay (`phone/qml/js/direct.js`) + native layer; 74 direct mode tests incl. render, emoji, server emoji, forward, GIF and voice parity with the relay. Not yet run on an N8 |
| Startup recovery | If the phone UI fails to load, the app shows the error and the path to the startup log when saved. Shared by both modes; protocol unchanged. |
| Quality plan D0–D3 (`quality/discord`, 2026-12-11) | D0 baseline docs done; D1 desktop UI harness (14 scenarios, rendered, PNGs in `dist/ui/`) done; D2 SHA-256 cert pinning + trust dialog + device check page compile-checked, rendered in harness, not verified on N8; D3 render fidelity (markdown headers/lists/subtext, embed thumbnails, read-only polls, sticker images, mark-as-unread via `POST /unread-from`) compile-checked + rendered (UI harness), not verified on N8. D4 threads/forums (routes, thread rows, ForumPage, parity tests, harness `thread`/`forum` scenarios) compile-checked + rendered (UI harness), not verified on N8. D5 attachments/media (`/attachment` download to `E:\\Downloads\\Symbiscord` with a 25 MiB cap and CDN allow-list, attachment rows, pinch-zoom image viewer, GIF quality setting, custom emoji as static PNG images, harness `media` scenario) compile-checked + rendered (UI harness), not verified on N8. D6 search/profiles/DMs (`GET /search` with its own 1-per-2 s bucket, `GET /user` profile card on avatar tap, `POST /dm/open`, harness `search`/`profile` scenarios) compile-checked + rendered (UI harness), not verified on N8. D7 notification sync + alerts (`/settings/mutes` read on bootstrap, `/settings/mute` write-back send-limited, quick-action ping banner with Open / Mark read / n-of-m, remind-about-mentions option, while-hidden polling normal/slow/off) compile-checked + rendered (UI harness), not verified on N8. D8 Opus spike: report in [docs/opus-spike.md](docs/opus-spike.md), host numbers only, N8 rows not measured. D9 health+polish (error catalogue `js/errors.js` + Diagnostics page, outbox 'N waiting to send' + retry all, light theme + font size (compact/cozy messages and a 12-hour clock added 2026-12-26), sign out and wipe, `/health` hygiene fields + `--mock` alias, `docs/PERFORMANCE.md` + huge-account test) compile-checked + rendered (UI harness), not verified on N8. Remaining: the deep splits of direct.js / Client.qml / ChatPage.qml (characterization tests green; the Node harness loads monoliths by name — see JOURNAL D9) |

The full phone suite has 136 Node tests, including the direct mode tests, setup behavior checks and the source guards (ES3 syntax, duplicate top-level names, qrc completeness).

<!-- /coderabbit-ai-generated:v1 -->

**Not verified on a real N8 yet:** everything under `phone/`. See the hardware checklist in
[phone/README.md](phone/README.md#things-that-only-hardware-can-confirm) and the owner-run results
table in [docs/HARDWARE.md](docs/HARDWARE.md). Baseline re-run on `quality/discord` (2026-12-09):
relay 87 pytest, phone 106 Node tests, native C `slim`/`ws` suites pass. After D3 (2026-12-11):
relay 93 pytest, phone 112 Node tests, harness 16 scenarios 0 errors (after D4). After D5
(2026-12-11): relay 95 pytest, phone 114 Node tests, harness 17 scenarios 0 errors. After D6
(2026-12-11): relay 96 pytest, phone 116 Node tests, harness 19 scenarios 0 errors. After D7 (2026-12-11): relay 97 pytest, phone 117 Node tests. After D9 (2026-12-11): relay 98 pytest, phone 121 Node tests, harness 19 scenarios 0 errors. After 2026-12-12 hygiene pass (`quality/continuous-all-apps`): relay 99 pytest (incl. SIGTERM clean-shutdown test) + ruff clean, phone 127 Node tests, harness 19 scenarios 0 errors. After the 2026-12-12 highlight-policy decision (`highlight.py`, mirrored in `direct.js`): relay 111 pytest (incl. `test_highlight.py` and the reply-to-mine end-to-end test), phone 131 Node tests (incl. the sourceSize guard and the end-to-end highlight-policy test), harness 19 scenarios 0 errors, ruff + `check_qml.sh` clean. After starting threads and writing forum posts from the phone (2026-12-25): relay 150 pytest, phone 134 Node tests, harness 19 scenarios 0 errors, `check_qml.sh` and qml4check clean.
 After the 2026-12-12 protocol-doc parity test (`test_protocol_doc.py`): relay 112 pytest, phone 131 Node tests, harness 19 scenarios 0 errors. After the 2026-12-12 `/typing` send-bucket guard: relay 122 pytest (incl. `test_typing_shares_send_rate_limit`, `test_react_and_delete_share_send_rate_limit`, `test_redact.py`), phone 131 Node tests, harness 19 scenarios 0 errors. After the 2026-12-12 fire-and-forget task guard (`Relay._spawn`): relay 128 pytest (incl. `test_spawn.py`), phone 133 Node tests, harness 19 scenarios 0 errors. After the 2026-12-12 `X-Content-Type-Options: nosniff` on every response: relay 132 pytest (incl. `test_qr_silent_gateway_expires_instead_of_hanging`), phone 133 Node tests, harness 19 scenarios 0 errors. After the 2026-12-25 Sentry privacy fix: relay 142 pytest (incl. `test_observability.py`).

**Status words used everywhere in this app:** *compile-checked* = the CI `.sis` build + `qml4check`
(Qt 4.8) compiled it; *rendered* = the desktop harness (`tools/uiharness/run.py`, Qt 6) drew the
screen with no QML error and saved a PNG to `dist/ui/`; *not verified on N8* = nothing under `phone/`
has run on the phone. The harness is not the phone: Belle theme, fonts and Qt 4.7 quirks differ;
it catches script errors, broken bindings, layout overlap and missing images.

## License

MIT. See [LICENSE](LICENSE). Vendored third-party code in `phone/3rdparty` keeps its own license.
