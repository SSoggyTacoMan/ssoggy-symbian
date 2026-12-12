# CLAUDE.md: working on Symstore

- Run the release-tool tests with `python3 -m unittest discover -s apps/store/tools`; they also check that each app's UID3, workflow and artifact name agree with `catalog/apps.json`.
- Run the phone-logic tests with `node --test apps/store/phone/tests/*.test.js` (Node 24, as in CI, takes no folder), and the SHA-256 test as the README shows.
- Check QML with `python3 apps/spotify/phone/tools/qmlcheck.py apps/store/phone/qml`.
- Keep the phone C++ to what Symbian's GCCE 4.4 and Qt 4.7 accept: no C++11 (`auto`, `nullptr`, lambdas, `override`), no `QStringLiteral`, `SIGNAL`/`SLOT` string connects, `int`/`double` (not `qint64`) in signals QML uses.
- When adding a file under `phone/src` or `phone/qml`, list it in `Symstore.pro` / `app.qrc`; a test fails if you forget.
- Keep `STORE_VERSION` in `phone/src/version.h` equal to `VERSION` in `Symstore.pro` (tested).
- Never make the store re-sign or repackage a `.sis`: upgrades need the original certificate and vendor.
- The catalog is remote data. QML passes file names, never URLs, to `Fetcher`; keep it that way.
- a1 is shared with other tenants: only add `nginx-store.conf`, never edit another site's config, run `nginx -t` before a reload.
- Never create a release by hand: `store-release.yml` is the only thing that publishes `store/build-N`.
- Run the catalog-signature test with `c++ -std=c++98 -pedantic -I../src ed25519_test.cpp ../src/ed25519.cpp ../src/sha512.cpp && ./a.out fixtures` from `phone/tests`.
- Never put the private signing key (`STORE_SIGNING_KEY`, kept in the 1Password Environment "ssoggy-symbian store signing") in chat, logs, tests or git; the tests sign with the RFC 8032 test key only.
- `Fetcher` must check `catalog.json.sig` on the raw bytes before QML sees a catalog; set `STORE_ACCEPT_UNSIGNED_CATALOG` to 0 in any version after 1.1.0 (tested).
- `store-bundle-sis.yml` only attaches `Symstore-full.sis` to a release `store-release.yml` already published; it never makes a release or edits `catalog.json`. The bundle folder name in `Symstore.pro` and `bundle.cpp` must stay equal (tested), and a bundled catalog is always taken signed.
- Performance budget (N8, 680 MHz ARM11): heap cap 32 MB (`EPOCHEAPSIZE 0x40000 0x2000000` in `phone/Symstore.pro`) — the store lists whole catalogs, so keep rows shallow, `sourceSize` on every cover/icon `Image` (covers come from the signed catalog), and decode nothing large on the UI thread.
