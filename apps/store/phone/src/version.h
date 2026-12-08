#ifndef SYMSTORE_VERSION_H
#define SYMSTORE_VERSION_H
// Keep in step with VERSION in Symstore.pro (a string define does not survive the .mmp quoting);
// tools/test_store_tools.py checks that they agree.
#define STORE_VERSION "1.1.0"
// Direct mode fetches <repo>'s Latest release: .../releases/latest/download/<file>.
#define STORE_REPO "SSoggyTacoMan/ssoggy-symbian"
// Relay mode: the a1 server (relay/deploy/nginx-store.conf), TLS on its own port, certificate pinned on first use.
#define STORE_DEFAULT_RELAY_HOST "belle.ssoggy.com"
#define STORE_DEFAULT_RELAY_PORT 9447
// The manager's own entry in catalog.json (apps/store/catalog/apps.json).
#define STORE_SELF_ID "symstore"

// catalog.json is signed by store-release.yml (tools/sign_catalog.py, the STORE_SIGNING_KEY secret) and
// Fetcher checks catalog.json.sig against this Ed25519 public key before QML sees the catalog. A new key
// needs a new Symstore build: see "Signing the catalog" in apps/store/README.md.
#define STORE_CATALOG_PUBLIC_KEY {0x9e, 0x9a, 0x5b, 0xd8, 0x6e, 0xd1, 0x27, 0x69, 0x4a, 0xf4, 0xc7, 0x86, \
                                  0x67, 0xf9, 0x44, 0xe6, 0xdc, 0x8e, 0xa8, 0xce, 0xdf, 0xf9, 0x4b, 0x87, \
                                  0xab, 0x31, 0x06, 0x75, 0xd1, 0xd3, 0x32, 0xd4}
// Rollout (apps/store/README.md, "Signing the catalog"): 1.1.0, the first build that checks signatures,
// still takes a catalog that has NO signature file (404), so it works against a release made before
// signing started. A signature that is there but wrong is always refused, and once this phone has seen
// one good signature it never takes an unsigned catalog again. Set to 0 in the next version:
// tools/test_sign_catalog.py fails if it is still 1 after STORE_VERSION moves past 1.1.0.
#define STORE_ACCEPT_UNSIGNED_CATALOG 1
#endif
