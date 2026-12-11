#ifndef SYMSPOT_SHA256_H
#define SYMSPOT_SHA256_H

// SHA-256 (FIPS 180-4), written for Symspot: Qt 4.7's QCryptographicHash has
// only MD4, MD5 and SHA-1, and the relay certificate pin is SHA-256 (S9).
// The core has no Qt in it, so it can be checked on its own.

#include <stddef.h>

void symspotSha256(const unsigned char *data, size_t len, unsigned char out[32]);

#ifndef SYMSPOT_SHA256_NO_QT
#include <QByteArray>
// Uppercase hex, the form the pin is kept in.
QByteArray sha256Hex(const QByteArray &data);
#endif

#endif
