// Ed25519 signature check (RFC 8032), verification only, for the signed catalog.
//
// The arithmetic is TweetNaCl's crypto_sign_open (Bernstein, van Gastel, Janssen, Lange,
// Schwabe, Smetsers; public domain, https://tweetnacl.cr.yp.to), turned into C++98 with a
// detached signature, streaming SHA-512 (sha512.h) and the RFC 8032 check that S < L. It is not
// constant-time-sensitive here: it only ever handles public data (the catalog, its signature and
// the public key compiled into the app).
#ifndef SYMSTORE_ED25519_H
#define SYMSTORE_ED25519_H

#include <stddef.h>

// True only if `sig` (64 bytes: R || S) is a valid signature of msg[0..len) under `publicKey`.
bool ed25519Verify(const unsigned char sig[64], const unsigned char *msg, size_t len,
                   const unsigned char publicKey[32]);

// The catalog's signature file (catalog.json.sig, written by apps/store/tools/sign_catalog.py):
// exactly 128 hex digits, optionally followed by one "\n". Anything else is refused, so a
// malformed file can't be half-read. True only if it parses and verifies `catalog`.
bool verifyCatalogSignature(const char *catalog, size_t catalogLen, const char *sigFile, size_t sigFileLen,
                            const unsigned char publicKey[32]);

#endif
