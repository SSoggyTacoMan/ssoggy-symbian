#!/usr/bin/env python3
"""SHA-256 test for the vendored mbedtls path the relay pin uses (ra_sha256).

Runs the host binary (sha256_main.c + racrypto.c + vendored mbedtls) on NIST vectors and
random inputs, and compares against hashlib.

    cc -O1 -o <bin> phone/native/tests/sha256_main.c phone/native/racrypto.c \
        phone/native/3rdparty/mbedtls/library/*.c -Iphone/native/3rdparty/mbedtls/include
    python3 phone/native/tests/sha256_test.py <bin>
"""
import hashlib
import random
import subprocess
import sys

VECTORS = [
    b"",
    b"abc",
    b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
    b"0123456789012345678901234567890123456789012345678901234567890123"
    b"012345678901234567890123456789012345678901234567890123456789012345678901234567",
]

def main():
    binary = sys.argv[1]
    rng = random.Random(20261209)
    inputs = list(VECTORS) + [bytes(rng.randrange(256) for _ in range(n)) for n in (1, 31, 32, 33, 55, 56, 63, 64, 65, 1000, 100000)]
    payload = "".join(x.hex() + "\n" for x in inputs)
    out = subprocess.run([binary], input=payload, capture_output=True, text=True, check=True).stdout.split()
    assert len(out) == len(inputs), (len(out), len(inputs))
    for x, got in zip(inputs, out):
        want = hashlib.sha256(x).hexdigest()
        assert got == want, (x[:40], got, want)
    # NIST known answers, spelled out:
    assert hashlib.sha256(b"").hexdigest() == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert hashlib.sha256(b"abc").hexdigest() == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    print(f"sha256 OK ({len(inputs)} vectors incl. NIST + 100000-byte input)")

if __name__ == "__main__":
    main()
