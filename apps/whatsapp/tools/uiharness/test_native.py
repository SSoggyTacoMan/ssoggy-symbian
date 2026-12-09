"""The phone's own C++ that can run off the phone: client/app/src/sha256.cpp against Python's hashlib.

Compiled with the host's C++ compiler as C++98 (what the Symbian toolchain speaks); skipped when there is none.
"""

import hashlib
import hmac
import os
import shutil
import subprocess

import pytest

SRC = os.path.join(os.path.dirname(__file__), "..", "..", "client", "app", "src")
CXX = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")

DRIVER = r"""
#include "sha256.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
// stdin: mode byte ('s' or 'h'), 4-byte key length, key, rest = data. stdout: hex digest.
int main() {
    static unsigned char in[1 << 20];
    size_t n = fread(in, 1, sizeof in, stdin);
    unsigned char out[32];
    unsigned int klen = (unsigned int)in[1] << 24 | in[2] << 16 | in[3] << 8 | in[4];
    if (in[0] == 's') belle::sha256(in + 5, n - 5, out);
    else belle::hmacSha256(in + 5, klen, in + 5 + klen, n - 5 - klen, out);
    for (int i = 0; i < 32; ++i) printf("%02x", out[i]);
    return 0;
}
"""


@pytest.fixture(scope="module")
def tool(tmp_path_factory):
    if not CXX:
        pytest.skip("no C++ compiler")
    d = tmp_path_factory.mktemp("native")
    (d / "driver.cpp").write_text(DRIVER)
    exe = d / "driver"
    subprocess.run([CXX, "-std=c++98", "-Wall", "-Wextra", "-Werror", "-I", SRC, os.path.join(SRC, "sha256.cpp"),
                    str(d / "driver.cpp"), "-o", str(exe)], check=True)

    def run(mode: bytes, key: bytes, data: bytes) -> str:
        blob = mode + len(key).to_bytes(4, "big") + key + data
        return subprocess.run([str(exe)], input=blob, capture_output=True, check=True).stdout.decode()
    return run


# Block edges: 55/56 bytes is where the length no longer fits in the last block.
SIZES = [0, 1, 3, 55, 56, 57, 63, 64, 65, 119, 120, 128, 1000, 70000]


@pytest.mark.parametrize("size", SIZES)
def test_sha256_matches_hashlib(tool, size):
    data = bytes((i * 7 + 3) % 256 for i in range(size))
    assert tool(b"s", b"", data) == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize("klen", [0, 16, 32, 64, 65, 200])
def test_hmac_sha256_matches_python(tool, klen):
    key = bytes((i * 13 + 1) % 256 for i in range(klen))
    data = b"GET\n/messages?chat=x\n1765000000\nnonce\n" + hashlib.sha256(b"").hexdigest().encode()
    assert tool(b"h", key, data) == hmac.new(key, data, hashlib.sha256).hexdigest()


def test_known_vector(tool):
    assert tool(b"s", b"", b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
