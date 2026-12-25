# Server setup: gateway + relay

Run this on a machine on your home network that stays on (a mini PC, NAS or old laptop). You need Docker with the compose plugin and a few hundred MB of free RAM: the gateway uses the browser-free Baileys engine by default.

Two containers start:

- **openwa**: the WhatsApp gateway. Listens on `127.0.0.1:2785` only, so nothing outside the server can reach it.
- **relay**: what the phones talk to. Listens on port 8080 on your LAN. It holds the keys, the send limits, the message cache and the media conversion. Each friend gets their own WhatsApp session inside the gateway.

Do **not** forward port 8080 (or 2785) on your router. The phones connect over your home Wi-Fi.

## 1. Start it

```bash
cd gateway
cp .env.example .env
sed -i "s/change-me/$(openssl rand -hex 32)/" .env     # macOS: sed -i ''
docker compose up -d --build
docker compose ps                                      # wait until both say (healthy), ~30-60 s
curl -s http://127.0.0.1:8080/health                   # {"ok":true,...}
```

If `openwa` keeps restarting, run `docker compose logs openwa`. OpenWA refuses to start when `API_MASTER_KEY` is still `change-me` or shorter than 32 characters.

To listen on one LAN address only, set `RELAY_BIND=192.168.1.10` in `.env`.

## 2. Let phones in

Nothing to do: a freshly installed app joins by itself and opens straight on the QR code. Anyone who has the app and can reach your server can link a number on it, so self-service sign-ups are capped at 3 new phones per IP per day and 10 per hour overall. A sign-up that never links is removed after a day. `RELAY_MAX_USERS` sets the active user threshold for self-service sign-ups (default 25). Existing invited users count toward it. At the threshold, new self-service sign-ups are blocked, and invites can still be redeemed.

**Private server instead:** set `RELAY_SIGNUP=invite` in `.env` and `docker compose up -d`. Phones then need an invite code:

```bash
docker compose exec relay python -m belle_relay.admin invite anna
```

This prints a 9-digit code that works once and expires after 7 days. Give it to Anna in person. She enters it in **Settings → Server and key** along with the home server address; the app swaps it for her personal key, which never leaves the phone. Running `invite` again for someone who already exists sets up a new phone for them, and their old key stops working. Invite codes also work on an open server (Settings > Server and key), for example to move an existing account to a new phone.

**No code at hand?** On the Welcome screen the phone offers *Pair this phone instead* and shows a code like `ABCD-EFGH`. Run `docker compose exec relay python -m belle_relay.admin approve ABCD-EFGH anna` (or leave out the name for a new one); the phone joins within a few seconds. `admin pairs` lists open requests. Codes last 15 minutes, 5 per address per hour.

Wrong codes are capped at 5 per IP per 10 minutes and 30 per hour in total, so guessing one is hopeless.

`issue anna` still prints a long key (`bc_...`) for entering under **Settings → Server and key**. Other admin commands:

```bash
docker compose exec relay python -m belle_relay.admin list            # users, link state, sends today
docker compose exec relay python -m belle_relay.admin revoke anna     # cut the key off at once
docker compose exec relay python -m belle_relay.admin unlink anna     # log Anna's WhatsApp out of the gateway
docker compose exec relay python -m belle_relay.admin strikes         # recent rate-limit refusals
```

## 3. Put the app where phones can get it

Download `Symchat.sis` from the latest [release](../../../releases/latest) (every build of `main` makes one; branch builds leave a `Symchat-sis` artifact on their [whatsapp-build-sis run](../../../actions/workflows/whatsapp-build-sis.yml)), then:

```bash
docker compose cp Symchat.sis relay:/data/dl/Symchat.sis
```

On the phone, open the browser at `http://<server address>:8080/dl` and tap *Install Symchat*. The phone needs to allow self-signed apps (Settings → Application manager → Installation settings → Software installation: *All*; Reborn CFW allows this already).

## 4. Link on the phone

