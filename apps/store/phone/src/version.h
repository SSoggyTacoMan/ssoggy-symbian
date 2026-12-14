#ifndef SYMSTORE_VERSION_H
#define SYMSTORE_VERSION_H
// Keep in step with VERSION in Symstore.pro (a string define does not survive the .mmp quoting);
// tools/test_store_tools.py checks that they agree.
#define STORE_VERSION "1.1.0"
// Direct mode fetches <repo>'s Latest release: .../releases/latest/download/<file>.
#define STORE_REPO "SSoggyTacoMan/ssoggy-symbian"
// Relay mode is opt-in and ships with no host: the user enters their own relay's host in Settings.
// relay/deploy/nginx-store.conf is an optional deploy example listening on this port; no relay is live by default.
#define STORE_DEFAULT_RELAY_PORT 9447
// The manager's own entry in catalog.json (apps/store/catalog/apps.json).
#define STORE_SELF_ID "symstore"

// catalog.json is signed by store-release.yml (tools/sign_catalog.py, the STORE_SIGNING_KEY secret) and
// Fetcher checks catalog.json.sig against this Ed25519 public key before QML sees the catalog. A new key
// needs a new Symstore build: see "Signing the catalog" in apps/store/README.md.
#define STORE_CATALOG_PUBLIC_KEY {0x18, 0xe0, 0x31, 0x51, 0x2c, 0x22, 0x2a, 0x42, 0x1a, 0xf0, 0x9a, 0xb0, \
                                  0x99, 0x41, 0x36, 0x32, 0xc9, 0x5e, 0x53, 0x36, 0xa2, 0xf9, 0xc1, 0x9b, \
                                  0x9d, 0x8f, 0xd8, 0x47, 0x7a, 0x76, 0xf0, 0xa7}
// Rollout (apps/store/README.md, "Signing the catalog"): 1.1.0, the first build that checks signatures,
// still takes a catalog that has NO signature file (404), so it works against a release made before
// signing started. A signature that is there but wrong is always refused, and once this phone has seen
// one good signature it never takes an unsigned catalog again. Set to 0 in the next version:
// tools/test_sign_catalog.py fails if it is still 1 after STORE_VERSION moves past 1.1.0.
#define STORE_ACCEPT_UNSIGNED_CATALOG 1
#endif
