#ifndef SYMSTORE_VERSION_H
#define SYMSTORE_VERSION_H
// Keep in step with VERSION in Symstore.pro (a string define does not survive the .mmp quoting);
// tools/test_store_tools.py checks that they agree.
#define STORE_VERSION "1.0.0"
// Direct mode fetches <repo>'s Latest release: .../releases/latest/download/<file>.
#define STORE_REPO "SSoggyTacoMan/ssoggy-symbian"
// Relay mode: the a1 server (relay/deploy/nginx-store.conf), TLS on its own port, certificate pinned on first use.
#define STORE_DEFAULT_RELAY_HOST "belle.ssoggy.com"
#define STORE_DEFAULT_RELAY_PORT 9447
// The manager's own entry in catalog.json (apps/store/catalog/apps.json).
#define STORE_SELF_ID "symstore"
#endif
