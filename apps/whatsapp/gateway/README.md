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

Wrong codes are capped at 5 per IP per 10 minutes and 30 per hour in total, so guessing one is hopeless.

`issue anna` still prints a long key (`bc_...`) for entering under **Settings → Server and key**. Other admin commands:

```bash
docker compose exec relay python -m belle_relay.admin list            # users, link state, sends today
docker compose exec relay python -m belle_relay.admin revoke anna     # cut the key off at once
docker compose exec relay python -m belle_relay.admin unlink anna     # log Anna's WhatsApp out of the gateway
docker compose exec relay python -m belle_relay.admin strikes         # recent rate-limit refusals
```

## 3. Put the app where phones can get it

Download `Symchat.sis` from the latest [release](../../../releases/latest) (every build of `main` makes one; branch builds leave a `Symchat-sis` artifact on their [build-sis run](../../../actions/workflows/build-sis.yml)), then:

```bash
docker compose cp Symchat.sis relay:/data/dl/Symchat.sis
```

On the phone, open the browser at `http://<server address>:8080/dl` and tap *Install Symchat*. The phone needs to allow self-signed apps (Settings → Application manager → Installation settings → Software installation: *All*; Reborn CFW allows this already).

## 4. Link on the phone

Open Symchat. The app's built-in server is `symchat.ssoggy.com` (`BELLE_DEFAULT_SERVER` in `client/app/src/version.h`; copies installed under its old name, `belle.ssoggy.com`, move over by themselves). To connect to your home server, open **Settings → Server and key**, enter its address with the port (for example, `192.168.1.10:8080`), and tap **Join**. If your server requires an invite, enter the invite code before tapping **Join**. The app then shows a QR code, or a pairing code under *Phone number*. On the modern phone that holds the WhatsApp account: Settings → Linked devices → Link a device, then scan, or choose *Link with phone number instead* and type the code.

Linking is each person's own decision about their own number. Read the ban-risk warning in the main README first.

## On a cloud server instead of at home

The phones then reach the relay over the internet, so put it behind HTTPS. Qt 4.7 on Belle speaks TLS 1.0 at most, so a dedicated port has to allow it:

1. In `.env`: `RELAY_BIND=127.0.0.1`, `RELAY_PORT=8090`, `RELAY_TLS=1`.
2. Make a self-signed certificate and use [nginx-belle-chat.conf](nginx-belle-chat.conf) (port 9445, TLS 1.0-1.2 on that port only):
   ```bash
   sudo mkdir -p /etc/nginx/belle-chat && cd /etc/nginx/belle-chat
   sudo openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=belle-chat-relay" -keyout relay.key -out relay.crt
   sudo openssl dhparam -out dhparam.pem 2048
   sudo openssl x509 -in relay.crt -noout -fingerprint -sha1    # compare with what the phone shows
   ```
3. Open TCP 9445 in the server's firewall and in the cloud provider's (on Oracle: the subnet's security list).

Phones use `https://<server>:9445`. The app trusts the certificate it sees on *Test connection* and from then on accepts only that one; the first six bytes of its fingerprint are shown there and in Settings.

## Send limits

The relay refuses sends that come too fast, per key: at least 3 s apart, bursts of 5 at most, 60 an hour, 300 a day. A refused send says how long to wait; a phone that comes back sooner three times within 10 minutes is paused for 15 minutes. The app waits as told, so normal chatting never gets paused. Messages only go to chats that already exist; there is no way to message new numbers, list contacts or broadcast.

## Updating

```bash
git pull
docker compose up -d --build
```

Keys, links and the message cache live in the `relay-data` and `openwa-data` volumes and survive updates.

`./deploy.sh` does the same with a lock, a health wait and a rollback if the new version comes up unhealthy.

## Auto-deploy from GitHub

[deploy-relay.yml](../.github/workflows/deploy-relay.yml) runs the relay tests on every push to `main` that touches `relay/` or the gateway, then SSHes into the server and runs `deploy.sh` with the commit. Only services whose image or config changed are recreated, so OpenWA and the linked WhatsApp sessions stay up across relay-only deploys.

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
