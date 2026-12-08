// Desktop test for src/ed25519.cpp and src/sha512.cpp:
//   c++ -Wall -Wextra -std=c++98 -pedantic -I../src ed25519_test.cpp ../src/ed25519.cpp ../src/sha512.cpp && ./a.out
// RFC 8032 section 7.1 vectors, FIPS 180-2 SHA-512 vectors, and the catalog signature file that
// apps/store/tools/sign_catalog.py writes (fixtures/, signed with the RFC 8032 test 1 key).
// Every way a signature can be wrong has to come out as "invalid": the check fails closed.
#include <stdio.h>
#include <string.h>
#include <string>
#include "ed25519.h"
#include "sha512.h"

static int failures = 0;

static void check(const char *name, bool ok)
{
    printf("%s %s\n", ok ? "ok  " : "FAIL", name);
    if (!ok)
        ++failures;
}

static std::string unhex(const char *hex)
{
    std::string out;
    for (size_t i = 0; hex[i] && hex[i + 1]; i += 2) {
        unsigned int b = 0;
        sscanf(hex + i, "%2x", &b);
        out += char(b);
    }
    return out;
}

static std::string hexOf(const unsigned char *p, size_t n)
{
    // No sprintf: macOS deprecates it, and snprintf is not C++98.
    static const char digits[] = "0123456789abcdef";
    std::string out;
    for (size_t i = 0; i < n; ++i) {
        out += digits[p[i] >> 4];
        out += digits[p[i] & 15];
    }
    return out;
}

static const unsigned char *u(const std::string &s)
{
    return reinterpret_cast<const unsigned char *>(s.data());
}

static std::string sha512Hex(const std::string &data, size_t chunk)
{
    Sha512 h;
    if (chunk == 0)
        chunk = data.size() ? data.size() : 1;
    for (size_t off = 0; off < data.size(); off += chunk)
        h.update(data.data() + off, data.size() - off < chunk ? data.size() - off : chunk);
    unsigned char out[64];
    h.final(out);
    return hexOf(out, 64);
}

static bool readFile(const std::string &path, std::string &out)
{
    FILE *f = fopen(path.c_str(), "rb");
    if (!f)
        return false;
    char buf[4096];
    size_t n;
    out.clear();
    while ((n = fread(buf, 1, sizeof buf, f)) > 0)
        out.append(buf, n);
    fclose(f);
    return true;
}

struct Vector {
    const char *name, *pk, *msg, *sig;
};

