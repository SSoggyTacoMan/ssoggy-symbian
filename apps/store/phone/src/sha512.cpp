#include "sha512.h"

#include <string.h>

namespace {

typedef symstore_u64 u64;

// A 64-bit constant from two 32-bit halves: a plain 64-bit literal needs C++11 (or -Wlong-long noise).
#define W(hi, lo) ((u64(hi) << 32) | u64(lo))

const u64 K[80] = {
    W(0x428a2f98u, 0xd728ae22u), W(0x71374491u, 0x23ef65cdu), W(0xb5c0fbcfu, 0xec4d3b2fu), W(0xe9b5dba5u, 0x8189dbbcu),
    W(0x3956c25bu, 0xf348b538u), W(0x59f111f1u, 0xb605d019u), W(0x923f82a4u, 0xaf194f9bu), W(0xab1c5ed5u, 0xda6d8118u),
    W(0xd807aa98u, 0xa3030242u), W(0x12835b01u, 0x45706fbeu), W(0x243185beu, 0x4ee4b28cu), W(0x550c7dc3u, 0xd5ffb4e2u),
    W(0x72be5d74u, 0xf27b896fu), W(0x80deb1feu, 0x3b1696b1u), W(0x9bdc06a7u, 0x25c71235u), W(0xc19bf174u, 0xcf692694u),
    W(0xe49b69c1u, 0x9ef14ad2u), W(0xefbe4786u, 0x384f25e3u), W(0x0fc19dc6u, 0x8b8cd5b5u), W(0x240ca1ccu, 0x77ac9c65u),
    W(0x2de92c6fu, 0x592b0275u), W(0x4a7484aau, 0x6ea6e483u), W(0x5cb0a9dcu, 0xbd41fbd4u), W(0x76f988dau, 0x831153b5u),
    W(0x983e5152u, 0xee66dfabu), W(0xa831c66du, 0x2db43210u), W(0xb00327c8u, 0x98fb213fu), W(0xbf597fc7u, 0xbeef0ee4u),
    W(0xc6e00bf3u, 0x3da88fc2u), W(0xd5a79147u, 0x930aa725u), W(0x06ca6351u, 0xe003826fu), W(0x14292967u, 0x0a0e6e70u),
    W(0x27b70a85u, 0x46d22ffcu), W(0x2e1b2138u, 0x5c26c926u), W(0x4d2c6dfcu, 0x5ac42aedu), W(0x53380d13u, 0x9d95b3dfu),
    W(0x650a7354u, 0x8baf63deu), W(0x766a0abbu, 0x3c77b2a8u), W(0x81c2c92eu, 0x47edaee6u), W(0x92722c85u, 0x1482353bu),
    W(0xa2bfe8a1u, 0x4cf10364u), W(0xa81a664bu, 0xbc423001u), W(0xc24b8b70u, 0xd0f89791u), W(0xc76c51a3u, 0x0654be30u),
    W(0xd192e819u, 0xd6ef5218u), W(0xd6990624u, 0x5565a910u), W(0xf40e3585u, 0x5771202au), W(0x106aa070u, 0x32bbd1b8u),
    W(0x19a4c116u, 0xb8d2d0c8u), W(0x1e376c08u, 0x5141ab53u), W(0x2748774cu, 0xdf8eeb99u), W(0x34b0bcb5u, 0xe19b48a8u),
    W(0x391c0cb3u, 0xc5c95a63u), W(0x4ed8aa4au, 0xe3418acbu), W(0x5b9cca4fu, 0x7763e373u), W(0x682e6ff3u, 0xd6b2b8a3u),
    W(0x748f82eeu, 0x5defb2fcu), W(0x78a5636fu, 0x43172f60u), W(0x84c87814u, 0xa1f0ab72u), W(0x8cc70208u, 0x1a6439ecu),
    W(0x90befffau, 0x23631e28u), W(0xa4506cebu, 0xde82bde9u), W(0xbef9a3f7u, 0xb2c67915u), W(0xc67178f2u, 0xe372532bu),
    W(0xca273eceu, 0xea26619cu), W(0xd186b8c7u, 0x21c0c207u), W(0xeada7dd6u, 0xcde0eb1eu), W(0xf57d4f7fu, 0xee6ed178u),
    W(0x06f067aau, 0x72176fbau), W(0x0a637dc5u, 0xa2c898a6u), W(0x113f9804u, 0xbef90daeu), W(0x1b710b35u, 0x131c471bu),
    W(0x28db77f5u, 0x23047d84u), W(0x32caab7bu, 0x40c72493u), W(0x3c9ebe0au, 0x15c9bebcu), W(0x431d67c4u, 0x9c100d4cu),
    W(0x4cc5d4beu, 0xcb3e42b6u), W(0x597f299cu, 0xfc657e2au), W(0x5fcb6fabu, 0x3ad6faecu), W(0x6c44198cu, 0x4a475817u),
};

inline u64 rotr(u64 x, unsigned int n) { return (x >> n) | (x << (64 - n)); }

}

