# Running the relay on a server

The relay can run on an always-on Linux server instead of your computer.
The phone then connects over the internet instead of your home WLAN.

**Security:** the phone talks to the relay over HTTPS on port 8801. The
relay makes its own certificate on first start (in
`~/.config/symspot/tls/`); the phone shows its fingerprint while pairing
and pins it, so compare it with the one on the setup page. Plain HTTP
(port 8800) stays for the setup page and the LAN: don't open it to the
internet.

People set it up from any computer's browser on its **setup site**, such as
`https://symspot.example.com` (nginx in front of the relay gives it a real
certificate). **Anyone with a Symspot phone can make an account there:** the
code the phone shows, typed on the site, makes the account and pairs the
phone. Each account is separate (its own Spotify app, sign-in, player and
phones), and a browser only ever sees its own. Later computers sign in with a
code from a paired phone.

Each account runs its own player (librespot, about 20 MB of memory while
it plays), so the relay takes at most 10 accounts (`SYMSPOT_MAX_ACCOUNTS`),
at most 3 new ones per address a day, and removes accounts that never saved
a Client ID after a day. Every account uses its own Spotify developer app,
because Spotify only lets a handful of accounts use one app.
Streaming Spotify for other people from your server may not sit well with
Spotify's terms: share the site with friends, not the whole internet.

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
   #   Environment=SYMSPOT_MAX_ACCOUNTS=10
   sudo systemctl restart symspot-relay
   ```

4. Each person: open Symspot on the phone, type `symspot.example.com`, and
   type the code it shows on the site. That makes their account. Then, on
   the site: register a Spotify app with redirect URI
   `https://symspot.example.com/login`, sign in, approve playback. If
   playback asks to sign in with Spotify again, Spotify then sends the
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
relay's key, such as `A1B2 C3D4 E5F6 0718`. The site shows the key too:
check they match, then type the code.

## Updating

```sh
cd ~/symspot && git pull && ~/symspot/.venv/bin/pip install -e ./relay
sudo systemctl restart symspot-relay
```
