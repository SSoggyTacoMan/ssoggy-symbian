# Direct mode: the N8 talks to Slack itself

Status: **not started.** Symbslack runs in relay mode only. This page is the plan for Phase 2
(milestone M6 of the build plan), so nobody mistakes the idea for a feature.

## Why it would be worth it

Relay mode needs an always-on machine at home. On a Reborn CFW phone with the TLS 1.2 patch, the
app could call `slack.com` directly and need no server. It costs phone CPU and RAM (mrkdwn,
emoji and TLS on a 680 MHz ARM11) and puts the Slack session (`xoxc-` token + `d` cookie) on the
phone, where custom firmwares expose app storage.

## The shape (same as Symbiscord's direct mode)

```
relay mode:   QML ──HTTP/JSON──> slackrelay ──TLS──> slack.com
direct mode:  QML ──same calls, same JSON──> js/direct.js (in the app) ──TLS 1.2──> slack.com
```

The phone ⇄ relay protocol ([PROTOCOL.md](PROTOCOL.md)) is the seam: `DirectBackend.qml` answers
the same paths with the same JSON, so no screen changes.

## What has to be built

1. **Probe first.** A tiny `.sis` that tries TLS 1.2 to `slack.com`, a WebSocket to
   `wss-primary.slack.com`, and a request with a `Cookie` header from C++ (`XMLHttpRequest`
   forbids it). If any of these fails on Reborn, stop here.
2. **Native layer:** bring back Symbiscord's `native/` WebSocket client (without zlib-stream,
   Slack doesn't use it), `httpCustom` with response headers (for `Set-Cookie: d=` at sign-in),
   and an image provider for avatars, emoji and letter tiles.
3. **`js/direct.js`** (ES3): a port of `slack_bridge.py` (requests, unread merge, nonce dedup,
   history gaps, WebSocket tier A and polling tier B), `render.py` (mrkdwn → StyledText, tested
   byte-for-byte against the Python), emoji tables, rate limiting, sign-in by token paste and the
   on-phone email code flow.
4. **Tests:** `node --test phone/tests/` against a fake Slack (HTTP + WebSocket) in JS, render
   parity with the relay, token redaction.
5. **Setup:** a mode probe on first launch (`SetupPage`), with Direct as the default when both
   work, and the risk text about the session living on the phone.