Open Symchat. The app's built-in server is `symchat.ssoggy.com` (`BELLE_DEFAULT_SERVER` in `client/app/src/version.h`; copies that saved its old name, `belle.ssoggy.com`, move over to it on start, before their first request, so the old name no longer needs to resolve). To connect to your home server, open **Settings → Server and key**, enter its address with the port (for example, `192.168.1.10:8080`), and tap **Join**. If your server requires an invite, enter the invite code before tapping **Join**. The app then shows a QR code, or a pairing code under *Phone number*. On the modern phone that holds the WhatsApp account: Settings → Linked devices → Link a device, then scan, or choose *Link with phone number instead* and type the code.

Linking is each person's own decision about their own number. Read the ban-risk warning in the main README first.

## On a cloud server instead of at home

The phones then reach the relay over the internet, so put it behind HTTPS. Qt 4.7 on Belle speaks TLS 1.0 at most, so a dedicated port has to allow it:

1. In `.env`: `RELAY_BIND=127.0.0.1`, `RELAY_PORT=8090`, `RELAY_TLS=1`.
2. Make a self-signed certificate and use [nginx-belle-chat.conf](nginx-belle-chat.conf) (port 9445, TLS 1.0-1.2 on that port only):
   ```bash
   sudo mkdir -p /etc/nginx/belle-chat && cd /etc/nginx/belle-chat
   sudo openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=symchat-relay" -keyout relay.key -out relay.crt
   sudo openssl dhparam -out dhparam.pem 2048
   sudo openssl x509 -in relay.crt -noout -fingerprint -sha256  # compare with what the phone shows
   ```
