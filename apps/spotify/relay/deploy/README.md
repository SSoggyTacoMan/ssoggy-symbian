# Running the relay on a server

The relay can run on an always-on Linux server instead of your computer.
The phone then connects over the internet instead of your home WLAN.

**Security:** the phone can't speak modern TLS, so the phone ↔ relay link
is plain HTTP. The pairing token and the audio cross the internet
unencrypted. Open the relay's port only to your home's IP address if you
can (see "Firewall" below). The setup page only answers on the server
itself, so you reach it through an SSH tunnel.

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
Networking → your VCN → Security Lists → Add Ingress Rule, TCP 8800) and the
server's own iptables:

```sh
sudo iptables -I INPUT 5 -p tcp --dport 8800 -s YOUR.HOME.IP.0/24 -j ACCEPT
sudo netfilter-persistent save
```

## On the phone

Discovery only works on the same network, so type the server's address on
the Welcome screen: `SERVER:8800`.

## Updating

```sh
cd ~/symspot && git pull && ~/symspot/.venv/bin/pip install -e ./relay
sudo systemctl restart symspot-relay
```
