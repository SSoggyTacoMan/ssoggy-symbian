# Performance budget (N8, 680 MHz ARM11)

Status words are exact: *compile-checked*, *rendered*, **not verified on N8**. Budgets are
limits to stay under; device numbers come only from the owner's N8 run ([HARDWARE.md](HARDWARE.md)).

## Budget

- Heap cap **32 MB** (`EPOCHEAPSIZE 0x40000 0x2000000` in `phone/Symstore.pro`) — the store lists
  whole catalogs, so this is the tightest of the apps.
- Rows stay shallow: no `Loader`, `clip` or animations inside list delegates; `sourceSize` on
  every cover/icon `Image` (covers come from the signed catalog, never re-scaled on the UI thread).
- Nothing large is decoded on the UI thread: the catalog is parsed in `js/Catalog.js` (validated,
  entries over the limits skipped, not fatal), downloads go to a file and are SHA-256-checked
  before the system installer opens them.
- Ed25519 signature of `catalog.json` is verified in C++ (`src/ed25519.cpp`) before the catalog
  is shown; an unsigned catalog is refused once any signed one was seen (`sig/seen`).
- Network: only the configured relay host and `github.com`/`*.githubusercontent.com` on the
  first request **and every redirect** (`src/fetcher.cpp`), bounded redirects, bounded bodies,
  TLS with TOFU pinning for the relay only.

## Checks

- `node --test phone/tests/*.test.js` — catalog validation, guards (29 passed on 2026-12-12).
- `python3 phone/tools/qmlcheck.py phone/qml` — syntax + PlainText/ES3/sourceSize/import guards.
- `python3 -m unittest discover -s tools` — catalog build/sign/verify tools (48 tests).
- C++ unit tests: `phone/tests` (`sha256_test.cpp`, `ed25519_test.cpp`), built with the host
  compiler; see the store README.
- `shellcheck tools/collect.sh`.
