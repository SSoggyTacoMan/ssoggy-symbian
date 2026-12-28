# symrelay: the Discord relay

Runs on any always-on machine (a VPS, a Raspberry Pi, a NAS). It holds the Discord connection
(TLS 1.3 + WebSocket gateway, which the phone can't do) **signed in as your own account**, caches
messages in SQLite and serves plain HTTP + JSON to the phone. Read the ban-risk section in the
[top-level README](../README.md#ban-risk-and-terms-of-service-read-this) first. Protocol: [`../docs/PROTOCOL.md`](../docs/PROTOCOL.md).

## 1. Try it without Discord (demo mode)

```bash
cd relay
uv venv && uv pip install -e .        # or: python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m symrelay --demo
```

Voice messages need **ffmpeg** on the relay (`sudo apt install ffmpeg`, `brew install ffmpeg`):
it turns Discord's Opus voice messages into MP3 for the phone, and the phone's recordings into
real voice messages. Without it everything else works and voice says why it can't.

You get two fake servers and two DMs with chatty fake users who type, @mention you and react to what you send.
Send `/fail` to see the failed-send state. The startup log prints the address for the phone.

## 2. Sign in (one time)

Start the relay (step 3), open Symbiscord on the N8 and enter the relay address + key. The app shows
a **QR code**. On your other phone: Discord app → your avatar → **Settings** → **Scan QR Code**, scan,
and tap **Log in**. The relay receives your token straight from Discord and saves it to
`RELAY_TOKEN_FILE` (default `account.token`, owner-only permissions). The token never reaches the N8.

No second phone? The sign-in page has two more tabs: **Token** (type or paste it on the N8) and
**Computer** (the N8 shows an address like `http://192.168.1.23:8686/482913`; open it on a computer
on the same WLAN and paste the token there). Either way the token goes to the relay once, is
checked with Discord, and is stored only here; the N8 keeps no copy.

Or paste the token on the server instead (hidden prompt, nothing in your shell history), then restart the relay:

```bash
.venv/bin/python -m symrelay --set-token
sudo systemctl restart symbiscord
```

Sign out from the app (Options → Sign out of Discord) or with `--sign-out`; both delete the token file.

## 3. Configure and run

```bash
cp .env.example .env
# fill in RELAY_KEY (python3 -c "import secrets; print(secrets.token_urlsafe(24))")
.venv/bin/python -m symrelay
```

The relay prints the address and port to enter on the phone. Run the tests with
`uv pip install -e '.[test]' && .venv/bin/python -m pytest`.

### Several people on one relay (optional)

If the relay has been used by just you, **sign out first** (from the phone, or `--sign-out`) and
remove any `DISCORD_TOKEN` line: your own token sits on disk in plain text, and the relay refuses
to start with several users while it does. Backups made before then still hold it (change your
Discord password if that matters).

Set `RELAY_USERS` in `.env` to the most accounts you want (5 is a sensible cap: each is its own
connection to Discord, about 50–150 MB) and restart. Other people's sign-ins need TLS: run the
relay on `RELAY_HOST=127.0.0.1` behind nginx ([deploy/README.md](deploy/README.md)). It refuses to
listen to the network in plain HTTP unless you set `RELAY_PLAIN_HTTP=1`. Then, for each person:

```bash
.venv/bin/python -m symrelay --invite      # K7QM-2XPD (single use, good for 24 hours)
```

They enter your relay's address and that code where the app asks for the relay key, then sign in
to their own Discord account. Each gets their own connection, unread marks and picture cache.
Their token is stored encrypted with a secret only their phone holds, so your disk and backups
can't be used to sign in as them. **You, who run the server, still could** while their account is
connected: tell them. What is and isn't protected: [MULTI-USER.md](../docs/MULTI-USER.md).

**Sign out** on any of a person's phones removes their account from the relay. An account no phone
has used for `RELAY_IDLE_DAYS` (30) is deleted; its token stays valid at Discord until they sign
out elsewhere or change their password. `users/audit.log` records sign-ins and sign-outs, by
anonymous id. Behind nginx, add `proxy_set_header X-Real-IP $remote_addr;` so wrong codes are
counted per phone.

### Automatic deploys

The owner's production relay updates itself when relay changes reach `main`: see
[deploy/README.md](deploy/README.md) for how, and the one-time setup.

### Keep it running (Linux / Raspberry Pi, systemd)

```ini
# /etc/systemd/system/symrelay.service
[Unit]
Description=Symbiscord relay
After=network-online.target

[Service]
WorkingDirectory=/home/pi/symbian-discord/relay
ExecStart=/home/pi/symbian-discord/relay/.venv/bin/python -m symrelay
Restart=always
User=pi

[Install]
WantedBy=multi-user.target
```

Then run `sudo systemctl enable --now symrelay`. Give the machine a fixed LAN IP (DHCP reservation in your router) so the phone's saved address keeps working.

### Error reports to Sentry (optional)

Off unless `SENTRY_DSN` is set (in `.env` or the environment). Optional: `SENTRY_ENVIRONMENT`
(default `production`), `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` (0 to 1; default `0.1`, or
`1.0` when the environment is `development`).

Sent: the error and its stack trace, the route's pattern (`/channels/{id}/messages`), warnings and
errors from the log, and the timing of one request in ten. Not sent: bodies, headers, cookies, query
strings, local variables, request addresses, client addresses, info lines and the command lines of
programs the relay starts. Text that is left goes through `symrelay/redact.py`, which knows keys and
tokens but not prose: an exception that quotes a message would carry it, so don't put message text
in exceptions. `tests/test_observability.py` checks the real payload; run it after every
`sentry-sdk` update, because a new SDK version can collect something new by default.

An unhandled error in a request handler shows up under Sentry's **Logs**, not **Issues**: the
relay's own middleware answers `500 internal` and logs it before the SDK sees an exception.

## Security notes

- **The relay can act as you.** Its token file is your whole Discord account: keep the server's
  login locked down, and back up nothing that contains `account.token`.
- **Never expose the relay's own port.** Bind it to `127.0.0.1` and put a TLS front end before it
  (the N8 can do TLS 1.0; the app pins the relay's certificate on first use).
- Set a long `RELAY_KEY`. Anyone who knows it can read and send as you.
- `/media` only proxies Discord CDN hosts, so it can't be abused as an open proxy into your network.
- The on-disk media cache is swept hourly: files older than `RELAY_MEDIA_DAYS` (default 30, `0` = keep forever) are deleted, so the cache cannot grow without bound.
- Phone sends can never ping `@everyone`/`@here`/roles.

## Files

| File | Role |
|---|---|
| `symrelay/core.py` | The brain: cache, unread markers, send limiter + nonce de-dup |
| `symrelay/hub.py` | Numbered event log the phone long-polls |
| `symrelay/api.py` | HTTP routes, auth, error mapping |
| `symrelay/discord_bridge.py` | discord.py-self client (your account, DMs, read state) → relay |
| `symrelay/account.py` | Sign-in state, token file, sign-out |
| `symrelay/remote_auth.py` | QR sign-in (Discord's remote-auth gateway) |
| `symrelay/demo.py` | Fake Discord for UI work |
| `symrelay/render.py` | Markdown → Qt StyledText subset, mentions, emoji → shortcodes |
| `symrelay/media.py` | CDN fetch → small JPEG, round avatars pre-baked |
| `symrelay/highlight.py` | **Your** mention rules: @you/@real-account, replies to you, role pings on your roles, `HIGHLIGHT_WORDS` whole-word; `@everyone` alone never pings |
