#ifndef BELLE_VERSION_H
#define BELLE_VERSION_H
// Keep in step with VERSION in Symchat.pro (a string define does not survive the .mmp quoting).
#define BELLE_VERSION "1.1.0"
// The server new phones join: friends only type their invite code. Self-hosters change this
// (or pick "Use another server" in the app).
#define BELLE_DEFAULT_SERVER "symchat.ssoggy.com"
// The same server's earlier name. Installed copies saved it; they move to the name above on start.
// Its DNS record has to stay for copies that have not been updated.
#define BELLE_OLD_SERVER "belle.ssoggy.com"
// A bare host name means a relay behind the TLS proxy on this port (see gateway/nginx-belle-chat.conf).
#define BELLE_TLS_PORT 9445
#endif
