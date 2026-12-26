# Symstore

An on-phone store for our Symbian apps. One manager app lists Symchat, Symspot, Symbiscord, Symbslack and
Sympress, Symao3 (and itself), shows which are installed and which have updates, downloads the `.sis` from GitHub, checks its
SHA-256 and hands it to the phone's own installer. Nokia Store closed in 2013; this is a catalog file, a
client that diffs versions, and the system installer.

Status: **built and tested on a desktop; not yet run on a phone.** The first thing to do on a phone is
Symstore > Settings > **Test this phone**, which runs every step of a real install and says which one fails
(see "Phone checklist" below). Only our own apps are listed.

## How releases work

**The GitHub Release is the store.** One release stream, `store/build-N`, marked *Latest*:

| Asset | What |
|---|---|
| `Symstore.sis` | the manager (sideload this once, everything else installs from inside it) |
| `Symstore-full.sis` | the manager with a signed copy of the apps below inside it, for a phone with no network (added a few minutes after the release, see "Bundled copy") |
| `Symchat.sis`, `symspot.sis`, `Symbiscord.sis`, `Symbslack.sis`, `Sympress.sis`, `Symao3.sis` | the apps, byte-for-byte what their build workflows produced |
| `catalog.json` | what the manager reads: id, name, UID3, version, build counter, size, sha256, changelog |
| `catalog.json.sig` | Ed25519 signature of `catalog.json` (see "Signing the catalog") |
| `symspot-LICENSE.txt`, `symspot-NOTICE.txt` | Symspot is GPL-3.0; its licence files travel with it |

```
whatsapp-/spotify-/discord-/slack-/press-/store-build-sis.yml     each builds its .sis, uploads it (+ meta.json) as a workflow artifact
        |  workflow_run (a build on main succeeded)
        v
store-release.yml  ->  tools/collect.sh   newest artifact per app, the previous store release, old per-app releases
                   ->  tools/build_catalog.py   highest build wins; an unchanged app keeps the previous release's exact file
                   ->  tools/sign_catalog.py    signs catalog.json (STORE_SIGNING_KEY), checks it against version.h's key
                   ->  draft release, upload, publish as Latest, then fetch it back anonymously and compare hashes
```

Why the assets are in a release and not just artifacts: workflow artifacts need a login to download, even on a
public repo, so a phone can't fetch them. Release assets are anonymous. Artifacts are for people and CI; release
assets are what the manager downloads. The apps no longer make releases of their own (the 18 imported
`whatsapp/`, `spotify/`, `discord/` releases stay as history; the manager never reads them, except that the very
first `store/build-1` is seeded from the newest of them for any app that has no artifact yet).

Stable URLs, so no GitHub Pages: `https://github.com/SSoggyTacoMan/ssoggy-symbian/releases/latest/download/<file>`
(a 302 to `release-assets.githubusercontent.com`).

### Versions

The manager compares two things. The **version** is what the phone's SIS registry reports for the app's UID3
(`major.minor.build`). The **build counter** (`versionCode`, an integer from CI) tells builds apart. Each build
workflow puts the counter in the package's third version field (`make_meta.py` picks `1.1.64` from
`VERSION = 1.1.0` and build 64, the build takes it, and `sis_version.py` fails the job if the `.sis` says
otherwise), so `catalog.json` and the registry agree and the registry says exactly which build is installed.
The counter must stay under 32768, the limit of that field. Counters continue each old repo's numbering
(Symchat +31, Symspot +60, Symbiscord +28), so they only go up.

When the installed version has a build field above 0, the manager compares versions exactly: an equal version
is up to date and an older one is an update, also when the user cancelled the installer. Builds from before
the counter went into the version report 0 there and keep one version across many builds; for those, at an
equal version, the manager uses the build it last handed to the installer. Such an app installed by hand
shows "Installed, build unknown" and can be installed over. Any newer build has a higher version, so it shows
as an update over them.

Upgrades over an installed copy only work if the signing certificate and vendor stay the same, so the store never
re-signs or repackages: it ships exactly what each workflow built. Symspot builds signed with Qt's expired test
certificate (no `SYMSPOT_SIGN_KEY` secret) are refused by the release.

### Bundled copy (Symstore-full.sis)