// RFC 8032 7.1, TEST 1 to 3 and TEST SHA(abc).
static const Vector vectors[] = {
    {"RFC 8032 test 1 (empty message)",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"},
    {"RFC 8032 test 2 (1 byte)",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"},
    {"RFC 8032 test 3 (2 bytes)",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"},
    {"RFC 8032 test SHA(abc) (64 bytes)",
     "ec172b93ad5e563bf4932c70e1245034c35467ef2efd4d64ebf819683467e2bf",
     "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f",
     "dc2a4459e7369633a52b1bf277839a00201009a3efbf3ecb69bea2186c26b58909351fc9ac90b3ecfdfbc7c66431e0303dca179c138ac17ad9bef1177331a704"},
};

int main(int argc, char **argv)
{
    // SHA-512 (FIPS 180-2), including padding that spills into a second block and odd chunking.
    check("sha512 empty", sha512Hex("", 0) ==
          "cf83e1357eefb8bdf1542850d66d8007d620e4050b5715dc83f4a921d36ce9ce47d0d13c5d85f2b0ff8318d2877eec2f63b931bd47417a81a538327af927da3e");
    check("sha512 abc", sha512Hex("abc", 0) ==
          "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f");
    const std::string two = "abcdefghbcdefghicdefghijdefghijkefghijklfghijklmghijklmnhijklmnoijklmnopjklmnopqklmnopqrlmnopqrsmnopqrstnopqrstu";
    const char *twoWant = "8e959b75dae313da8cf4f72814fc143f8f7779c6eb9f7fa17299aeadb6889018501d289e4900f7e4331b99dec4b5433ac7d329eeb6dd26545e96e55b874be909";
    check("sha512 112 bytes", sha512Hex(two, 0) == twoWant);
    check("sha512 112 bytes in 1-byte chunks", sha512Hex(two, 1) == twoWant);
    const std::string million(1000000, 'a');
    check("sha512 million a in 4093-byte chunks", sha512Hex(million, 4093) ==
          "e718483d0ce769644e2e42c7bc15b4638e1f98b13b2044285632a803afa973ebde0ff244877ea60a4cb0432ce577c31beb009c5c2c49aa2e4eadb217ad8cc09b");

    for (size_t i = 0; i < sizeof vectors / sizeof vectors[0]; ++i) {
        const Vector &v = vectors[i];
        const std::string pk = unhex(v.pk), msg = unhex(v.msg), sig = unhex(v.sig);
        check(v.name, ed25519Verify(u(sig), u(msg), msg.size(), u(pk)));

        std::string bad = msg + "x";
        check((std::string(v.name) + ": longer message is refused").c_str(),
              !ed25519Verify(u(sig), u(bad), bad.size(), u(pk)));
        if (!msg.empty()) {
            bad = msg;
            bad[0] = char(bad[0] ^ 1);
            check((std::string(v.name) + ": flipped message bit is refused").c_str(),
                  !ed25519Verify(u(sig), u(bad), bad.size(), u(pk)));
        }
        for (int byte = 0; byte < 64; byte += 21) {
            std::string s = sig;
            s[byte] = char(s[byte] ^ 0x10);
            check((std::string(v.name) + ": flipped signature bit is refused").c_str(),
                  !ed25519Verify(u(s), u(msg), msg.size(), u(pk)));
        }
        const std::string otherPk = unhex(vectors[(i + 1) % 4].pk);
        check((std::string(v.name) + ": another key is refused").c_str(),
              !ed25519Verify(u(sig), u(msg), msg.size(), u(otherPk)));
    }

    // S + L: the same point, a different encoding. RFC 8032 says refuse it (TweetNaCl alone would accept).
    {
        const std::string pk = unhex(vectors[0].pk);
        std::string sig = unhex(vectors[0].sig);
        static const unsigned char L[32] = {0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58, 0xd6, 0x9c, 0xf7, 0xa2,
                                            0xde, 0xf9, 0xde, 0x14, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x10};
        unsigned int carry = 0;
        for (int i = 0; i < 32; ++i) {
            const unsigned int t = (unsigned char)sig[32 + i] + L[i] + carry;
            sig[32 + i] = char(t & 0xff);
            carry = t >> 8;
        }
        check("S + L (malleated signature) is refused", carry == 0 && !ed25519Verify(u(sig), 0, 0, u(pk)));
        const std::string zeros(64, '\0');
        check("all-zero signature is refused", !ed25519Verify(u(zeros), 0, 0, u(pk)));
        std::string notAPoint = pk;
        notAPoint[0] = 2;   // y = 2 has no x on the curve
        notAPoint.replace(1, 31, std::string(31, '\0'));
        check("a public key that is not a point is refused",
              !ed25519Verify(u(unhex(vectors[0].sig)), 0, 0, u(notAPoint)));
    }

    // The catalog.json.sig format, against the fixture the Python signer produced.
    const std::string dir = argc > 1 ? std::string(argv[1]) : std::string("fixtures");
    std::string catalog, sigFile;
    if (!readFile(dir + "/catalog.json", catalog) || !readFile(dir + "/catalog.json.sig", sigFile)) {
        printf("FAIL cannot read %s/catalog.json and catalog.json.sig\n", dir.c_str());
        return 1;
    }
    const std::string pk = unhex(vectors[0].pk);
    check("signed fixture catalog verifies",
          verifyCatalogSignature(catalog.data(), catalog.size(), sigFile.data(), sigFile.size(), u(pk)));

    std::string tampered = catalog;
    const size_t at = tampered.find("\"sha256\": \"");
    check("fixture has a sha256 to tamper with", at != std::string::npos);
    if (at != std::string::npos) {
        const size_t digit = at + 11;
        tampered[digit] = tampered[digit] == '0' ? '1' : '0';
    }
    check("tampered catalog (one sha256 digit) is refused",
          !verifyCatalogSignature(tampered.data(), tampered.size(), sigFile.data(), sigFile.size(), u(pk)));
    std::string extra = catalog + " ";
    check("catalog with a trailing byte is refused",
          !verifyCatalogSignature(extra.data(), extra.size(), sigFile.data(), sigFile.size(), u(pk)));
    check("signature under another key is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), sigFile.data(), sigFile.size(), u(unhex(vectors[1].pk))));

    std::string wrongSig = sigFile;
    wrongSig[5] = wrongSig[5] == 'a' ? 'b' : 'a';
    check("wrong signature (one hex digit changed) is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), wrongSig.data(), wrongSig.size(), u(pk)));
    const std::string otherSig = std::string(vectors[0].sig) + "\n";
    check("valid signature of another message is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), otherSig.data(), otherSig.size(), u(pk)));
    check("empty signature file is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), "", 0, u(pk)));
    const std::string bare = sigFile.substr(0, 128);
    check("signature without the newline verifies",
          verifyCatalogSignature(catalog.data(), catalog.size(), bare.data(), bare.size(), u(pk)));
    const std::string crlf = bare + "\r\n";
    check("signature with CRLF is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), crlf.data(), crlf.size(), u(pk)));
    const std::string spaced = " " + bare;
    check("signature with a leading space is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), spaced.data(), spaced.size(), u(pk)));
    std::string notHex = bare;
    notHex[10] = 'g';
    check("signature with a non-hex digit is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), notHex.data(), notHex.size(), u(pk)));
    const std::string truncated = bare.substr(0, 126);
    check("truncated signature is refused",
          !verifyCatalogSignature(catalog.data(), catalog.size(), truncated.data(), truncated.size(), u(pk)));

    return failures ? 1 : 0;
}
