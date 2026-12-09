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

bool openableExtension(const char *ext)
{
    if (!ext)
        return false;
    char low[8];
    size_t n = strlen(ext);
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

}
