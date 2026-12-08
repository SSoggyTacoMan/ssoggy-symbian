# Symstore

An on-phone store for our Symbian apps. One manager app lists Symchat, Symspot and Symbiscord (and
itself), shows which are installed and which have updates, downloads the `.sis` from GitHub, checks its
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
| `Symchat.sis`, `symspot.sis`, `Symbiscord.sis` | the apps, byte-for-byte what their build workflows produced |
| `catalog.json` | what the manager reads: id, name, UID3, version, build counter, size, sha256, changelog |
| `symspot-LICENSE.txt`, `symspot-NOTICE.txt` | Symspot is GPL-3.0; its licence files travel with it |

```
whatsapp-/spotify-/discord-/store-build-sis.yml     each builds its .sis, uploads it (+ meta.json) as a workflow artifact
        |  workflow_run (a build on main succeeded)
        v
store-release.yml  ->  tools/collect.sh   newest artifact per app, the previous store release, old per-app releases
                   ->  tools/build_catalog.py   highest build wins; an unchanged app keeps the previous release's exact file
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

| | Direct (default) | Relay (fallback) |
|---|---|---|
| Goes to | `github.com/.../releases/latest/download/` | `https://belle.ssoggy.com:9447/store/` (a1, [relay/deploy](relay/deploy)) |
| Phone needs | TLS 1.2 and current root certificates: Reborn CFW | TLS 1.0, any Belle |
| Certificate | normal validation, no exceptions | self-signed, pinned on first use |

The app never takes a URL from the catalog: QML names a file and the C++ fetcher maps it onto the chosen
backend, follows redirects only to github.com / `*.githubusercontent.com` over https (relay: only its own host),
streams into `<name>.part` while hashing, and renames only after the size and SHA-256 match the catalog.
`Installer` hashes the file again right before opening it (the download folder is public), then opens it with the
system installer, which shows its own prompt.

## Layout

```
catalog/apps.json       what the store lists: ids, UID3s, workflows, artifact names (single source of truth)
phone/                  the manager: Qt 4.7 + Qt Quick 1.1 + Symbian components (Symstore.pro, src/, qml/)
  src/fetcher.*           network, redirects, pinning, hashing      src/sisregistry.*  installed version by UID
  src/installer.*         hand-off to the installer, free space      src/sha256.*       Qt 4 has no SHA-256
  qml/js/Catalog.js       parsing and "update?" logic (no Qt, unit-tested)
tools/                  make_meta.py, build_catalog.py, collect.sh, tests
relay/deploy/           nginx server block + README for a1
ci/build-qt.cmd         the Windows build (SDK assembled by apps/whatsapp/ci)
```

## Develop

```sh
python3 -m unittest discover -s apps/store/tools          # release tools + repo consistency (UIDs, workflows, file lists)
node --test apps/store/phone/tests/*.test.js                    # catalog parsing, version compare, update state
python3 apps/spotify/phone/tools/qmlcheck.py apps/store/phone/qml
cd apps/store/phone/tests && c++ -std=c++98 -I../src sha256_test.cpp ../src/sha256.cpp && ./a.out
```

The C++ and QML run only on a Qt 4.7 Symbian build (CI: `store-build-sis.yml`); there is no Qt 4 on a desktop to
compile it against. Off-device, `SisRegistry` reads `SYMSTORE_FAKE_INSTALLED="0xE1B3C4A2=1.1.0"` instead.

**Adding an app:** add an entry to `catalog/apps.json`, make its build workflow upload a `<name>-sis` artifact with
a `meta.json` (`tools/make_meta.py`, see the existing workflows), add its workflow name to `store-release.yml`'s
`workflow_run` list. `RepoConsistencyTests` checks the pieces agree.

## Phone checklist (what is still unproven)

These are the assumptions no desktop test can settle. Settings > Test this phone covers 1 to 4.

1. HTTPS to github.com works from the app on Reborn CFW and follows the redirect to the asset host (the TLS 1.2
   patch was never confirmed on hardware, see `apps/discord/docs/DIRECT-MODE.md`). If not: switch to Relay.
2. A `.sis` downloaded to `E:\Symstore` opens in the installer from `QDesktopServices::openUrl` (the
   `RApaLsSession::StartDocument` fallback is in place but equally untried).
3. `RSisRegistryEntry` finds an installed app by its UID3 without capabilities (the test looks up Symstore itself).
4. The relay, on a1 (port open, certificate pinned).
5. An update of Symchat/Symspot/Symbiscord installs over the sideloaded copy (needs the same certificate and vendor).
6. Self-update: Symstore installs over itself while running.
7. `store-release.yml` on GitHub: first run is `store/build-1`, seeded from the existing releases.
