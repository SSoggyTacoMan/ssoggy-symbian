#ifndef FILEPOLICY_H
#define FILEPOLICY_H

#include <stddef.h>

namespace belle {

// Whether a received file with this extension (no dot, any case) may be handed to the phone's own apps.
// An allow-list of things that are only viewed or played: on Symbian, opening a .sis/.sisx starts the
// software installer, .jar/.jad start Java, .wgz installs a widget, .html runs script with file:// rights.
// The sender picks the file name, so anything not on the list is saved but never opened from here.
bool openableExtension(const char *ext);

// Whether the first bytes of a file (HEAD, N bytes, ideally 4096) are what EXT claims to be. Symbian picks the
// app for a file by its content too (data recognizers), so a SIS installer renamed "menu.pdf" must not pass:
// every allowed type has to show its own signature (%PDF-, JPEG/PNG/GIF/BMP, MP4 "ftyp", OLE, ZIP that is not a
// Java archive or widget, ...); text must have no NUL byte and must not start like HTML.
bool contentMatches(const char *ext, const unsigned char *head, size_t n);

}

#endif
