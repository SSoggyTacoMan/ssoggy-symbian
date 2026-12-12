/* Host-side test driver for ra_sha256 (phone/native/racrypto.c, vendored mbedtls).
 *
 * Reads one hex-encoded input per line from stdin, prints the SHA-256 hex of each.
 * sha256_test.py compares against hashlib, including vectors and a long input.
 *
 *   cc -O1 -o build-test/sha256 native/tests/sha256_main.c native/racrypto.c \
 *      <the mbedtls library subset listed in symbiscord.pro> -I native -I 3rdparty/mbedtls/include
 */
#include <stdio.h>
#include <string.h>

#include "../racrypto.h"

static int unhex(const char *in, unsigned char *out, size_t cap)
{
    size_t n = strlen(in);
    if (n % 2 || n / 2 > cap)
        return -1;
    for (size_t i = 0; i < n / 2; i++) {
        unsigned v;
        if (sscanf(in + 2 * i, "%2x", &v) != 1)
            return -1;
        out[i] = (unsigned char)v;
    }
    return (int)(n / 2);
}

int main(void)
{
    char line[2 * 1024 * 1024 + 2];
    unsigned char buf[1024 * 1024];
    unsigned char hash[32];
    while (fgets(line, sizeof(line), stdin)) {
        size_t n = strlen(line);
        while (n && (line[n - 1] == '\n' || line[n - 1] == '\r'))
            line[--n] = 0;
        int len = unhex(line, buf, sizeof(buf));
        if (len < 0) {
            printf("BADHEX\n");
            continue;
        }
        ra_sha256(buf, (size_t)len, hash);
        for (int i = 0; i < 32; i++)
            printf("%02x", hash[i]);
        printf("\n");
    }
    return 0;
}
