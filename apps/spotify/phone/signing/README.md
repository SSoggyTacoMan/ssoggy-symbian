# Signing

`symspot.cer` is Symspot's self-signed certificate. `signsis` signs every `symspot.sis`
with it. It's public on purpose: the phone reads it from the package anyway.

| | |
|---|---|
| Subject | `CN=Symspot (self-signed), O=Symspot` |
| Key | DSA 1024-bit, signature `dsaWithSHA1` |
| Valid | 2010-01-01 to 2049-12-31 (UTC) |
| SHA-256 | `A7:2C:7B:E1:ED:23:80:82:23:F5:28:8A:64:1E:4A:95:65:2D:36:29:CE:65:07:5B:8C:66:66:6D:25:2E:C8:C4` |

The format copies Qt's own Symbian test certificate (DSA-1024, SHA-1, X.509 v3, no
extensions), because that's the kind this SDK's `signsis` and Symbian's installer are
known to accept. The start date is in 2010 so a phone with a wrong clock still accepts it.
The end date is the last one that fits the `UTCTime` format, which old X.509 parsers expect.

A self-signed certificate grants no extra rights. It only lets the installer show who
made the package, and it lets later versions be signed by the same key.

## The private key

The key is **never** committed. It lives in two places:

- the repository's Actions secret `SYMSPOT_SIGN_KEY` (used by `build-sis.yml`);
- the maintainer's backup, outside the repository.

To build a signed package locally:

```
python phone/tools/symbuild.py ... --cert phone/signing/symspot.cer --key <path to symspot.key>
```

Without `--cert`/`--key`, `symbuild.py` uses Qt's expired test certificate.
