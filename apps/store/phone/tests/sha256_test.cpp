// Desktop test for src/sha256.cpp:  c++ -Wall -Wextra -std=c++98 -I../src sha256_test.cpp ../src/sha256.cpp && ./a.out
#include <stdio.h>
#include <string.h>
#include <string>
#include "sha256.h"

static int failures = 0;

static std::string hexOf(const void *data, size_t len, size_t chunk)
{
    Sha256 s;
    const unsigned char *p = static_cast<const unsigned char *>(data);
    if (chunk == 0)
        chunk = len ? len : 1;
    for (size_t off = 0; off < len; off += chunk)
        s.update(p + off, (len - off < chunk) ? (len - off) : chunk);
    char out[65];
    s.finalHex(out);
    return out;
}

static void check(const char *name, const std::string &got, const char *want)
{
    if (got != want) {
        printf("FAIL %s\n  got  %s\n  want %s\n", name, got.c_str(), want);
        ++failures;
    } else {
        printf("ok   %s\n", name);
    }
}

int main()
{
    check("empty", hexOf("", 0, 0), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    check("abc", hexOf("abc", 3, 0), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    const char *two = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";   // 56 bytes: padding spills into a 2nd block
    check("56-byte", hexOf(two, strlen(two), 0), "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
    check("56-byte in 1-byte chunks", hexOf(two, strlen(two), 1), "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
    std::string million(1000000, 'a');
    check("million a", hexOf(million.data(), million.size(), 0), "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    check("million a in 4093-byte chunks", hexOf(million.data(), million.size(), 4093), "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    // reuse after final(): the object resets itself
    Sha256 s;
    s.update("abc", 3);
    char a[65], b[65];
    s.finalHex(a);
    s.update("abc", 3);
    s.finalHex(b);
    check("reuse", std::string(b), a);
    return failures ? 1 : 0;
}
