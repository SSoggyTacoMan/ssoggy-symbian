// SHA-256 without Qt: Qt 4.7's QCryptographicHash stops at SHA-1, and the catalog
// carries SHA-256. Plain C++98 so it builds with the Symbian GCCE 4.4 toolchain and,
// for tests/sha256_test.cpp, with any desktop compiler.
#ifndef SYMSTORE_SHA256_H
#define SYMSTORE_SHA256_H

#include <stddef.h>

class Sha256
{
public:
    Sha256() { reset(); }
    void reset();
    void update(const void *data, size_t len);
    // Writes the 32-byte digest and resets the object.
    void final(unsigned char out[32]);
    // Lower-case hex of the digest (64 characters + NUL), then resets.
    void finalHex(char out[65]);

private:
    void block(const unsigned char *p);
    unsigned int m_state[8];
    unsigned int m_bitsHi;      // total length in bits, as two 32-bit words:
    unsigned int m_bitsLo;      // no 64-bit integer needed
    unsigned char m_buf[64];
    unsigned int m_used;
};

#endif
