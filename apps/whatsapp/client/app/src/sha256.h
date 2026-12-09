#ifndef SHA256_H
#define SHA256_H

// SHA-256 and HMAC-SHA256 (FIPS 180-4, RFC 2104), written for Symchat: Qt 4.7's QCryptographicHash
// stops at SHA-1. Plain C++ with no Qt in the core, so tools/uiharness/test_native.py can check it
// against Python's hashlib on any machine.

#include <stddef.h>

namespace belle {

struct Sha256 {
    unsigned int h[8];
    unsigned char buf[64];
    unsigned long long length;  // bytes so far
    size_t used;                // bytes in buf

    Sha256();
    void add(const void *data, size_t size);
    void finish(unsigned char out[32]);
};

void sha256(const void *data, size_t size, unsigned char out[32]);
void hmacSha256(const void *key, size_t keySize, const void *data, size_t size, unsigned char out[32]);

}  // namespace belle

#endif
