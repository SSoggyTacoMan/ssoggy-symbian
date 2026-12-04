# Running the relay on a server

The relay can run on an always-on Linux server instead of your computer.
The phone then connects over the internet instead of your home WLAN.

**Security:** the phone talks to the relay over HTTPS on port 8801. The
relay makes its own certificate on first start (in
`~/.config/symspot/tls/`); the phone shows its fingerprint while pairing
and pins it, so compare it with the one on the setup page. Plain HTTP
(port 8800) stays for the setup page and the LAN: don't open it to the
internet. The setup page only answers on the server itself, so you reach it
through an SSH tunnel.

The phone needs TLS 1.0 or newer in its Qt (Reborn CFW has TLS 1.2). The
MP3 sound option doesn't work over HTTPS (the phone's media player can't
check the relay's certificate), so a server relay always sends PCM, about
1.4 Mbit/s.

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

## Setup page, through an SSH tunnel

On your own computer:

```sh
ssh -N -L 8800:127.0.0.1:8800 -L 5588:127.0.0.1:5588 ubuntu@SERVER
```

Then open <http://127.0.0.1:8800/setup> in your browser. Port 5588 carries
the phone player's (librespot's) Spotify sign-in back to the server.
The Spotify app's redirect URI stays `http://127.0.0.1:8800/login`.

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

Discovery only works on the same network, so type the server's address on
the Welcome screen: `SERVER` (the phone adds `https://` and port 8801).
While it waits for your approval it shows the relay's key, for example
`A1B2 C3D4 E5F6 0718`: the setup page shows the same under step 4.

## Updating

```sh
cd ~/symspot && git pull && ~/symspot/.venv/bin/pip install -e ./relay
sudo systemctl restart symspot-relay
```