void Sha512::reset()
{
    m_state[0] = W(0x6a09e667u, 0xf3bcc908u); m_state[1] = W(0xbb67ae85u, 0x84caa73bu);
    m_state[2] = W(0x3c6ef372u, 0xfe94f82bu); m_state[3] = W(0xa54ff53au, 0x5f1d36f1u);
    m_state[4] = W(0x510e527fu, 0xade682d1u); m_state[5] = W(0x9b05688cu, 0x2b3e6c1fu);
    m_state[6] = W(0x1f83d9abu, 0xfb41bd6bu); m_state[7] = W(0x5be0cd19u, 0x137e2179u);
    m_bytes = 0;
    m_used = 0;
}

void Sha512::block(const unsigned char *p)
{
    u64 w[80];
    for (int i = 0; i < 16; ++i) {
        u64 v = 0;
        for (int j = 0; j < 8; ++j)
            v = (v << 8) | p[i * 8 + j];
        w[i] = v;
    }
    for (int i = 16; i < 80; ++i) {
        const u64 s0 = rotr(w[i - 15], 1) ^ rotr(w[i - 15], 8) ^ (w[i - 15] >> 7);
        const u64 s1 = rotr(w[i - 2], 19) ^ rotr(w[i - 2], 61) ^ (w[i - 2] >> 6);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    u64 a = m_state[0], b = m_state[1], c = m_state[2], d = m_state[3];
    u64 e = m_state[4], f = m_state[5], g = m_state[6], h = m_state[7];
    for (int i = 0; i < 80; ++i) {
        const u64 S1 = rotr(e, 14) ^ rotr(e, 18) ^ rotr(e, 41);
        const u64 ch = (e & f) ^ (~e & g);
        const u64 t1 = h + S1 + ch + K[i] + w[i];
        const u64 S0 = rotr(a, 28) ^ rotr(a, 34) ^ rotr(a, 39);
        const u64 maj = (a & b) ^ (a & c) ^ (b & c);
        const u64 t2 = S0 + maj;
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    m_state[0] += a; m_state[1] += b; m_state[2] += c; m_state[3] += d;
    m_state[4] += e; m_state[5] += f; m_state[6] += g; m_state[7] += h;
}

void Sha512::update(const void *data, size_t len)
{
    const unsigned char *p = static_cast<const unsigned char *>(data);
    m_bytes += len;
    while (len > 0) {
        size_t take = 128 - m_used;
        if (take > len)
            take = len;
        memcpy(m_buf + m_used, p, take);
        m_used += (unsigned int)take;
        p += take;
        len -= take;
        if (m_used == 128) {
            block(m_buf);
            m_used = 0;
        }
    }
}

void Sha512::final(unsigned char out[64])
{
    const u64 bits = m_bytes << 3;
    m_buf[m_used++] = 0x80;
    if (m_used > 112) {
        memset(m_buf + m_used, 0, 128 - m_used);
        block(m_buf);
        m_used = 0;
    }
    // The length field is 128 bits; the top 64 are zero for anything we hash.
    memset(m_buf + m_used, 0, 120 - m_used);
    for (int i = 0; i < 8; ++i)
        m_buf[120 + i] = (unsigned char)(bits >> (56 - 8 * i));
    block(m_buf);
    for (int i = 0; i < 8; ++i)
        for (int j = 0; j < 8; ++j)
            out[i * 8 + j] = (unsigned char)(m_state[i] >> (56 - 8 * j));
    reset();
}
