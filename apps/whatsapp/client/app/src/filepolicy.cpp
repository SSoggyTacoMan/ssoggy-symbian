#include "filepolicy.h"

#include <ctype.h>
#include <string.h>

namespace belle {

static const char *const kOpenable[] = {
    "pdf", "txt", "csv", "rtf",
    "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "odp",
    "jpg", "jpeg", "png", "gif", "bmp",
    "mp3", "m4a", "aac", "amr", "wav",
    "mp4", "m4v", "3gp",
    0
};

// Length of S, but no further than MAX.
static size_t lengthUpTo(const char *s, size_t max)
{
    size_t n = 0;
    while (n < max && s[n])
        ++n;
    return n;
}

bool openableExtension(const char *ext)
{
    if (!ext)
        return false;
    char low[8];
    const size_t n = lengthUpTo(ext, sizeof low);
    if (n == 0 || n >= sizeof low)
        return false;
    for (size_t i = 0; i < n; ++i)
        low[i] = (char)tolower((unsigned char)ext[i]);
    low[n] = '\0';
    for (int i = 0; kOpenable[i]; ++i)
        if (strcmp(low, kOpenable[i]) == 0)
            return true;
    return false;
}

static bool starts(const unsigned char *h, size_t n, const char *sig, size_t len)
{
    return n >= len && memcmp(h, sig, len) == 0;
}

static bool contains(const unsigned char *h, size_t n, const char *needle)
{
    const size_t len = lengthUpTo(needle, n + 1);
    for (size_t i = 0; i + len <= n; ++i)
        if (memcmp(h + i, needle, len) == 0)
            return true;
    return false;
}

static bool is(const char *ext, const char *a)
{
    return strcmp(ext, a) == 0;
}

static bool looksLikeText(const unsigned char *h, size_t n)
{
    size_t i = 0;
    if (n >= 3 && h[0] == 0xEF && h[1] == 0xBB && h[2] == 0xBF)
        i = 3;   // UTF-8 byte order mark
    for (size_t j = 0; j < n; ++j)
        if (h[j] == 0)
            return false;
    while (i < n && (h[i] == ' ' || h[i] == '\t' || h[i] == '\r' || h[i] == '\n'))
        ++i;
    return i >= n || h[i] != '<';   // a page or an SVG would go to the browser
}

bool contentMatches(const char *ext, const unsigned char *head, size_t n)
{
    if (!openableExtension(ext) || !head || n == 0)
        return false;
    char e[8];
    const size_t len = lengthUpTo(ext, sizeof e - 1);
    for (size_t i = 0; i < len; ++i)
        e[i] = (char)tolower((unsigned char)ext[i]);
    e[len] = '\0';
    const unsigned char *h = head;

    if (is(e, "pdf"))
        return starts(h, n, "%PDF-", 5);
    if (is(e, "jpg") || is(e, "jpeg"))
        return n >= 3 && h[0] == 0xFF && h[1] == 0xD8 && h[2] == 0xFF;
    if (is(e, "png"))
        return starts(h, n, "\x89PNG\r\n\x1a\n", 8);
    if (is(e, "gif"))
        return starts(h, n, "GIF87a", 6) || starts(h, n, "GIF89a", 6);
    if (is(e, "bmp"))
        return starts(h, n, "BM", 2);
    if (is(e, "mp4") || is(e, "m4v") || is(e, "m4a") || is(e, "3gp"))
        return n >= 12 && memcmp(h + 4, "ftyp", 4) == 0;
    if (is(e, "mp3"))
        return starts(h, n, "ID3", 3) || (n >= 2 && h[0] == 0xFF && (h[1] & 0xE0) == 0xE0);
    if (is(e, "aac"))
        return starts(h, n, "ADIF", 4) || (n >= 2 && h[0] == 0xFF && (h[1] & 0xF6) == 0xF0);
    if (is(e, "amr"))
        return starts(h, n, "#!AMR", 5);
    if (is(e, "wav"))
        return n >= 12 && memcmp(h, "RIFF", 4) == 0 && memcmp(h + 8, "WAVE", 4) == 0;
    if (is(e, "doc") || is(e, "xls") || is(e, "ppt"))
        return starts(h, n, "\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1", 8);
    if (is(e, "docx") || is(e, "xlsx") || is(e, "pptx") || is(e, "odt") || is(e, "ods") || is(e, "odp"))
        // a ZIP, but not a Java archive (META-INF/MANIFEST.MF) or a web widget (Info.plist)
        return starts(h, n, "PK\x03\x04", 4) && !contains(h, n, "META-INF/MANIFEST.MF")
               && !contains(h, n, "Info.plist");
    if (is(e, "rtf"))
        return starts(h, n, "{\\rtf", 5);
    if (is(e, "txt") || is(e, "csv"))
        return looksLikeText(h, n);
    return false;
}

}
