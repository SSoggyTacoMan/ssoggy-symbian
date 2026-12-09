#ifndef FILEPOLICY_H
#define FILEPOLICY_H

namespace belle {

// Whether a received file with this extension (no dot, any case) may be handed to the phone's own apps.
// An allow-list of things that are only viewed or played: on Symbian, opening a .sis/.sisx starts the
// software installer, .jar/.jad start Java, .wgz installs a widget, .html runs script with file:// rights.
// The sender picks the file name, so anything not on the list is saved but never opened from here.
bool openableExtension(const char *ext);

}

#endif
