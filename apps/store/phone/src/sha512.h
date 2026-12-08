// SHA-512 without Qt, for the Ed25519 check in ed25519.cpp (Qt 4.7's QCryptographicHash stops at
// SHA-1). Plain C++98 like sha256.h, so it builds with Symbian's GCCE 4.4 and, for
// tests/ed25519_test.cpp, with any desktop compiler.
#ifndef SYMSTORE_SHA512_H
#define SYMSTORE_SHA512_H

#include <stddef.h>

// C++98 has no 64-bit integer type; every compiler we use (GCCE 4.4, gcc, clang) has `long long`
// as an extension. __extension__ keeps -pedantic quiet about it.
__extension__ typedef unsigned long long symstore_u64;
__extension__ typedef long long symstore_i64;

class Sha512
{
public:
    Sha512() { reset(); }
    void reset();
    void update(const void *data, size_t len);
    // Writes the 64-byte digest and resets the object.
    void final(unsigned char out[64]);

private:
    void block(const unsigned char *p);
    symstore_u64 m_state[8];
    symstore_u64 m_bytes;       // total length in bytes; nothing we hash comes near 2^61
    unsigned char m_buf[128];
    unsigned int m_used;
};

#endif
