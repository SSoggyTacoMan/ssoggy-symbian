#!/bin/sh
# src/pinning.h against two TLS servers with different self-signed certificates. Needs Qt 4 and
# openssl, e.g. in ubuntu:18.04 (libqt4-dev qt4-qmake g++ make openssl python3):
#   sh apps/ao3/phone/tests/pinning/run.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
pids=""
trap 'kill $pids 2>/dev/null || true; rm -rf "$work"' EXIT
export HOME="$work"
for n in a b; do
    openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=relay -keyout "$work/$n.key" -out "$work/$n.crt" 2>/dev/null
done
# An authority and a certificate it signed for the relay's address.
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=ca -keyout "$work/ca.key" -out "$work/ca.crt" 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj /CN=127.0.0.1 -keyout "$work/c.key" -out "$work/c.csr" 2>/dev/null
printf 'subjectAltName=IP:127.0.0.1\n' > "$work/c.ext"
openssl x509 -req -in "$work/c.csr" -CA "$work/ca.crt" -CAkey "$work/ca.key" -CAcreateserial -days 2 \
    -extfile "$work/c.ext" -out "$work/c.crt" 2>/dev/null
serve() {  # port cert
    python3 -c 'import http.server, ssl, sys
s = http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), http.server.SimpleHTTPRequestHandler)
c = ssl.SSLContext(ssl.PROTOCOL_TLSv1_2); c.load_cert_chain(sys.argv[2] + ".crt", sys.argv[2] + ".key")
s.socket = c.wrap_socket(s.socket, server_side=True); s.serve_forever()' "$1" "$work/$2" >/dev/null 2>&1 &
    pids="$pids $!"
    python3 -c 'import socket, sys, time
for _ in range(300):
    try:
        socket.create_connection(("127.0.0.1", int(sys.argv[1])), 1).close()
        break
    except OSError:
        time.sleep(0.1)
else:
    sys.exit("no server")' "$1"
}
mkdir "$work/build"
(cd "$work/build" && qmake-qt4 "$here/pinning.pro" >/dev/null && make -s >/dev/null)
relay=https://127.0.0.1:9601/
other=https://127.0.0.1:9602/
check() {  # what, the lines expected, then the program's arguments
    what=$1; want=$2; shift 2
    got=$("$work/build/pinning_test" "$@" | tr '\n' ',')
    [ "$got" = "$want" ] || { echo "FAIL $what: got '$got', wanted '$want'"; exit 1; }
    echo "pass: $what"
}
serve 9601 a
serve 9602 a
check "first use pins, then the same certificate works" "ok,ok," $relay $relay $relay
check "another host:port is never accepted" "refused," $relay $other
kill $pids; pids=""; sleep 1
serve 9601 b
check "a changed certificate is refused, in a later run too" "refused changed," $relay $relay
check "forgetting it accepts the new one" "ok," $relay forget $relay
check "naming another relay meanwhile does not break the request" "ok," $relay then=$other $relay
kill $pids; pids=""; sleep 1
serve 9601 c
serve 9602 c
ca="ca=$work/ca.crt"
check "a certificate an authority vouches for does not replace the pin" "refused changed," $relay $ca $relay
check "nor while another relay is named" "refused changed," $other $ca $relay
check "another address keeps normal certificate checks" "ok," https://127.0.0.1:9603/ $ca $other