3. Open TCP 9445 in the server's firewall and in the cloud provider's (on Oracle: the subnet's security list).

Phones use `https://<server>:9445`. The app trusts the certificate it sees on *Test connection* and from then on accepts only that one; the start of its SHA-256 fingerprint is shown there and in Settings → Certificate. A phone that meets an unpinned certificate elsewhere asks first ("Trust this server?", full fingerprint); a different certificate from the pinned one is refused with a warning until the user taps Forget. Phones that pinned the older SHA-1 fingerprint move to SHA-256 by themselves on the next connection.

The pin is the certificate itself (SHA-256 of its DER bytes, `relay.cpp` `RelayNam::onSslErrors` calling `Config::acceptCertificate`), and the name inside it is not checked against the address: the `CN` is a label for people. A relay that moves to another name therefore keeps its pin and needs no new certificate, and a certificate made under an older name (the built-in server's own says `belle-chat-relay`) keeps working under the current one. Only replacing the certificate file makes phones ask again.

**Plain http (port 8080):** phones on proto 2 sign every request, so the key itself never crosses the network after joining. To refuse the plain key header altogether set `RELAY_HTTP_AUTH=signed` in `.env` (older app builds then stop working on http).

## Send limits

The relay refuses sends that come too fast, per key: at least 3 s apart, bursts of 5 at most, 60 an hour, 300 a day. A refused send says how long to wait; a phone that comes back sooner three times within 10 minutes is paused for 15 minutes. The app waits as told, so normal chatting never gets paused. Messages only go to chats that already exist; there is no way to message new numbers, list contacts or broadcast.

## Pausing sends and watching for trouble

WhatsApp bans numbers that behave like bots. The relay cannot see a ban coming, but it notices the signs and gives you two brakes. All of these are `docker compose exec relay python -m belle_relay.admin <command>`:

| Command | What it does |
|---|---|
| `status` | relay and OpenWA versions, ffmpeg, uptime, send switch, database and media size, free disk, and per user: link state, last webhook, sends in 24 h, warnings. No keys or numbers in it: safe to paste into an issue. |
| `watch [name]` | per user: sends, refused sends, disconnects in 24 h, logouts in 7 days, and plain-language warnings (any logout; 5+ disconnects or 20+ refused sends in a day; 80% of the daily cap). |
| `sends off` / `sends on` | the kill switch: every send from every phone is refused at once (`429`, reason `paused`), no restart. Phones keep their messages queued and show *Sending paused by the server*; reading, receiving and linking keep working. |
| `slow <name> on\|off` | slow mode for one number: sends at least 10 s apart, 20 an hour, 100 a day (instead of 3 s, 60, 300). |

`RELAY_SENDS=off` in `.env` pauses sending from the start, for example while you investigate after a restart; the CLI cannot switch it back on while that is set. The default is on.

Link previews: the relay opens the first link of a new text message to show a title and picture, so the phone never does. That means the sites see the server's address, not the phone's. `RELAY_PREVIEWS=off` in `.env` turns this off; `RELAY_PREVIEW_HOSTS=youtube.com,wikipedia.org` limits it to those sites. Links to private or local addresses are never opened either way.

When `watch` shows *WhatsApp ended the session*: stop sending (`sends off`), open WhatsApp on the owner's phone and look for a warning or a ban notice before linking again.

## Backups

```bash
docker compose exec relay python -m belle_relay.admin backup /data/backup/relay-$(date +%F).db
docker compose cp relay:/data/backup ./backup
```

The copy is consistent while the relay runs (SQLite's online backup). Add `--slim` to leave out the message cache and event log (the relay fetches history again), `--media` to also write the cached pictures and voice notes as `<file>.media.tar.gz`. The file holds key *hashes* (not keys) and each user's webhook secret: keep it like `.env`, it is written readable by its owner only.

Restore: `docker compose stop relay`, copy the backup over `relay.db` in the `relay-data` volume (and remove `relay.db-wal` and `relay.db-shm` next to it), `docker compose start relay`. Phones keep their keys. If OpenWA's own volume (`openwa-data`) was lost too, every user links again with a QR code.

On `docker stop` the relay folds its write-ahead log into `relay.db`, so a plain copy of the volume taken while it is stopped is also complete.

## Other settings

Rarely needed; all go in `.env`.

| Setting | Default | What it does |
|---|---|---|
| `RELAY_POLL_TIMEOUT` | `25` | Seconds a phone's long-poll waits for news before an empty answer. Phones back off to 60 s when idle by themselves. |
| `RELAY_ACCESS_LOG` | `0` | `1` logs every request line. Off by default: request paths carry chat ids, which are phone numbers. Switch it on only while debugging, then off again. |
| `RELAY_TRUST_PROXY` | follows `RELAY_TLS` | Believe `X-Real-IP` from the nginx in front (for the sign-up and pairing limits). Leave it unset unless you run your own proxy. |
| `RELAY_MEDIA_DAYS` | `30` | Cached pictures, voice notes, videos and documents are removed this many days after the relay stored them (checked hourly). A phone that asks again gets a fresh copy from the gateway; if WhatsApp no longer has it, the answer is *Expired: open it on your main phone*. `0` keeps everything, and the disk then grows without limit. |
| `RELAY_RECORD_DIR` | unset | Writes every gateway reply, redacted, for the first real-account check ([docs/VERIFY-LIVE.md](../docs/VERIFY-LIVE.md)). Leave unset in normal use. |

### Error reports to Sentry (optional)

Off unless `SENTRY_DSN` is set for the relay container. `docker-compose.yml` doesn't pass it on
today: add `- SENTRY_DSN=${SENTRY_DSN:-}` under the relay's `environment:` and set it in `.env`.
Optional: `SENTRY_ENVIRONMENT` (default `production`), `SENTRY_RELEASE`, `SENTRY_TRACES_SAMPLE_RATE`
(0 to 1; default `0.1`, or `1.0` when the environment is `development`).

Sent: the error and its stack trace, the route's pattern (`/chats/{chat}/read`), warnings and errors
from the log, and the timing of one request in ten. Not sent: bodies, headers, cookies, query
strings, local variables, request addresses, client addresses, info lines and the command lines of
programs the relay starts. Text that is left goes through `belle_relay/redact.py` (phone numbers,
keys), which doesn't know prose: an exception that quotes a message would carry it, so don't put
message text in exceptions. `tests/test_observability.py` checks the real payload; run it after
every `sentry-sdk` update, because a new SDK version can collect something new by default.

### What the relay keeps

What the relay keeps per user, besides keys and the message cache: stars (*Starred messages* on the phone live only on
the relay, never on WhatsApp, and are in backups), shrunk copies of pictures in four sizes (160, 320, 640 px for the
chat, 1280 px when a phone saves a photo), converted voice notes and 360p videos. None of them carry the original's location data. Media files go when
their message is deleted or unsent, and after `RELAY_MEDIA_DAYS` days. The shared emoji pictures have their own cap
and stay. (`admin backup --slim` leaves media out.)

## Logs

Both containers log to stdout. Docker keeps those logs without a size limit unless told otherwise; on a small server set a limit once, either for all containers in `/etc/docker/daemon.json` (then restart Docker):

```json
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
```

or per service in `docker-compose.yml` with `logging: {driver: json-file, options: {max-size: "10m", max-file: "3"}}`. The relay never logs message text, keys or full phone numbers (numbers are cut to their first and last two digits).

## Updating

```bash
git pull
docker compose up -d --build
```

Keys, links and the message cache live in the `relay-data` and `openwa-data` volumes and survive updates.

`./deploy.sh` does the same with a lock, a health wait and a rollback if the new version comes up unhealthy.

### Updating OpenWA

OpenWA is pinned (`OPENWA_TAG` in `.env`, default in `docker-compose.yml`). WhatsApp changes its protocol often; a new OpenWA can fix a broken link or break a working one, so move one step at a time:

1. Read the OpenWA release notes between the current and the new tag: look for changed webhook events, renamed fields, engine changes and anything about sessions or logouts.
2. Back up first (`admin backup`, and a copy of the `openwa-data` volume with both containers stopped).
3. In a checkout: set the new tag, run `cd relay && python -m pytest -q` (the isolation suite runs with it). The fake gateway only knows the shapes we recorded, so a green run says the relay is unchanged, not that OpenWA is.
4. On the server: `OPENWA_TAG=<new> docker compose up -d openwa`, then `admin status` (gateway version) and `admin watch`.
5. Run the live checklist in [docs/VERIFY-LIVE.md](../docs/VERIFY-LIVE.md) from the top, with recording on (step 0), and refresh the fixtures from the recording.
6. Roll back if a row fails: put the old tag back and `docker compose up -d openwa`. Whether linked sessions survive a downgrade is not verified; if one does not, the user links again.

## Auto-deploy from GitHub

[whatsapp-deploy-relay.yml](../../../.github/workflows/whatsapp-deploy-relay.yml) runs the relay tests on every push to `main` that touches `relay/` or the gateway, then SSHes into the server and runs `deploy.sh` with the commit. Only services whose image or config changed are recreated, so OpenWA and the linked WhatsApp sessions stay up across relay-only deploys.

One-time setup, assuming the checkout lives in `~/belle-chat` on the server:

1. Make a key for CI only (on your own machine):
   ```bash
   ssh-keygen -t ed25519 -N '' -C belle-relay-deploy -f belle-deploy
   ```
2. On the server, append `belle-deploy.pub` to `~/.ssh/authorized_keys`, pinned to the script, so the key can do nothing but deploy a commit that is already on `origin/main`:
   ```
   command="/home/ubuntu/belle-chat/gateway/deploy.sh",restrict ssh-ed25519 AAAA... belle-relay-deploy
   ```
3. Add the secrets to a GitHub environment named `a1` (Settings → Environments; add required reviewers there if you want to approve each deploy):
   ```bash
   gh secret set A1_SSH_KEY --env a1 < belle-deploy
   gh secret set A1_HOST --env a1 --body <server address>
   ssh-keyscan -t ed25519 <server address> | gh secret set A1_KNOWN_HOSTS --env a1
   rm belle-deploy belle-deploy.pub
   ```
   Check the scanned host key against `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the server.

Run it by hand from the Actions tab (*deploy-relay → Run workflow*). The server checkout must stay clean: `deploy.sh` only fast-forwards, so a hand edit there makes the deploy fail instead of being overwritten.
