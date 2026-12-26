"""The relay's own HTTPS certificate.

The phone can't check a certificate against a public CA here (the relay has
no domain name), so the relay makes a self-signed certificate once and the
phone pins it when it pairs. The setup page shows the same fingerprint the
phone shows, so you can check nobody sat in between.

The server accepts TLS 1.0 and up. Reborn CFW's patched Qt speaks TLS 1.2
and gets ECDHE + AES-GCM; a stock Belle Qt (OpenSSL 0.9.8) only has TLS 1.0
with AES-CBC, which is still far better than plain HTTP.
"""

from __future__ import annotations

import datetime
import hashlib
import os
import ssl
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

CERT_NAME = "relay.crt"
KEY_NAME = "relay.key"
# Valid for 20 years, but ending before 2050 so the dates stay in the
# UTCTime form every old TLS library can read.
VALID_DAYS = 20 * 365

# ECDHE+AESGCM for TLS 1.2 (Reborn's OpenSSL 1.0.2); AES128-SHA for TLS 1.0
# (stock Belle's OpenSSL 0.9.8). SECLEVEL=0 lets OpenSSL 3 offer the latter.
CIPHERS = "ECDHE+AESGCM:ECDHE+AES:DHE+AES:AES128-SHA:AES256-SHA:@SECLEVEL=0"


def ensure_certificate(directory: Path) -> tuple[Path, Path]:
    """Return (cert, key), creating them on first use."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    cert_path, key_path = directory / CERT_NAME, directory / KEY_NAME
    if cert_path.is_file() and key_path.is_file():
        return cert_path, key_path

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Symspot relay")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=VALID_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key_pem)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


def _der(cert_path: Path) -> bytes:
    return x509.load_pem_x509_certificate(cert_path.read_bytes()).public_bytes(serialization.Encoding.DER)


def fingerprint(cert_path: Path) -> str:
    """SHA-256 of the certificate (DER), uppercase hex: what the phone pins
    (S9; the shell carries its own SHA-256, since Qt 4.7 has none)."""
    return hashlib.sha256(_der(cert_path)).hexdigest().upper()


def fingerprint_sha1(cert_path: Path) -> str:
    """SHA-1 of the same certificate: what Symspot builds before S9 show
    while pairing, and what their pins hold until the phone moves them over."""
    return hashlib.sha1(_der(cert_path), usedforsecurity=False).hexdigest().upper()


def short_fingerprint(fp: str) -> str:
    """The first 16 hex digits in groups of 4, for people to compare."""
    return " ".join(fp[i : i + 4] for i in range(0, 16, 4))


def server_context(cert_path: Path, key_path: Path) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)
    ctx.minimum_version = ssl.TLSVersion.TLSv1
    ctx.set_ciphers(CIPHERS)
    ctx.options |= ssl.OP_NO_COMPRESSION | ssl.OP_CIPHER_SERVER_PREFERENCE
    return ctx
