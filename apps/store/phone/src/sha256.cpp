#include "sha256.h"

namespace {

const unsigned int K[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

inline unsigned int rotr(unsigned int x, unsigned int n) { return (x >> n) | (x << (32 - n)); }

}

void Sha256::reset()
{
    m_state[0] = 0x6a09e667u; m_state[1] = 0xbb67ae85u; m_state[2] = 0x3c6ef372u; m_state[3] = 0xa54ff53au;
    m_state[4] = 0x510e527fu; m_state[5] = 0x9b05688cu; m_state[6] = 0x1f83d9abu; m_state[7] = 0x5be0cd19u;
    m_bitsHi = m_bitsLo = 0;
    m_used = 0;
}

void Sha256::block(const unsigned char *p)
{
    unsigned int w[64];
    for (int i = 0; i < 16; ++i)
        w[i] = ((unsigned int)p[i * 4] << 24) | ((unsigned int)p[i * 4 + 1] << 16)
             | ((unsigned int)p[i * 4 + 2] << 8) | (unsigned int)p[i * 4 + 3];
    for (int i = 16; i < 64; ++i) {
        const unsigned int s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        const unsigned int s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    unsigned int a = m_state[0], b = m_state[1], c = m_state[2], d = m_state[3];
    unsigned int e = m_state[4], f = m_state[5], g = m_state[6], h = m_state[7];
    for (int i = 0; i < 64; ++i) {
        const unsigned int S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        const unsigned int ch = (e & f) ^ (~e & g);
        const unsigned int t1 = h + S1 + ch + K[i] + w[i];
        const unsigned int S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        const unsigned int maj = (a & b) ^ (a & c) ^ (b & c);
        const unsigned int t2 = S0 + maj;
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    m_state[0] += a; m_state[1] += b; m_state[2] += c; m_state[3] += d;
    m_state[4] += e; m_state[5] += f; m_state[6] += g; m_state[7] += h;
}

void Sha256::update(const void *data, size_t len)
{
    const unsigned char *p = static_cast<const unsigned char *>(data);
    // length in bits, carried across the two words (len * 8 can overflow 32 bits)
    const unsigned int lo = m_bitsLo + (unsigned int)(len << 3);
    m_bitsHi += (unsigned int)(len >> 29) + (lo < m_bitsLo ? 1u : 0u);
    m_bitsLo = lo;
    while (len > 0) {
        const size_t take = (64 - m_used < len) ? (64 - m_used) : len;
        for (size_t i = 0; i < take; ++i)
            m_buf[m_used + i] = p[i];
        m_used += (unsigned int)take;
        p += take;
        len -= take;
        if (m_used == 64) {
            block(m_buf);
            m_used = 0;
        }
    }
}

void Sha256::final(unsigned char out[32])
{
    const unsigned int hi = m_bitsHi, lo = m_bitsLo;
    unsigned char pad[72];
    unsigned int padLen = (m_used < 56) ? (56 - m_used) : (120 - m_used);
    pad[0] = 0x80;
    for (unsigned int i = 1; i < padLen; ++i)
        pad[i] = 0;
    for (int i = 0; i < 4; ++i) {
        pad[padLen + i] = (unsigned char)(hi >> (24 - 8 * i));
        pad[padLen + 4 + i] = (unsigned char)(lo >> (24 - 8 * i));
    }
    update(pad, padLen + 8);
    for (int i = 0; i < 8; ++i) {
        out[i * 4] = (unsigned char)(m_state[i] >> 24);
        out[i * 4 + 1] = (unsigned char)(m_state[i] >> 16);
        out[i * 4 + 2] = (unsigned char)(m_state[i] >> 8);
        out[i * 4 + 3] = (unsigned char)m_state[i];
    }
    reset();
}

void Sha256::finalHex(char out[65])
{
    static const char hex[] = "0123456789abcdef";
    unsigned char d[32];
    final(d);
    for (int i = 0; i < 32; ++i) {
        out[i * 2] = hex[d[i] >> 4];
        out[i * 2 + 1] = hex[d[i] & 15];
    }
    out[64] = 0;
}