Two ways to first-install: `Symstore.sis` (43 KB; the apps then come over the network) or `Symstore-full.sis`
(about 1 MB; the same manager and the current apps in one file). Both are the same package name, UID, version and
certificate, so one installs over the other, and for self-update they are one app.

`store-bundle-sis.yml` runs after each release: it downloads that release's `catalog.json`, `catalog.json.sig` and
app `.sis` files, checks the signature and every sha256, builds Symstore with `BUNDLE_DIR` (`Symstore.pro` deploys the
folder to `!:\private\e5707e01\bundle`) and attaches `Symstore-full.sis` to the release. It builds from the commit the release's `catalog.json` names for Symstore (a release from before bundling existed is skipped with a warning); a pull request builds its own checkout as a dry run. A bundled copy that fails its hash check on the phone is remembered as bad (`bundleBad/<sha256>`), and that build is then downloaded from the store instead. The phone never reads that
asset, so a release is complete without it.

On the phone, `src/bundle.cpp` finds the folder on any drive and verifies `catalog.json.sig` against the same public
key a fetched catalog is checked with (an unsigned bundle counts as absent). The list starts from the newer of the
bundled and the cached catalog (`Catalog.startFrom`, "Came with Symstore · store/build-N" in the list). When the
build a row names is exactly the bundled one (same sha256), Install copies it out of the private folder (the
installer cannot read it there) into `E:\Symstore`, checks size and sha256 again and opens it, with no network. A
newer build in the store is downloaded as usual. Symstore itself is not in the bundle: the package is it.

### What the manager keeps

In its private settings (QSettings): the fetch path, the relay address/port/key, the pinned relay
certificate (SHA-256), the build it last handed to the installer per app, and **the last good catalog** with
the time it was fetched. So the list shows at once and offline ("Checked 2 h ago · store/build-7"); it is
validated again when read, and a download from a cached list first fetches the catalog again, so it never
asks for a build the release no longer has. Downloads go to `E:\Symstore` (`.part` until the size and hash
match); leftovers are cleared on start.

### Self-update

Symstore is in its own catalog, and the list puts a banner on top when a newer one is out. If the catalog
format ever changes (`schema` > 1), an old Symstore still reads the `symstore` entry alone and offers that
update, so no phone is stranded on a manager that can't read the store any more.

## Fetch paths

| | Direct (default) | Relay (opt-in) |
|---|---|---|
| Goes to | `github.com/.../releases/latest/download/` | `https://<relay-host>:<port>/store/` on a relay you run (see [relay/deploy](relay/deploy)) |
| Phone needs | TLS 1.2 and current root certificates: Reborn CFW | TLS 1.0, any Belle |
| Certificate | normal validation, no exceptions | self-signed, pinned on first use |

Direct is the working default and Symstore ships with no relay host configured. No Symstore relay is currently
deployed; [relay/deploy](relay/deploy) is an optional template for running your own. Relay stays off until you
choose **Relay** in Settings and enter that relay's host. If Relay is selected with a blank host, saving shows a
notice and keeps Direct; Fetcher also treats a blank host as Direct and never sends a request to an empty address.

The app never takes a URL from the catalog: QML names a file and the C++ fetcher maps it onto the chosen
backend, follows redirects only to github.com / `*.githubusercontent.com` over https (relay: only its own host),
streams into `<name>.part` while hashing, and renames only after the size and SHA-256 match the catalog.
`Installer` hashes the file again right before opening it (the download folder is public), then opens it with the
system installer, which shows its own prompt.

## Signing the catalog

The sha256 in `catalog.json` protects each `.sis` only as far as the catalog can be trusted. The relay (or
anything else between GitHub and the phone) could otherwise serve its own catalog with its own files and
matching hashes. So the release signs `catalog.json` with an **Ed25519** key, and Symstore checks the
signature before the catalog reaches QML:

- **CI:** `store-release.yml` runs `tools/sign_catalog.py sign` with the private key from the repository secret
  `STORE_SIGNING_KEY` and publishes `catalog.json.sig` (128 hex digits and a newline) next to `catalog.json`.
  Before publishing it checks the signature against the public key in `phone/src/version.h`, so a secret that
  doesn't match the phones' key fails the run instead of shipping a catalog every phone refuses. After
  publishing it downloads both files again and checks them once more. **No secret, no release:** the job's
  first step fails with "STORE_SIGNING_KEY is missing".
