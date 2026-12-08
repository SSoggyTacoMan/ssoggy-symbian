# Symstore relay (a1)

The fallback fetch path. Symstore normally downloads straight from GitHub (**Direct**, needs Reborn
CFW's TLS 1.2). When that fails on a phone, **Relay** goes through this server instead: a small nginx
server block on a1 that mirrors the Latest release. Pure nginx, no code, no service to run.

```
phone --TLS 1.0-1.2, self-signed cert pinned on first use--> a1:9447 /store/<file>
a1    --TLS 1.2+, verified--> github.com/SSoggyTacoMan/ssoggy-symbian/releases/latest/download/<file>
                              (follows the 302 to release-assets.githubusercontent.com)
```

It serves only `GET`/`HEAD /store/<plain file name>` (`catalog.json`, `Symchat.sis`, ...), fetches from
that one repository and follows redirects only to GitHub's own hosts, so it is not an open proxy. The
files are public release assets, so it asks for no key (the phone has an optional Key field, and the
config has a commented line to require one). It caches nothing.

**a1 is shared with other tenants.** Add the files below; never edit another site's nginx config; run
`nginx -t` before every reload.

## Install

```sh
sudo mkdir -p /etc/nginx/symstore && cd /etc/nginx/symstore
# a certificate for the phone to pin (the host name is only a label; the phone pins the key)
sudo openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=belle.ssoggy.com" \
    -keyout relay.key -out relay.crt
sudo chmod 600 relay.key
sudo openssl dhparam -out dhparam.pem 2048        # a minute or two

sudo cp ~/ssoggy-symbian/apps/store/relay/deploy/nginx-store.conf /etc/nginx/sites-available/symstore.conf
sudo ln -s /etc/nginx/sites-available/symstore.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Open TCP **9447** the way the other relays' ports are open: the VCN security list (Networking > your VCN >
Security Lists > Add Ingress Rule) and the server's iptables, before its final REJECT:

```sh
sudo iptables -I INPUT 5 -p tcp --dport 9447 -j ACCEPT
sudo netfilter-persistent save
```

## Check it

```sh
curl -sk https://127.0.0.1:9447/health                                   # ok
curl -sk https://127.0.0.1:9447/store/catalog.json | jq '.release, [.apps[].id]'
curl -sk -o /dev/null -w '%{http_code} %{size_download}\n' https://127.0.0.1:9447/store/Symchat.sis
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:9447/store/..%2f..%2fetc%2fpasswd    # 404
curl -sk -o /dev/null -w '%{http_code}\n' -X POST https://127.0.0.1:9447/store/catalog.json       # 403
openssl s_client -connect 127.0.0.1:9447 -tls1 </dev/null 2>&1 | grep -E 'Protocol|Cipher'        # old phones' TLS
```

On the phone: Symstore > Settings > Relay (host `belle.ssoggy.com`, port `9447`, the defaults), then
Settings > Test this phone. The first connection pins the certificate. If you ever replace `relay.crt`,
press **Reset pinned certificate** on each phone.

Check that the pin is your certificate and not one in between: Settings shows the pinned SHA-256, which must
equal `sudo openssl x509 -in relay.crt -outform DER | sha256sum` on a1.

The firewall rule is the only thing that can't be tested from a1 itself: check it from another network
(`curl -sk https://belle.ssoggy.com:9447/health`).
