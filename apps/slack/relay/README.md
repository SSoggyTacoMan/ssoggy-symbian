# slackrelay: the Slack relay

Runs on any always-on machine on your home network (a Raspberry Pi, a NAS, a spare laptop). It
holds the Slack connection (modern TLS and a WebSocket, which Symbian Belle can't do) **signed in
as your own account** through Slack's web-client API, caches messages in SQLite, shrinks images
and emoji to the size the phone shows them, and serves plain HTTP + JSON to the N8.

Read the Terms of Service section in the [top-level README](../README.md#terms-of-service-and-risk-read-this)
first. Protocol: [`../docs/PROTOCOL.md`](../docs/PROTOCOL.md).

## 1. Try it without Slack (demo mode)

```bash
cd relay
uv venv && uv pip install -e '.[test]'     # or: python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/python -m slackrelay --demo
```

A fake workspace ("Nokia Nostalgia") with channels, sections, DMs, threads, custom emoji and
users who type, @mention you and react to what you send. The log prints the address to enter on
the phone (demo mode asks for a key only if `RELAY_KEY` is set). `DEMO_SEED=7 DEMO_AUTOPLAY=0` makes it repeatable and quiet (the UI harness
uses that).

## 2. Configure and run

```bash
cp .env.example .env
.venv/bin/python -m slackrelay
```

The relay has two modes:

- **Per-phone sign-in** (`RELAY_KEY` empty, the default). Nothing is typed but the address. The
  relay hands each phone a random secret, the phone saves it, and that person signs in to their
  own Slack. Sessions are saved encrypted with the phone's secret, messages are cached in memory
  only, and people never see each other.
- **One account behind a key** (`RELAY_KEY` set, 16+ characters). Everyone with the key uses the
  same Slack account:
  `python3 -c "import secrets; print(secrets.token_urlsafe(24))"`

| Variable | Default | What |
|---|---|---|
| `RELAY_KEY` | (empty) | Shared secret the phone sends as `X-Relay-Key`. Empty = per-phone sign-in. |
| `SLACK_WORKSPACES` | (any) | Workspaces allowed to sign in: domains (`acme` for acme.slack.com), team or enterprise ids, comma-separated |
| `RELAY_USERS_DIR` | `users` | Per-phone mode: the encrypted sessions. A session unused for 30 days is deleted. |
| `RELAY_MAX_USERS` | `25` | Per-phone mode: how many people may be signed in |
| `RELAY_PUBLIC_URL` | | Address a computer opens for the one-time sign-in page, if not the phone's |
| `RELAY_HOST` / `RELAY_PORT` | `0.0.0.0` / `8080` | Where to listen (your LAN only) |
| `RELAY_TOKEN_FILE` | `session.json` | Key mode: the Slack session, owner-only (`0600`) |
| `RELAY_DB` | `relay.db` | Key mode: message cache and read markers |
| `RELAY_MEDIA_CACHE` | `media-cache` | Key mode: shrunk images, avatars, emoji |
| `RELAY_MEDIA_DAYS` | `30` | Age limit for the on-disk media cache, swept hourly (`0` = keep forever) |
| `RELAY_EMOJI_DIR` | `emoji-png` | Optional standard emoji PNGs named by code point (Twemoji works) |
| `RELAY_EMOJI_FONT` | | Optional colour emoji font to draw standard emoji (Noto Color Emoji; Apple Color Emoji on a Mac) |
| `HIGHLIGHT_WORDS` | | Extra words that highlight a message, comma-separated |
| `SLACK_LIVE` | `auto` | `auto` (WebSocket, polling after 3 failures), `ws` or `poll` |
| `SEND_BURST` / `SEND_INTERVAL` | `4` / `1.5` | Send limiter: burst, then one per interval (s) |

Without an emoji folder or font, standard emoji show as small lettered tiles.

## 3. Sign in (one time)

Start the relay, open Symbslack on the N8 and enter the relay address (and the key, if the relay
asks for one). The sign-in page offers three ways; the session (`xoxc-` token and `d` cookie)
stays on the relay, never on the phone. In per-phone mode, signing in through a computer ends
with a 6-digit code on the computer that you type on the phone:

1. **Email code** (default): enter the workspace (`name` or `name.slack.com`), then your email.
   Slack emails you a code or link; type the code (or paste the link) on the phone. Two-factor
   PIN if your account has it.
2. **SSO**: for workspaces that require it. The phone shows the relay's address and a code. Open
   the address in a computer's browser and type the code; you sign in with your company
   there and paste the final `ul-slack://magic-login-sso/…` address into that page.
3. **Token** (fallback): in per-phone mode, paste a web-client session into the one-time page on
   a computer. With `RELAY_KEY` set you can also, on the relay machine, paste a web-client session at hidden prompts
   (nothing lands in your shell history), then restart the relay:

   ```bash
   .venv/bin/python -m slackrelay --set-token
   sudo systemctl restart symbslack
   ```

   Get the values from a browser signed in to Slack: the `xoxc-…` token from the web client's
   local storage and the `d` cookie for `slack.com`. Treat both like your password.

Sign out from the app (You → Sign out), or in key mode with `--sign-out`; both delete the saved
session.

## 4. Keep it running (Linux, systemd)

[`symbslack.service`](symbslack.service) is a ready unit: copy it to `/etc/systemd/system/`,
fix the paths and `User`, then `sudo systemctl enable --now symbslack`. Give the machine a fixed
LAN address (a DHCP reservation in your router) so the phone's saved address keeps working.

## Error reports to Sentry (optional)

Off unless `SENTRY_DSN` is set (in `.env` or the environment). Optional: `SENTRY_ENVIRONMENT`
(default `production`), `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` (0 to 1; default `0.1`, or
`1.0` when the environment is `development`).

Sent: the error and its stack trace, the route's pattern (`/auth/{code}`), warnings and errors from
the log, and the timing of one request in ten. Not sent: bodies, headers, cookies, query strings,
local variables, request addresses, client addresses, info lines and the command lines of programs
the relay starts. Text that is left goes through `slackrelay/redact.py`, which knows keys and tokens
but not prose: an exception that quotes a message would carry it, so don't put message text in
exceptions. `tests/test_observability.py` checks the real payload; run it after every `sentry-sdk`
update, because a new SDK version can collect something new by default.

An unhandled error in a request handler shows up under Sentry's **Logs**, not **Issues**: the
relay's own middleware answers `500 internal` and logs it before the SDK sees an exception.

## Tests

```bash
.venv/bin/python -m pytest -q           # unit, API, fake-Slack integration (relay/tests/fake_slack.py)
.venv/bin/ruff check slackrelay tests
```

## Security notes

- **The relay can act as you.** `session.json` (key mode) is your whole Slack account: keep the
  machine's login locked down and keep it, and `users/`, out of backups and git.
- **Per-phone mode trusts the relay's owner.** Saved sessions are unreadable without the phone's
  secret, but a running relay holds them in memory and sees every message.
- **Per-phone mode is open to whoever can reach it.** Set `SLACK_WORKSPACES` to limit it, and
  put TLS in front of a relay that others use.
- **Sign-in links can be abused for phishing.** Anyone can start a sign-in and send its one-time
  page to someone else. So in per-phone mode the computer ends on a 6-digit code that has to be
  typed on the phone: the sender gets nothing unless the other person also sends them that code,
  which the page tells them never to do.
- **Keep the relay on your home network.** It speaks plain HTTP; don't make it reachable from
  the internet.
- If you set a `RELAY_KEY`, make it long: anyone who has it can read and send as you.
- Logs redact `xoxc-`, `xoxd-`, `d=`, magic-link tokens and one-time sign-in codes
  (`slackrelay/redact.py`, tested).
- `/media` only proxies Slack file and avatar hosts, so it can't be used as a proxy into your
  network.
- Messages from the phone can't ping `@here`, `@channel` or `@everyone`.

## Files

| File | Role |
|---|---|
| `slackrelay/core.py` | The brain: cache, unread markers, send limiter, nonce de-dup, mention expansion |
| `slackrelay/hub.py` | Numbered event log the phone long-polls |
| `slackrelay/api.py` | HTTP routes, auth, error mapping |
| `slackrelay/slack_bridge.py` | Slack web-client API and WebSocket (or polling) → relay |
| `slackrelay/slack_http.py` | Requests with token + `d` cookie, Slack `429` handling |
| `slackrelay/slack_auth.py` | Sign-in: email code, two-factor, SSO hand-off page |
| `slackrelay/account.py` | Session file, workspace allowlist, sign-out |
| `slackrelay/users.py` | Per-phone mode: secrets, encrypted sessions, limits |
| `slackrelay/render.py` | Slack mrkdwn → Qt StyledText subset, mentions, emoji → shortcodes |
| `slackrelay/media.py` | Image fetch → small JPEG, letter avatars, emoji PNGs |
| `slackrelay/unread.py` | Unread and mention counts |
| `slackrelay/demo.py` | Fake Slack for UI work |
| `slackrelay/redact.py` | Token redaction for every log handler |