- **Phone:** `Fetcher` fetches `catalog.json`, then `catalog.json.sig` from the same place, and checks the bytes
  exactly as they arrived with `phone/src/ed25519.cpp` (TweetNaCl's verifier, public domain, made C++98, plus
  RFC 8032's S < L check) and `sha512.cpp` against `STORE_CATALOG_PUBLIC_KEY`. A wrong, malformed or (after the
  rollout) missing signature fails the fetch: "The catalog's signature is wrong...". The saved copy of the last
  catalog is kept only if it passed this check. Settings > Test this phone says whether the signature was checked.

### The key and the secret

The key lives in 1Password, in the Environment **ssoggy-symbian store signing**: `STORE_SIGNING_KEY` (an Ed25519
private key, PEM `-----BEGIN PRIVATE KEY-----`) and `STORE_SIGNING_PUBLIC_KEY_HEX`. Its public key is
`18e031512c222a421af09ab099413632c95e5336a2f9c19b9d8fd8477a76f0a7`, which is what `phone/src/version.h` holds.
The GitHub repository secret `STORE_SIGNING_KEY` is a copy of the 1Password value. `sign_catalog.py` takes either
that PEM or 64 hex digits.

To set (or reset) the GitHub secret from 1Password without the key passing through the clipboard or chat: mount
the Environment as a local `.env` file (1Password > Developer > Environments > Destinations > Local .env file),
then

```sh
sed -n '/BEGIN PRIVATE KEY/,/END PRIVATE KEY/p' path/to/mounted.env \
  | sed 's/^STORE_SIGNING_KEY="\{0,1\}//; s/"$//' \
  | gh secret set STORE_SIGNING_KEY --repo SSoggyTacoMan/ssoggy-symbian
```

(or GitHub > Settings > Secrets and variables > Actions > New repository secret, name `STORE_SIGNING_KEY`,
pasting the PEM). To check a key against `version.h` without publishing anything:

```sh
export STORE_SIGNING_KEY="$(sed -n '/BEGIN PRIVATE KEY/,/END PRIVATE KEY/p' path/to/mounted.env)"
python3 apps/store/tools/sign_catalog.py public-key        # must print the key in version.h
cp apps/store/phone/tests/fixtures/catalog.json /tmp/c.json
python3 apps/store/tools/sign_catalog.py sign /tmp/c.json && python3 apps/store/tools/sign_catalog.py verify /tmp/c.json /tmp/c.json.sig
```

A brand-new key: `openssl genpkey -algorithm ed25519` (PEM) or `sign_catalog.py keygen --out FILE` (hex, written
readable only by you); `sign_catalog.py public-key` prints the `#define STORE_CATALOG_PUBLIC_KEY {...}` line for
`version.h`. Keep the private key in 1Password: losing it means a new key, and a new key means a new Symstore
build that every phone has to install before it accepts catalogs signed with it.

**Changing the key** (lost or leaked): make a new pair, put the new public key in `version.h`, bump the version,
and set the secret to the new private key in the same change. Phones on the old build then refuse the new
catalog, so the user has to sideload the new `Symstore.sis` once. That is the price of a signature a relay
can't forge.

### Rollout

Symstore 1.0.0 doesn't know about signatures, and the release it reads has no `catalog.json.sig` yet. The plan:

1. **Set the secret before merging** this change. The merge builds Symstore 1.1.0, and the next
   `store-release` run publishes it with the first signed catalog. 1.0.0 phones ignore the `.sig` and offer the
   update as usual; 1.1.0 phones check it.
2. **1.1.0 only** (`STORE_ACCEPT_UNSIGNED_CATALOG 1` in `version.h`) still takes a catalog when the server has
   *no* signature file (a 404), so a 1.1.0 installed before the first signed release (a CI artifact, a
   sideload) can still fetch and update. A signature file that is there but wrong is always refused, and once
   a phone has seen one good signature (`sig/seen` in its settings) it never takes an unsigned catalog again.
   The window is: a 1.1.0 phone that has never seen a signed catalog, behind a relay that strips the `.sig`.
3. **The next version** sets `STORE_ACCEPT_UNSIGNED_CATALOG 0`, after which a missing signature fails like a
   wrong one. `tools/test_sign_catalog.py` fails if the flag is still 1 once `STORE_VERSION` moves past 1.1.0,
   so this can't be forgotten.

