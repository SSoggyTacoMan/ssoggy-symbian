# Running the relay on a server

The relay can run on an always-on Linux server instead of your computer.
The phone then connects over the internet instead of your home WLAN.

**Security:** the phone talks to the relay over HTTPS on port 8801. The
relay makes its own certificate on first start (in
`~/.config/symspot/tls/`); the phone shows its fingerprint while pairing
and pins it, so compare it with the one on the setup page. Plain HTTP
(port 8800) stays for the setup page and the LAN: don't open it to the
internet.

You set it up from any computer's browser on its **setup site**, such as
`https://symspot.example.com`: nginx in front of the relay gives it a real
certificate. Only you get in: the first browser opens a one-time claim link
from the relay's log, and later browsers get a code from a paired phone.

The phone needs TLS 1.0 or newer in its Qt (Reborn CFW has TLS 1.2). It
talks to the relay directly on port 8801, not through nginx, so it doesn't
need TLS 1.2 or today's certificate authorities.

## Install (Ubuntu 24.04, user `ubuntu`)

```sh
sudo apt-get install -y rustup build-essential pkg-config ffmpeg git python3-venv
rustup default stable
# librespot, with only what a headless relay needs (its audio goes to a pipe)
cargo install librespot --version 0.8.0 --locked \
    --no-default-features --features rustls-tls-webpki-roots,with-libmdns

git clone https://github.com/SSoggyTacoMan/symspot.git ~/symspot
python3 -m venv ~/symspot/.venv
~/symspot/.venv/bin/pip install -e ~/symspot/relay

sudo cp ~/symspot/relay/deploy/symspot-relay.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now symspot-relay
journalctl -u symspot-relay -f      # its log
```

## Setup site

1. A DNS **A record** for a name such as `symspot.example.com` → the
   server's address. On Cloudflare make it *DNS only* (grey cloud): the phone
   connects to port 8801 on the same name, which Cloudflare's proxy doesn't
   pass.
2. nginx and a certificate (ports 80 and 443 open):

   ```sh
   sudo apt-get install -y nginx certbot python3-certbot-nginx
   sudo cp ~/symspot/relay/deploy/nginx-symspot.conf /etc/nginx/sites-available/symspot.conf
   sudo nano /etc/nginx/sites-available/symspot.conf        # server_name
   sudo ln -s /etc/nginx/sites-available/symspot.conf /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   sudo certbot --nginx -d symspot.example.com --redirect
   ```

3. Tell the relay its address, and restart it:

   ```sh
   sudo systemctl edit symspot-relay
   #   [Service]
   #   Environment=SYMSPOT_PUBLIC_URL=https://symspot.example.com
   sudo systemctl restart symspot-relay
   journalctl -u symspot-relay -n 30 | grep claim
   ```

4. Open the **claim link** from the log (`https://symspot.example.com/claim/…`)
   once: that browser is now yours. The link then stops working. Lost it, or
   want to sign every browser out?
   `~/symspot/.venv/bin/python -m symspot_relay --reset-owner` prints a new one.
5. On the site: register your Spotify app with redirect URI
   `https://symspot.example.com/login`, sign in, approve playback. If
   playback asks you to sign in with Spotify again, Spotify then sends your
   browser to a `http://127.0.0.1:5588/login?code=…` page that won't load:
   paste that address into the box on the site.

To sign in another computer later: on the phone, **Settings → Sign in on a
computer** shows a code (valid once, for ten minutes).

## Firewall

Two layers on Oracle Cloud: the VCN's security list (in the web console:
Networking → your VCN → Security Lists → Add Ingress Rule, TCP 8801) and the
server's own iptables, before its final REJECT rule:

```sh
sudo iptables -I INPUT 5 -p tcp --dport 8801 -j ACCEPT
sudo netfilter-persistent save
```

Add `-s YOUR.HOME.IP.0/24` (and the same source in the VCN rule) to let only
your home in. To check from the server that HTTPS answers, and with which
TLS versions:

```sh
curl -sk https://127.0.0.1:8801/v1/health
openssl s_client -connect 127.0.0.1:8801 -tls1_2 </dev/null | grep -E 'Protocol|Cipher'
```

## On the phone

Discovery only works on the same network, so type the setup site's name on
the Welcome screen: `symspot.example.com` (the phone adds `https://` and port
8801). It shows the site's address, a code such as `KQ7M-4HXT` and the
relay's key, such as `A1B2 C3D4 E5F6 0718`. On the site, check the key under
**Pair a phone** reads the same, then type the code.

## Updating

```sh
cd ~/symspot && git pull && ~/symspot/.venv/bin/pip install -e ./relay
sudo systemctl restart symspot-relay
```
