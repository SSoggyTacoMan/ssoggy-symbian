# Symbslack

A Slack client for the Nokia N8 (Symbian Belle), in the family of Symbiscord and Symchat. A port of
[slacklet](https://github.com/scooterthedev/slacklet)'s features (Wear OS) to a Belle-native Qt
Quick 1.1 app, with a small relay on your home network doing the heavy lifting.

```mermaid
flowchart LR
  phone["N8: Symbslack (Qt Quick 1.1)<br/>plain HTTP + JSON"] -- "home Wi-Fi<br/>long-poll /events" --> relay["slackrelay (Python 3)<br/>signed in as you · SQLite cache<br/>mrkdwn · emoji · image shrinker"]
  relay -- "TLS + WebSocket<br/>(polling fallback)" --> slack["Slack web-client API"]
```

The phone stays thin and fast: the relay renders Slack's mrkdwn to the phone's text markup,
resolves mentions and permalinks, draws emoji and shrinks pictures, and keeps the TLS and
WebSocket work off the N8's 680 MHz CPU. On a Reborn CFW phone with TLS 1.2 there is also a
**direct mode** with no relay at all (beta, [DIRECT-MODE.md](docs/DIRECT-MODE.md)).

| Folder | What |
|---|---|
| [`relay/`](relay/README.md) | `slackrelay`: the Slack connection, cache, sign-in, demo mode |
| [`phone/`](phone/README.md) | The Symbian app (QML + a little C++) |
| [`docs/`](docs/) | [Protocol v2](docs/PROTOCOL.md), [what needs a live check](docs/VERIFY-LIVE.md), [roadmap](docs/ROADMAP.md), [direct mode](docs/DIRECT-MODE.md), [UI checklist](docs/UI-CHECKLIST.md), [hardware results](docs/HARDWARE.md), [performance budget](docs/PERFORMANCE.md) |
| [`tools/uiharness/`](tools/uiharness/run.py) | Runs the phone's real QML on a computer and screenshots every screen |
| [`pys60/`](pys60/symbslack_pipe.py) | PyS60 pipe test: phone → relay → Slack in two minutes, no SDK |

## Try it

1. **Relay, demo mode** (no Slack account needed):
   `cd relay && uv venv && uv pip install -e '.[test]' && .venv/bin/python -m slackrelay --demo`
2. **See the UI on a computer:** add `PySide6-Essentials` to `relay/.venv`, then
   `relay/.venv/bin/python tools/uiharness/run.py --scenario all` and open `dist/ui/`.
3. **On the N8:** build the `.sis` (the manual **Build .sis** workflow, or Qt SDK 1.2.1), install,
   enter the relay's address (or pick **Directly** on a Reborn CFW phone), sign in with
   Email code, SSO or a token. No key to type, unless the relay is locked with `RELAY_KEY`.
4. **Real Slack:** run the relay as a service ([relay/README.md](relay/README.md),
   `relay/symbslack.service`). Keep it on your LAN.

## Getting the token and `d` cookie

Only needed for the **Token** sign-in. The sign-in page the phone (or relay) serves shows the same
steps.

1. On a computer, open [app.slack.com](https://app.slack.com/) and sign in to your workspace in the
   browser (not the Slack app).
2. Open the developer tools: F12 (Mac: Cmd+Option+I).
3. Token: in the Console tab run this (type `allow pasting` first if the browser asks), then copy
   your workspace's `xoxc-` value:

   ```js
   Object.values(JSON.parse(localStorage.localConfig_v2).teams).map(t => t.name + ": " + t.token)
   ```

4. `d` cookie: Application tab (Firefox: Storage), Cookies, `https://app.slack.com`, the cookie
   named `d`: copy its whole value (`xoxd-…`).

Together they give full access to your account: don't share them. Signing out of that browser
session signs the phone out too.

## Features

- Your workspace like the Slack app: **Home** with your sidebar sections, an Unreads section,
  Threads and Mentions shortcuts, pull to refresh, and a long-press menu on every conversation
  (mark read or unread, mute, close a DM, copy link); **DMs** with previews and an All / Unread
  filter; **Activity** (mentions, thread replies, reactions) with filters; **You** (presence,
  pause notifications, alert kinds, text size, connection, sign out).
- **Chat:** day dividers, a "New" line at your first unread, grouped messages, Slack formatting,
  mention highlights, reaction chips, "N replies" rows, permalink quote cards, link and file
  cards, app messages, big emoji for emoji-only messages, typing, "N new messages" pill,
  skeletons while loading, swipe or `‹ ›` to the next channel.
- **Write:** a composer that grows to 4 lines, `@` people / `#` channel / `:` emoji suggestions,
  drafts per conversation, photos, edit and delete, reactions with a full picker (frequently
  used, categories, custom emoji, search; the ~450 common emoji ship inside the app, so it opens
  instantly and works offline), quick replies, threads with "Also send to #channel".
  Sends are optimistic, queue offline and retry safely.
- **Live:** WebSocket with automatic polling fallback, read state synced both ways, alerts for
  mentions, DMs and thread replies (tone, vibration, banner, and a popup while the app is in the
  background), Slack's Do Not Disturb respected.
- Search (messages, people, channels, files), channel info and pins, a full-screen image viewer
  with pinch zoom.

## Status (honest)

| Part | State |
|---|---|
| Relay, relay mode (Phase 1) | Feature-complete against the plan. 193 tests, incl. a fake Slack server, sign-in flows, 429 handling, render vectors, token redaction |
| Phone UI | Every screen built. Checked by 50 JS tests, the QML structure check and the desktop harness (65 screenshots in relay and direct mode at 360x640, again at 360x360 and in the light theme, 0 QML errors) |
| Real Slack | **Not tried yet.** Endpoint shapes come from slacklet; guesses are marked in [VERIFY-LIVE.md](docs/VERIFY-LIVE.md) |
| On an N8 | **Never run.** The C++ is only compiled by CI; see [phone/README.md](phone/README.md#things-that-only-hardware-can-confirm) |
| Direct mode (Phase 2) | **Built, never run on an N8.** Polling only, no photo upload yet. Tested in Node against a fake Slack and in the harness. See [DIRECT-MODE.md](docs/DIRECT-MODE.md) |
| CI | `tests` on every push (relay, phone JS, UI harness); `Build .sis` by hand |

Test counts (local run, 2026-12-12; relay 2026-12-25): relay **207 passed** (incl. `test_every_response_carries_nosniff`, `test_hub.py`, `test_events_longpoll_cap_answers_429`), phone JS **53 node tests** (incl. `emojipics.test.mjs` whole-table == disk == .qrc packaging check), `sh phone/tools/check_qml.sh` ok (now also guards lite-mode gating), UI harness 6 scenarios × 2 themes with **0 QML errors**.

**Reduce animation (Lite mode):** the You tab switch (default **on**) turns the status-pill pulse, sheet slide and skeleton pulse off; `check_qml.sh` keeps every animation gated. See [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

## Terms of Service and risk (read this)

- **Symbslack signs in as your own Slack account** through Slack's internal web-client API, as
  slacklet does. Slack's terms don't allow unofficial clients; your workspace admins can see the
  sessions, and the account may be signed out or flagged. The relay sends at human pace only and
  never automates anything.
- In relay mode the session (`xoxc-` token and `d` cookie) lives only on the relay: encrypted
  with a secret your phone holds, or (with `RELAY_KEY`) in an owner-only token file. It is never
  on the phone, in git or in logs (log output is redacted and tested for it). Whoever runs a relay
  can still read what passes through it, so use one you trust or run your own.
- In **direct mode** the session is stored on the phone, in the app's private settings database.
  On a custom firmware anyone who can read the phone's files can copy it. Signing out deletes it.
- The relay listens on your home network. **Do not forward its port on your router**; reach it
  over a VPN if you need it away from home. Without `RELAY_KEY` anyone who can reach the relay
  can sign in to their own Slack on it; `SLACK_WORKSPACES` limits which workspaces.
- If Slack ends the session (password change, admin sign-out), the relay deletes it and the phone
  goes back to the sign-in page.

## Credits

Emoji pictures bundled in the app (`phone/qml/emoji`) are [Noto Emoji](https://github.com/googlefonts/noto-emoji)
by Google, Apache License 2.0, made with `phone/tools/gen_emoji_pics.py`.

## License

[MIT](LICENSE). The bundled Noto Emoji pictures (Apache 2.0) and other third-party code keep their own licenses.
