# Direct mode: the N8 talks to Slack itself

Status: **built, not yet run on an N8.** `js/direct.js` answers the whole relay protocol inside
the app, the Setup page offers it, and the C++ around it (session headers, image provider) is
written. It passes the Node tests and the UI harness (`--scenario direct`), but none of it has run
on real hardware, and the C++ is only compile-checked by the *Build .sis* CI job. Treat it as a
beta until the hardware checklist below has been ticked on a Reborn CFW phone.

## Why use it

Relay mode needs an always-on machine at home. On a Reborn CFW phone with the TLS 1.2 patch, the
app can call `slack.com` directly and needs no server. It costs phone CPU and RAM (mrkdwn, emoji
and TLS on a 680 MHz ARM11) and puts the Slack session (`xoxc-` token + `d` cookie) on the phone.

## The shape (same as Symbiscord's direct mode)

```
relay mode:   QML ──HTTP/JSON──> slackrelay ──TLS──> slack.com
direct mode:  QML ──same calls, same JSON──> js/direct.js (in the app) ──TLS 1.2──> slack.com
```

The phone ⇄ relay protocol ([PROTOCOL.md](PROTOCOL.md)) is the seam: no page knows which mode it
runs in.

| Piece | What it does |
|---|---|
| `qml/js/direct.js` | ES3 port of the relay: `slack_bridge.py`, `core.py`, `slack_http.py`, `slack_auth.py`, hub, store, unread merge, rate limits |
| `qml/js/render.js` | Port of `render.py`, tested byte for byte against the Python (`phone/tests/render_vectors.py`) |
| `qml/DirectBackend.qml` | Gives direct.js its environment: timers, `XMLHttpRequest`, a `direct_kv` table in the settings database |
| `Client.qml` | `mode` setting (`relay` / `direct`); `request()` and `mediaUrl()` go to the backend in direct mode |
| `SetupPage.qml` | "Through a relay" / "Directly" chips. Probes `https://slack.com/api/api.test` and suggests Direct when it answers (`chooseMode`, an owner decision point) |
| `pinning.h` | For `https://slack.com` and `*.slack.com` only: adds `Authorization`, `Cookie: d=` and the browser `User-Agent` (QML's XHR may not set Cookie or User-Agent), keeps Slack cookies out of the cookie jar, and catches the `d` cookie at sign-in |
| `native/pair.*` | Sign-in from a computer: while the sign-in page's pair view is open, serves one tiny web page on the phone's private Wi-Fi address (plain `http://ip:port`, random port). The token + `d` cookie, or the SSO `ul-slack://` address, are typed there and posted back; `LoginPage.qml` feeds them to `direct.js` like text typed on the phone |
| `native/imageprovider.*` | `image://symbslack/…`: shrunk avatars and files (allow-listed Slack hosts only), letter tiles, custom emoji |

## Where it differs from relay mode

| Feature | Relay | Direct |
|---|---|---|
| Live updates | WebSocket (tier A), polling fallback | Polling only (tier B): the open channel every 3 s, unread counts every 8 to 15 s, much slower in the background |
| Photo upload | Yes | No: the attach button is hidden (`Client.canUploadPhotos`) |
| Message cache | SQLite on the relay | In memory: history is fetched again after a restart. Read markers and users persist |
| Images | Shrunk by Pillow on the relay | Shrunk on the phone by the image provider, cached on disk (600 files) |
| Session | Only on the relay | On the phone (see the risk below) |

## What it does to stay light

- **Polling renders only what changed.** Each poll fetches the newest 30 messages but compares them
  with what was rendered last time (`rawSig`: text, edit time, reactions, files, reply counts), so
  an unchanged page costs one request and a string compare, no mrkdwn, no `users.info`.
- **Quiet channels poll slower.** 3 s while a channel is busy; after 45 s without a message, edit or
  reaction, every 6 s. Anything that changes brings the 3 s rhythm back.
- **Memory is bounded.** A channel keeps its newest ~300 messages; only the six most recently
  opened conversations keep that many, the rest are cut to 60 (`trimCold`).
- **Writes are rare.** Read markers are saved after 3 s; the users table (~100 KB) after 20 s.
- **It measures itself.** `stats()` in `direct.js` has poll and render counts and times; anything slower than
  150 ms is logged as `slow render` or `slow poll tick`. Read these first on the hardware run:
  `avgBuildMs` and `maxBuildMs` are what one message costs on the N8.

## Risk

In direct mode the Slack session (`xoxc-` token and `d` cookie) is stored in the app's private
settings database, and the network layer holds it in memory. On a custom firmware, anyone who can
read the phone's files can copy it and use your Slack account. Signing out deletes it from the
phone and ends the session at Slack. The Setup page says this before you switch.

## Signing in without typing on the phone

A Nokia keyboard is a poor place for a 100-character token. In direct mode the Token and SSO tabs
offer **Type it on a computer** / **Sign in on a computer**: the phone shows an address such as
`http://192.168.1.20:50123/K7Q2XD`; open it on a computer or another phone on the same Wi-Fi,
paste the token and `d` cookie (or finish SSO and paste the address it ends on), and the phone
carries on by itself.

- The phone listens only while that screen is open, only on its own private IPv4 address
  (192.168/16, 172.16/12, 10/8) and a random port, and drops peers outside those ranges.
- There is no code in the address (owner decision: less to type). Anyone on the same network who
  finds the port while the page is open can use it. It closes after ten minutes, on success, on
  leaving the page, and on Back. A POST sent by another web site is refused (`Origin` check).
- Whatever the page receives is held until the owner taps "Yes, sign in" on the phone, so another
  device on the network can't sign the phone in to an account of its choosing.
- The SSO link on the page asks Slack for a new sign-in request on every click: a SAML request
  can only be used once, and reusing it fails with "AuthnRequest has already been processed".
- The page is **plain HTTP**: Qt 4.7 on Symbian can't serve a certificate a browser would trust, so
  the session crosses the Wi-Fi unencrypted. Use it on a home network. The sign-in screen and the
  page both say so; "Type it on the phone instead" is always there.
- The session is not stored by the page; it ends up in the same place as a typed one (the app's
  settings database) and nothing is logged.
- Relay mode is unchanged: its `/auth/<code>` page already does this on the relay.

## Hardware checklist (Reborn CFW, TLS 1.2 patch)

1. Setup → Directly: the probe says "This phone can reach Slack securely".
2. Sign in by email code, by SSO in the phone's browser (paste the `ul-slack://` address it ends on), and by pasted token + `d` cookie. Restart the app: still signed in.
3. Home lists channels and DMs with avatars; unread badges match Slack on a computer.
4. Open a channel: history shows; scrolling up loads older messages.
5. Send, edit, delete, react. Another client sees each change within a few seconds.
6. A message from another client appears within about 5 s while the channel is open.
7. Custom emoji and avatars draw; a non-Slack image URL does not load (allow list).
8. Sign out, then Setup → Directly: it asks for a sign-in again.
9. Token tab → Type it on a computer: the address opens on a laptop on the same Wi-Fi; pasting a token + `d` cookie there signs the phone in. A wrong token shows Slack's error on the phone and the page still works. Check the address is reachable (a mobile-data 10.x address is not) and that the page stops listening after signing in.
10. On an SSO-only workspace the Email tab is gone and the sign-in opens on SSO; SSO → Sign in on a computer finishes the same way.

## Still to build

- WebSocket tier A (`wss-primary.slack.com`) for faster live updates and less battery use.
- Photo upload from the phone (`files.getUploadURLExternal`).
