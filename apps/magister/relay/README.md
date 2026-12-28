# symmagister-relay

This page is about a relay of your own; the public one is in [`deploy/README.md`](deploy/README.md).

Runs on a computer that is always on at home (a Raspberry Pi, a NAS, an old laptop). It holds one Magister login and
serves it to paired phones. Protocol: [`../docs/PROTOCOL.md`](../docs/PROTOCOL.md).

**Not tried with a real account yet.** The first run is [`../docs/VERIFY-LIVE.md`](../docs/VERIFY-LIVE.md).

## 1. Set up

```sh
cd relay
uv sync                         # or: python3 -m venv .venv && .venv/bin/pip install -e .
umask 077
printf 'SYMMAGISTER_SECRET_KEY=%s\nSYMMAGISTER_RELAY_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 12)" > .env
.venv/bin/python -m symmagister_relay
```

Settings come from the environment, and from `.env` in the folder you start it in. `--local` listens on this computer
only, `--demo` serves a made-up school, `--port` does what it says.

| Variable | Default | What |
|---|---|---|
| `SYMMAGISTER_SECRET_KEY` | | Encrypts the Magister tokens in the database. Without it the relay only starts with `--local`, or with the next one |
| `SYMMAGISTER_ALLOW_PLAINTEXT` | | `1` = accept unencrypted tokens |
| `SYMMAGISTER_RELAY_KEY` | new at every start, printed | Opens the relay page |
| `SYMMAGISTER_HOST` / `SYMMAGISTER_PORT` | `0.0.0.0` / `8787` | Where to listen |
| `SYMMAGISTER_DATA_DIR` | `~/.local/share/symmagister` | The database (`0600`) |
| `SYMMAGISTER_OPEN` | | `1` = the public relay: phones make their own account, without a code. Only on `127.0.0.1`, behind HTTPS |
| `SYMMAGISTER_PUBLIC_URL` | | The address the phone shows for signing in on a computer. Needed with the previous one |
| `SYMMAGISTER_MAX_ACCOUNTS`, `SYMMAGISTER_REGISTER_PER_DAY`, `SYMMAGISTER_IDLE_DAYS` | `100`, `10`, `90` | Public relay: accounts in total, new ones per address per day, days without use before removal |
| `SYMMAGISTER_POLL_SECONDS` | `600` | How often to look for news while a phone is active |
| `SYMMAGISTER_CACHE_TTL` | per list | Seconds; one value for everything, for debugging |
| `SYMMAGISTER_FAKE_UPSTREAM` | | Address of `tests/fixtures/fake_magister.py`, for development |
| `MAGISTER_CLIENT_ID`, `MAGISTER_REDIRECT_URI`, `MAGISTER_SCOPES` | those of Magister's app | OAuth settings |
| `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` | off | Error reports. No bodies, searches, headers or variables are sent |

Losing or changing `SYMMAGISTER_SECRET_KEY` only means signing in again.

## 2. Sign in (once)

Open `http://<relay>:8787/` in a computer's browser and enter the relay key. **Inloggen bij Magister** gives a link to
Magister's own login page. Use Chrome, Edge or Firefox, and open the Console (F12) in that tab before
you sign in. Afterwards the page seems stuck: that is right. The Console has a line with `m6loapp://oauth2redirect/`; copy
all of it and paste it into the relay page.

The relay key and that line cross your network unencrypted. On a network you don't trust, open the page on the relay's
own machine, or through `ssh -L 8787:127.0.0.1:8787 <relay>`.

## 3. Pair a phone

**Nieuwe koppelcode** on the page, or `.venv/bin/python -m symmagister_relay --pair` next to the running relay, gives six
digits for the phone. They work once, for five minutes. Remove a phone on the same page.

## 4. Keep it running

[`deploy/symmagister.service`](deploy/symmagister.service) is a systemd unit; [`deploy/README.md`](deploy/README.md) has the
steps. Give the machine a fixed address in your router.

## Security

- **The database is your Magister account.** Tokens are encrypted; cached grades and messages are not. Keep the file and
  `.env` out of backups you share.
- Phones get a random token each; only its hash is stored. The relay key and codes can be guessed five times per ten minutes.
- The relay speaks plain HTTP and belongs on your home network or a VPN. Never forward its port on your router.
- **Account verwijderen** on the page wipes the tokens and everything cached. Magister itself keeps the session until it
  runs out; changing your password there is the way to cut it off (not verified: `VERIFY-LIVE.md` R2).

## Development

```sh
uv sync --extra dev
.venv/bin/python -m pytest -q
.venv/bin/ruff check symmagister_relay tests
```

By hand against the fake Magister, with the real sign-in flow (the "browser" is `curl`):

```sh
.venv/bin/python tests/fixtures/fake_magister.py --port 8799 &
SYMMAGISTER_FAKE_UPSTREAM=http://127.0.0.1:8799 .venv/bin/python -m symmagister_relay --local
```

Start a login on the page, run `curl -si '<the login link>' | grep Location`, and paste what it says.

| File | What |
|---|---|
| `web.py`, `pages.py` | Routes; the operator's page |
| `service.py` | What each request means: cache, background fetches, news |
| `magister.py`, `auth.py` | Everything that goes to Magister; signing in and refreshing |
| `normalize.py`, `sanitize.py` | Magister's JSON and HTML to the phone's |
| `events.py`, `pairing.py`, `store.py` | Long-poll and news; codes, tokens and the relay key; SQLite |
| `demo.py` | The made-up school |