## Layout

```
catalog/apps.json       what the store lists: ids, UID3s, workflows, artifact names (single source of truth)
phone/                  the manager: Qt 4.7 + Qt Quick 1.1 + Symbian components (Symstore.pro, src/, qml/)
  src/fetcher.*           network, redirects, pinning, hashing      src/sisregistry.*  installed version by UID
  src/installer.*         hand-off to the installer, free space      src/sha256.*       Qt 4 has no SHA-256
  src/bundle.*            the copy inside Symstore-full.sis: signed catalog, copy-out with hash check
  src/ed25519.*, sha512.*  catalog signature check (TweetNaCl, public domain), SHA-512 for it
  qml/js/Catalog.js       parsing and "update?" logic (no Qt, unit-tested)
tools/                  make_meta.py, build_catalog.py, sign_catalog.py, collect.sh, tests
relay/deploy/           optional nginx relay deploy template + README (no relay is deployed by default)
ci/build-qt.cmd         the Windows build (SDK assembled by apps/whatsapp/ci)
```

## Develop

```sh
python3 -m unittest discover -s apps/store/tools          # release tools, signer + repo consistency (UIDs, workflows, file lists, rollout flag)
node --test apps/store/phone/tests/*.test.js                    # catalog parsing, version compare, update state

Test counts (local run, 2026-12-12): phone JS **29 node tests**, tools **50 pytest** (catalog build/sign/verify, incl. `bare_name` path-traversal guards).
python3 apps/spotify/phone/tools/qmlcheck.py apps/store/phone/qml
cd apps/store/phone/tests && c++ -std=c++98 -I../src sha256_test.cpp ../src/sha256.cpp && ./a.out
cd apps/store/phone/tests && c++ -std=c++98 -pedantic -I../src ed25519_test.cpp ../src/ed25519.cpp ../src/sha512.cpp && ./a.out fixtures
```

The C++ and QML run only on a Qt 4.7 Symbian build (CI: `store-build-sis.yml`); there is no Qt 4 on a desktop to
compile it against. Off-device, `SisRegistry` reads `SYMSTORE_FAKE_INSTALLED="0xE1B3C4A2=1.1.0"` instead.

**Adding an app:** add an entry to `catalog/apps.json`, make its build workflow upload a `<name>-sis` artifact with
a `meta.json` (`tools/make_meta.py`, see the existing workflows), add its workflow name to `store-release.yml`'s
`workflow_run` list. `RepoConsistencyTests` checks the pieces agree.

## Phone checklist (what is still unproven)

The results table for these is [docs/HARDWARE.md](docs/HARDWARE.md) — the owner fills the N8 result column. The performance budget (32 MB heap, shallow rows, no decode on the UI thread) is [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

These are the assumptions no desktop test can settle. Settings > Test this phone covers 1 to 4.

1. HTTPS to github.com works from the app on Reborn CFW and follows the redirect to the asset host (the TLS 1.2
   patch was never confirmed on hardware, see `apps/discord/docs/DIRECT-MODE.md`). If not: deploy a relay and enter its
   host under Relay.
2. A `.sis` downloaded to `E:\Symstore` opens in the installer from `QDesktopServices::openUrl` (the
   `RApaLsSession::StartDocument` fallback is in place but equally untried).
3. `RSisRegistryEntry` finds an installed app by its UID3 without capabilities (the test looks up Symstore itself).
4. A relay you deploy yourself with the [relay/deploy](relay/deploy) template (none is live by default): port open,
   certificate pinned, and the catalog signature through it (the test page says "Signature checked"). The Ed25519
   check costs one SHA-512 and two scalar multiplications; expect well under a second on the N8's 680 MHz ARM11,
   but it is unmeasured.
5. An update of Symchat/Symspot/Symbiscord installs over the sideloaded copy (needs the same certificate and vendor).
6. Self-update: Symstore installs over itself while running.
7. `store-release.yml` on GitHub: first run is `store/build-1`, seeded from the existing releases.
8. `Symstore-full.sis`: `store-bundle-sis.yml` builds it (the `BUNDLE_DIR` deployment is untried on the Symbian SDK), the
   installer accepts it, and the installed copy finds `private/e5707e01/bundle` and installs an app with the network off.
   Settings > Test this phone prints "Bundled copy: yes, in ..." when it is there.
