"""Cross-check of the phone's request signing (relay.cpp, built with desktop Qt 4.8) against the relay.

  emit EXE OUT.json   in the Qt 4.8 container (Python 3.6): run the signer on each case, save its headers
  check OUT.json      on the host: verify every saved request with belle_relay.signing.check
"""
import base64
import json
import os
import subprocess
import sys
import tempfile

KEY = "bc_signcheck-not-a-real-key-0123456789"
CASES = [
    ("GET", "http://192.168.1.10:8080/me", b""),
    ("GET", "http://192.168.1.10:8080/messages?chat=31600000001%40c.us&before=17", b""),
    ("GET", "http://192.168.1.10:8080/avatar/31600000001%40c.us?s=48", b""),
    ("POST", "http://192.168.1.10:8080/messages", b'{"chat":"x@c.us","text":"h\xc3\xa9llo","client_id":"c1"}'),
    ("POST", "http://192.168.1.10:8080/messages/photo?chat=x%40c.us&client_id=p1", bytes(range(256)) * 40),
    ("DELETE", "http://192.168.1.10:8080/messages/ABC?everyone=1", b""),
]

TIME_CASES = [(1800000000, "0123456789abcdef0123456789abcdef"), (17, "zz" * 10)]


def emit(exe, out_path):
    rows = []
    for method, url, body in CASES:
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(body)
        out = subprocess.run([exe, method, url, KEY, f.name], stdout=subprocess.PIPE, check=True).stdout.decode()
        os.unlink(f.name)
        headers = dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)
        rows.append({"method": method, "url": url, "body": base64.b64encode(body).decode(), "headers": headers})
    for t, nonce in TIME_CASES:
        out = subprocess.run([exe, "time", KEY, str(t), nonce], stdout=subprocess.PIPE, check=True).stdout.decode()
        rows.append({"time": t, "nonce": nonce, "proof": out.split("TimeProof: ", 1)[1].strip()})
    with open(out_path, "w") as f:
        json.dump(rows, f, indent=1)


def check(path):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "relay"))
    from belle_relay import signing
    rows = json.load(open(path))
    bad = 0
    for r in rows:
        if "proof" in r:
            want = signing.time_proof(signing.sign_secret(KEY).hex(), r["time"], r["nonce"])
            ok = want == r["proof"]
            bad += 0 if ok else 1
            print("ok  " if ok else "FAIL", "time proof", r["time"])
            continue
        h = {k.lower(): v for k, v in r["headers"].items()}
        target = h.pop("target").encode()
        body = base64.b64decode(r["body"])
        user = {"id": 1, "sign_key": signing.sign_secret(KEY).hex()}
        assert KEY not in json.dumps(r["headers"]), "the key itself must not be in any header"
        try:
            signing.check(h, r["method"], target, body, lambda sid: user if sid == signing.sign_id(KEY) else None,
                          signing.Nonces())
            print("ok  ", r["method"], target.decode())
        except signing.Refused as e:
            bad += 1
            print("FAIL", r["method"], target.decode(), e)
    return bad


if __name__ == "__main__":
    if sys.argv[1] == "emit":
        emit(sys.argv[2], sys.argv[3])
    else:
        sys.exit(1 if check(sys.argv[2]) else 0)
