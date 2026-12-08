"""Tests for sign_catalog.py.   python3 -m unittest discover -s apps/store/tools"""

from __future__ import annotations

import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sign_catalog as sc

REPO = Path(__file__).resolve().parents[3]
FIXTURES = REPO / "apps/store/phone/tests/fixtures"
VERSION_H = REPO / "apps/store/phone/src/version.h"

# RFC 8032 section 7.1: (secret key, public key, message, signature).
RFC8032 = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]
TEST_SEED = RFC8032[0][0]


def run_cli(*argv: str, env: dict | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    environ = {k: v for k, v in os.environ.items() if k not in (sc.KEY_ENV, "GITHUB_ACTIONS")}
    environ.update(env or {})
    with mock.patch.dict(os.environ, environ, clear=True), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = sc.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Ed25519Tests(unittest.TestCase):
    def test_rfc8032_vectors(self):
        for seed, pub, msg, sig in RFC8032:
            self.assertEqual(sc.public_key(bytes.fromhex(seed)).hex(), pub)
            self.assertEqual(sc.sign(bytes.fromhex(seed), bytes.fromhex(msg)).hex(), sig)
            self.assertTrue(sc.verify(bytes.fromhex(pub), bytes.fromhex(msg), bytes.fromhex(sig)))

    def test_verify_fails_closed(self):
        _, pub, msg, sig = (bytes.fromhex(x) for x in RFC8032[1])
        self.assertFalse(sc.verify(pub, msg + b"x", sig))
        self.assertFalse(sc.verify(pub, b"\x73", sig))
        for i in (0, 31, 32, 63):
            bad = bytearray(sig)
            bad[i] ^= 1
            self.assertFalse(sc.verify(pub, msg, bytes(bad)), i)
        self.assertFalse(sc.verify(bytes.fromhex(RFC8032[0][1]), msg, sig))
        self.assertFalse(sc.verify(pub, msg, sig[:63]))
        self.assertFalse(sc.verify(pub, msg, bytes(64)))
        # S + L names the same point but is a second encoding: RFC 8032 refuses it.
        s = int.from_bytes(sig[32:], "little") + sc.L
        self.assertFalse(sc.verify(pub, msg, sig[:32] + s.to_bytes(32, "little")))


class SignatureFileTests(unittest.TestCase):
    def test_fixture_is_what_the_signer_writes(self):
        """The phone's test (ed25519_test.cpp) verifies this same fixture, so Python and C++ agree."""
        catalog = (FIXTURES / "catalog.json").read_bytes()
        self.assertEqual((FIXTURES / "catalog.json.sig").read_text(),
                         sc.signature_file(bytes.fromhex(TEST_SEED), catalog))
        self.assertIn(b'"sha256": "', catalog)

    def test_signature_file_format(self):
        text = sc.signature_file(bytes.fromhex(TEST_SEED), b"{}")
        self.assertRegex(text, sc.SIG_RE)
        self.assertEqual(sc.parse_signature_file(text), bytes.fromhex(text.strip()))
        self.assertEqual(sc.parse_signature_file(text[:-1]), bytes.fromhex(text.strip()))
        for bad in ("", text[:-2] + "\n", text.replace("\n", "\r\n"), " " + text, "g" + text[1:], text + "\n"):
            self.assertIsNone(sc.parse_signature_file(bad), repr(bad))

    def test_key_comes_only_from_the_environment_and_is_checked(self):
        with self.assertRaisesRegex(sc.SignError, "STORE_SIGNING_KEY is not set"):
            sc.seed_from_env({})
        with self.assertRaisesRegex(sc.SignError, "STORE_SIGNING_KEY is not set"):
            sc.seed_from_env({sc.KEY_ENV: "  \n"})
        with self.assertRaisesRegex(sc.SignError, "64 hex digits"):
            sc.seed_from_env({sc.KEY_ENV: "abc"})
        self.assertEqual(sc.seed_from_env({sc.KEY_ENV: TEST_SEED + "\n"}), bytes.fromhex(TEST_SEED))

    def test_key_may_be_an_ed25519_pem(self):
        """What `openssl genpkey -algorithm ed25519` and 1Password write (RFC 8410 PKCS#8)."""
        der = sc.PKCS8_ED25519_PREFIX + bytes.fromhex(TEST_SEED)
        b64 = __import__("base64").b64encode(der).decode()
        pem = f"-----BEGIN PRIVATE KEY-----\n{b64}\n-----END PRIVATE KEY-----\n"
        self.assertEqual(sc.seed_from_env({sc.KEY_ENV: pem}), bytes.fromhex(TEST_SEED))
        # Pasted with literal \n, as some secret stores keep one-line values.
        self.assertEqual(sc.seed_from_env({sc.KEY_ENV: pem.replace("\n", "\\n")}), bytes.fromhex(TEST_SEED))
        other = sc.PKCS8_ED25519_PREFIX[:-1] + b"\x21" + bytes.fromhex(TEST_SEED)[:-1]   # not 48 bytes of Ed25519
        bad = "-----BEGIN PRIVATE KEY-----\n" + __import__("base64").b64encode(other).decode() + "\n-----END PRIVATE KEY-----"
        with self.assertRaisesRegex(sc.SignError, "not an Ed25519"):
            sc.seed_from_env({sc.KEY_ENV: bad})
        with self.assertRaisesRegex(sc.SignError, "not an Ed25519"):
            sc.seed_from_env({sc.KEY_ENV: "-----BEGIN PRIVATE KEY-----\n!!!\n-----END PRIVATE KEY-----"})

    def test_public_key_command(self):
        code, out, _ = run_cli("public-key", env={sc.KEY_ENV: TEST_SEED})
        self.assertEqual(code, 0)
        self.assertIn(RFC8032[0][1], out)
        self.assertNotIn(TEST_SEED, out)
        self.assertEqual(sc.public_key_from_version_h(out).hex(), RFC8032[0][1])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.catalog = self.tmp / "catalog.json"
        self.catalog.write_bytes((FIXTURES / "catalog.json").read_bytes())

    def test_sign_without_the_secret_fails_clearly_and_writes_nothing(self):
        code, _, err = run_cli("sign", str(self.catalog), env={"GITHUB_ACTIONS": "true"})
        self.assertEqual(code, 1)
        self.assertIn("::error::STORE_SIGNING_KEY is not set", err)
        self.assertFalse((self.tmp / "catalog.json.sig").exists())

    def test_sign_then_verify_and_tampering_is_caught(self):
        code, _, _ = run_cli("sign", str(self.catalog), env={sc.KEY_ENV: TEST_SEED})
        self.assertEqual(code, 0)
        sig = self.tmp / "catalog.json.sig"
        pub = RFC8032[0][1]
        self.assertEqual(run_cli("verify", str(self.catalog), str(sig), "--public-key", pub)[0], 0)

        tampered = self.tmp / "tampered.json"
        tampered.write_bytes(self.catalog.read_bytes().replace(b'"sha256": "3', b'"sha256": "4'))
        code, _, err = run_cli("verify", str(tampered), str(sig), "--public-key", pub)
        self.assertEqual(code, 1)
        self.assertIn("not a valid signature", err)
        self.assertEqual(run_cli("verify", str(self.catalog), str(sig), "--public-key", RFC8032[1][1])[0], 1)

    def test_verify_against_a_version_h(self):
        run_cli("sign", str(self.catalog), env={sc.KEY_ENV: TEST_SEED})
        h = self.tmp / "version.h"
        h.write_text("#define STORE_CATALOG_PUBLIC_KEY \\\n    "
                     + sc.c_array(bytes.fromhex(RFC8032[0][1])).replace(", 0x07", ", \\\n    0x07") + "\n")
        sig = str(self.tmp / "catalog.json.sig")
        self.assertEqual(run_cli("verify", str(self.catalog), sig, "--version-h", str(h))[0], 0)
        # The real version.h holds the store's own key, not the test key.
        self.assertEqual(run_cli("verify", str(self.catalog), sig, "--version-h", str(VERSION_H))[0], 1)

    def test_keygen_writes_a_private_file_and_never_overwrites(self):
        key = self.tmp / "key"
        code, out, _ = run_cli("keygen", "--out", str(key))
        self.assertEqual(code, 0)
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        seed = key.read_text().strip()
        self.assertRegex(seed, r"^[0-9a-f]{64}$")
        self.assertNotIn(seed, out)
        self.assertIn(sc.public_key(bytes.fromhex(seed)).hex(), out)
        self.assertEqual(run_cli("keygen", "--out", str(key))[0], 1)
        self.assertEqual(key.read_text().strip(), seed)


class PhoneConsistencyTests(unittest.TestCase):
    """What the phone build compiles in must match what the release signs with and the rollout plan."""

    H = VERSION_H.read_text()

    def test_version_h_holds_a_real_public_key(self):
        pub = sc.public_key_from_version_h(self.H)
        self.assertIsNotNone(sc._decompress(pub), "not a curve point")
        self.assertNotIn(pub.hex(), [v[1] for v in RFC8032], "the RFC 8032 test key must never ship")

    def test_unsigned_catalogs_are_accepted_only_by_the_rollout_build(self):
        version = re.search(r'#define STORE_VERSION "([^"]+)"', self.H).group(1)
        allow = re.search(r"#define STORE_ACCEPT_UNSIGNED_CATALOG ([01])\b", self.H).group(1)
        if allow == "1":
            self.assertEqual(version, "1.1.0", "STORE_ACCEPT_UNSIGNED_CATALOG was for 1.1.0 only: set it to 0")

    def test_fetcher_may_fetch_the_signature_and_checks_it(self):
        cpp = (REPO / "apps/store/phone/src/fetcher.cpp").read_text()
        self.assertIn('"catalog.json.sig"', cpp)
        self.assertIn("verifyCatalogSignature(", cpp)
        self.assertIn("STORE_CATALOG_PUBLIC_KEY", cpp)

    def test_release_workflow_signs_and_checks_before_publishing(self):
        wf = (REPO / ".github/workflows/store-release.yml").read_text()
        self.assertIn("secrets.STORE_SIGNING_KEY", wf)
        sign = wf.index("sign_catalog.py sign")
        self.assertLess(sign, wf.index("sign_catalog.py verify"))
        self.assertLess(wf.index("sign_catalog.py verify"), wf.index("gh release create"))


if __name__ == "__main__":
    unittest.main()
