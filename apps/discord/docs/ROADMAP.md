# Roadmap

Where Symbiscord is going. Move items between sections as they land, and add a line to
[JOURNAL.md](JOURNAL.md) when they do. "Unverified" means it is written and tested off the phone
but has not run on an N8.

## Now: get it onto the phone

(Trust/TLS and the device check landed on `quality/discord` 2026-12-09: SHA-256 relay pins with
a trust dialog, and a Device check page — rendered in the harness, untested on hardware.)

The code is ahead of the hardware. Nothing under `phone/` has run on an N8 yet. The desktop harness
(`tools/uiharness/run.py`, scenarios + screenshots in `dist/ui/`) renders every screen on Qt 6 and
fails CI on any QML error — that is "rendered", not hardware.

1. **CI `.sis` build: done 2026-12-26.** It had failed since 14 December (`pinning.h` on Qt 4.7's
   `subjectInfo`, then `HALData::EMemoryRAMFree` and two missing libraries). `tools/qt47check`
   now catches the Qt 4.7 kind of error without a Windows runner.
2. **Install ffmpeg on the relay server**, deploy the relay, and check `/health`.
3. **Hardware pass, relay mode**, using the checklist in [phone/README.md](../phone/README.md#things-that-only-hardware-can-confirm) and the results table [HARDWARE.md](HARDWARE.md):
   first-run mode probe, all three sign-in methods, live chat, unread badges, mention tone,
   photos, GIF picker and playback, voice record → send → play, swipe to reply / edit / go back, the split-screen keyboard.
4. **Hardware pass, direct mode** on Reborn CFW: TLS 1.2 to Discord and Tenor, the zlib gateway
   over WLAN and 3G, memory with a big account, the QR sign-in RSA timing.
5. Fix what the phone finds, then note in the README status table what is **verified**.

## Next: close the remaining gaps with the official app

- **Quality plan** [DISCORD-QUALITY-PLAN.md](../../../docs/quality-plans/DISCORD-QUALITY-PLAN.md):
  D0 baseline, D1 UI harness, D2 trust+TLS, D3 render fidelity (headers/lists, embed thumbs,
  polls read-only, stickers, mark-as-unread) done 2026-12-11 on `quality/discord`. Remaining:
  D4 threads/forums done, D5 attachments/media done, D6 search+profiles+DMs done,
  D7 notification sync + alerts done, D8 Opus spike report done (N8 rows not measured), D9 health+polish done (2026-12-11).

- **Several people on one relay**, safely: invites, a session secret per phone, tokens encrypted
  with a key only the phone holds. Built 2026-12-28 ([MULTI-USER.md](MULTI-USER.md)), off by default;
  not yet tried with real accounts or on an N8.

- **Threads and forum channels**: read + reply landed 2026-12-11 (quality plan D4). Starting a
  thread on a message and writing a forum post (with the tag you're filtering on) landed 2026-12-25;
  unverified on a real account and on the N8.
- **Files other than photos and recordings**: landed 2026-12-11 (quality plan D5) — any attachment shows as a name+size row, and tapping it downloads it through the relay (direct mode: from the CDN URL itself), ≤ 25 MiB, Discord CDN only, into
  `E:\Downloads\Symbiscord`.
- **Custom server emoji as small images** in messages landed 2026-12-11 (quality plan D5, static PNG via the `/media` proxy, max 8 per message). Reacting with a server's emoji works since 2026-12-06, picked by name; message stickers render as images since the quality plan's D3.
- **Image viewer** with pinch zoom and a **GIF quality** setting (Normal/Low) landed 2026-12-11 (quality plan D5).
- **Profiles**: landed 2026-12-11 (quality plan D6) — tap an avatar for name, status, roles,
  mutual servers and a "Message" button that opens the DM.
- **Search** landed 2026-12-11 (quality plan D6): channel search from the chat menu
  (`GET /search`, own rate bucket 1 per 2 s, no burst). Direct mode searches its local cache.
- **New DMs from the phone** landed 2026-12-11 (quality plan D6) via a profile's Message button
  (`POST /dm/open`, send-limited). **Friend requests are not built** (ban risk).
- **Notification settings synced with Discord**: landed 2026-12-11 (quality plan D7) — Discord's
  user-guild-settings mutes (guild + per-channel) are read on bootstrap and shown here, and muting
  on the phone writes back to Discord (send-limited). Phone-only mute landed 2026-12-07.
  Also D7: quick-action ping banner (Open / Mark read / "n of m"), remind-about-unread-mentions option
  (≤ 3, 5 min apart, default off), and a while-hidden polling setting (normal / slow / off).

## Later: polish and platform

- **Belle notification-shade entries and a status-bar icon** for unread mentions (a Symbian
  universal-indicator plug-in). The background pop-up (2026-12-07) is the first step.
- **Background battery budget**: Back now hides the app and the long-poll keeps running
  (2026-12-07). Measure the drain on the N8; if it's bad, poll slower while hidden.
- **Home-screen widget** (Belle's HS widget publishing API): latest pings on the home screen.
- **Opus in direct mode**: spike report written 2026-12-11 (quality plan D8, [docs/opus-spike.md](opus-spike.md)) — host-only numbers, **not measured on the N8**; build the bench for Symbian and fill rows O1–O3 there. Until then direct mode stays relay-only for real voice messages. A small Opus encoder/decoder in the native layer follows only if the spike passes. So direct mode can
  send and play real voice messages without the relay.
- **Compact/cozy** messages and a **12-hour clock**: landed 2026-12-26 (quality plan D9). Following
  the phone's theme ("System") is not built: it needs a look at Belle's themes on an N8.
- **Light theme** for daylight and a **font-size** setting: landed 2026-12-11 (quality plan D9; light flips the Belle platform style too, both apply on next start).
- **Signed `.sis`** (open signing), so stock firmware without an InstallServer patch can install it.

## Never

- Voice and video *calls*: the N8 can't carry them, and they would add more ban risk.
- Automation of any kind (auto-replies, scheduled sends, scraping). Symbiscord only does what
  you tap. That rule keeps the self-bot risk as low as it can be.

## Open decisions for the owner

- `ChatPage.swipeReplyAt` / `swipeEditAt` / `swipeBackAt`: how far a swipe must go (defaults
  40 / 110 / 70 in `contentX`, about 80 / 220 / 140 px of finger travel). Tune on the N8.
- `ChatPage.replyJumpPages`: how many pages of 40 older messages a reply tap may load to find
  the original (default: 5, so 200 messages).
- `SetupPage.chooseMode(found)`: which mode the first launch picks when both work (default: direct).
- `ChatPage.rankPeople(people, query, max)`: how `@` suggestions are ordered (default: names that
  start with what you typed, then names that contain it; most recent speaker first within each).
- `ChatPage.rankChannels(channels, query, max)`: how `#` suggestions are ordered (default: names
  that start with what you typed, then names that contain it; sidebar order within each).
- `mute.js pingAllowed(channelMuted, guildMuted, isDm)`: whether an @you in a muted server still
  makes a sound (default: no, muted means silent; Discord's own default lets it through, but on
  the phone server pings are only ever @you, so that would make muting a server do nothing).
- `MessageMenu.rankEmoji(uses, defaults, guild, max)`: which five emoji the reaction bar offers
  (default: your most used, ties by most recent, then 👍 ❤️ 😂 😮 😢).
- `Client.rankChats(rows)`: the order of the Chats tab (default: pings, then unread, then most
  recent activity, then Discord's DM order). `Client.chatOpensMax` / `chatOpenDays` (6 / 7):
  how many opened server channels stay in Chats, and for how long.
- `main.qml backAtHome()`: what Back on the home screen does (default: `"hide"`, like Messaging:
  the app keeps running and pings keep popping up; `"quit"` closes it as before).
- Whether photo and voice uploads stay on by default, given the account-flagging risk the README describes.
