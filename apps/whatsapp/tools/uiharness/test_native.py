"""The phone's own C++ that can run off the phone: client/app/src/sha256.cpp against Python's hashlib,
and the received-file allow-list in filepolicy.cpp.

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


POLICY_DRIVER = r"""
#include "filepolicy.h"
#include <stdio.h>
#include <string.h>
// one extension per line on stdin; prints 1 or 0 per line
int main() {
    char line[64];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\n")] = 0;
        printf("%d\n", belle::openableExtension(line) ? 1 : 0);
    }
    return 0;
}
"""


@pytest.fixture(scope="module")
def policy(tmp_path_factory):
    if not CXX:
        pytest.skip("no C++ compiler")
    d = tmp_path_factory.mktemp("policy")
    (d / "driver.cpp").write_text(POLICY_DRIVER)
    exe = d / "driver"
    subprocess.run([CXX, "-std=c++98", "-Wall", "-Wextra", "-Werror", "-I", SRC, os.path.join(SRC, "filepolicy.cpp"),
                    str(d / "driver.cpp"), "-o", str(exe)], check=True)

    def run(exts):
        out = subprocess.run([str(exe)], input="\n".join(exts) + "\n", capture_output=True, text=True, check=True).stdout
        return [l == "1" for l in out.split()]
    return run


def test_viewable_types_open(policy):
    ok = ["pdf", "PDF", "Docx", "jpg", "mp4", "3gp", "txt", "xlsx", "m4a"]
    assert all(policy(ok))


def test_installers_and_scripts_never_open(policy):
    # Symbian: installer, Java, widget; plus anything that runs script or hides behind a long name
    bad = ["sis", "SISX", "jar", "jad", "wgz", "swf", "html", "htm", "svg", "js", "py", "exe", "apk", "zip",
           "vcf", "", "pdfx", "pdf.sis", "averyveryverylongextension"]
    assert not any(policy(bad))


def test_harness_copy_matches_cpp(policy):
    """tools/uiharness/run.py mirrors the list for the stand-in; keep the two the same."""
    import re
    src = open(os.path.join(SRC, "filepolicy.cpp")).read()
    cpp = set(re.findall(r'"([a-z0-9]+)"', src.split("kOpenable[]")[1].split("};")[0]))
    py = open(os.path.join(os.path.dirname(__file__), "run.py")).read()
    harness = set(re.findall(r'"([a-z0-9]+)"', py.split("OPENABLE = {")[1].split("}")[0]))
    assert cpp == harness and all(policy(sorted(cpp)))
