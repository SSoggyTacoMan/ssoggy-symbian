<!-- Approved plan (2026-12-08). Implemented the same day in apps/store, .github/workflows/store-*.yml and the three build workflows; see apps/store/README.md for what is built and what still needs a phone. Deviations from the plan are listed at the end of this file. -->
# Plan: one on-phone store for our Symbian apps (catalog + manager app)

## Context

The monorepo (`SSoggyTacoMan/ssoggy-symbian`) now publishes three separate GitHub releases streams,
each with its own `.sis` (`whatsapp/v…` Symchat.sis, `spotify/v…` symspot.sis, `discord/build-…` Symbiscord.sis).
The user asked how releases work now and whether a single on-phone manager ("our own Symbian store")
could list all our apps, fetch them from GitHub (directly on Reborn CFW or through a general relay) and show updates.

Decisions already made with the user: **both paths (direct from GitHub, relay on a1 as fallback)**, and the catalog
lists **only our own apps** (plus the manager itself).

## Answer to "how do releases work now" and the revised model (user feedback)

- Today: three separate `.sis` files in three release streams (tag prefix per app), none marked "Latest".
- **New model (user's call): the GitHub Release IS the manager.** One release stream `store/build-N`, marked Latest. Its assets:
  `Symstore.sis` (the manager), `Symchat.sis`, `symspot.sis`, `Symbiscord.sis` and `catalog.json`. The three app build workflows stop
  creating their own releases and only upload their `.sis` as **workflow artifacts** (standalone `.sis` for anyone who wants one).
- Why the assets must also sit in the release: GitHub workflow artifacts need a login to download even on a public repo, so a phone can't
  fetch them. Release assets are anonymous. Artifacts = for humans/CI; release assets = what the manager downloads.
- Bonus: with a single Latest stream, `https://github.com/SSoggyTacoMan/ssoggy-symbian/releases/latest/download/catalog.json` is a stable URL,
  so **GitHub Pages is not needed**. The manager is also just the first install: sideload `Symstore.sis` once, everything else from inside it.
- Old per-app releases (18 imported) stay as history; the manager never reads them.
- Bundling the apps into one `.sis` is still rejected: each app updates on its own, and installed apps keep separate UIDs/versions.

## Research findings

**Prior art.** Nokia Store closed in 2013. Community stores exist: *SIStore* (unofficial store with most released software;
could not read its page) and *AppList* (open-sourced client, GPL-3.0, C++/QML; backend = a PHP list endpoint returning an XML app list,
a download-counter endpoint, a static `changelog.xml`, and a static `version.xml` for the client's own self-update).
Takeaway: the proven shape is *static catalog file + client that diffs versions + download + system installer*. We can do the
same with `catalog.json` and no PHP backend. Do not copy AppList code (GPL-3.0 would pull the manager under GPL); reuse only the design.

**Installing from inside an app.** A Qt app can download a `.sis` to e.g. `E:\` and hand it to the system installer:
`QDesktopServices::openUrl(QUrl::fromLocalFile(path))` (opens the file with its handler, i.e. the installer) or, from native Symbian C++,
`RSWInstLauncher` (user sees the install prompt) / `RApaLsSession::StartDocument`. The silent launcher variant is not wanted.
The existing discord app already has a native C++ layer (`apps/discord/phone/native`) to copy the pattern from.

**Knowing what is installed.** Qt 4.7 has no API for this. Reading the installed version needs native code against the SIS registry
(`Swi::RSisRegistrySession` / `RSisRegistryEntry`, looked up by each app's UID3: Symchat `0xE1B3C4A2`, Symspot `0xE5F07A01`,
Symbiscord `0xE0D15C0D`). Fallback if that fails: the manager remembers what it installed itself (less accurate).

**Network / TLS (the main risk).** GitHub's API and downloads require TLS 1.2+. Release downloads 302-redirect to
`release-assets.githubusercontent.com` (a second host the client must follow and validate). Stock Belle cannot do TLS 1.2.
Reborn CFW ships a TLS 1.2 patch for Qt apps and current CA roots (per `apps/discord/docs/DIRECT-MODE.md`), but that was
**never hardware-tested** (discord direct mode skipped its probe; `apps/whatsapp/docs/PLAN.md` says "not confirmed").
GitHub's unauthenticated REST API allows only 60 requests/hour per IP, so the manager must not poll the REST API directly:
the catalog goes in a static file (GitHub Pages or `raw.githubusercontent.com`) which has no such limit.

**Repo facts confirmed by code exploration (affect the design).**
- No update-check, version-compare or install-from-file code exists anywhere; all of it is new. Only reusable pieces: the download-to-`.part`-then-rename
  pattern (`apps/discord/phone/native/native.cpp:590-665`, `apps/whatsapp/client/app/src/audiocache.cpp:61-85`) and the TOFU pinning factory.
- `Platform::openUrl` (`apps/whatsapp/client/app/src/platform.cpp:229-239`) rejects `file:` URLs, so the manager needs its own opener. Untested that
  `file:///…sis` hands off to the installer on the N8, so the phase-0 probe must cover it.
- No shared version source: Symspot has a stale `kVersion = "0.2.0"` in `phone/shell/src/main.cpp:35` vs `project.json` 0.3.0; Symbiscord exposes no
  runtime version. Installed version must therefore come from the SIS registry (by UID3), not from the apps.
- Comparison key = the build counter in the tag (`-buildN` / `-bN` / `build-N`), emitted by CI as integer `versionCode`.
- Symchat is signed with Qt's default cert (no cert arg in `build-qt.cmd`), Symspot with its own self-signed cert, Symbiscord via a community `sispack`.
  Upgrades over an installed copy only work if the signing cert/vendor stays the same, so the store must never re-sign or repackage.
- Reborn CFW is the only supported firmware for all three apps, so the "stock Belle" case is out of scope for the store: direct mode is the default,
  relay is the fallback if the probe shows GitHub TLS fails.
- Relay conventions to copy for the fallback: dedicated TLS port, self-signed pinned cert, TLS 1.0–1.2 with `@SECLEVEL=0`, `/health`, `X-Relay-Key`,
  MIME `application/vnd.symbian.install` (see `apps/whatsapp/relay/belle_relay/app.py:420-437`). a1 is shared with other tenants: never touch
  their nginx configs; `nginx -t` before every reload.
- Relays share no code; the store relay should be a new standalone service/server block, not wired into the three existing ones.

## Design

### 1. Build + release pipeline (the manager is the release)
- `{whatsapp,spotify,discord}-build-sis.yml`: keep building; replace the "create release" step with `actions/upload-artifact` (the `.sis`
  plus its `version`/`versionCode` in a small `meta.json`), then on push to main trigger `store-release.yml` (via `workflow_dispatch` / `gh workflow run`,
  since events from `GITHUB_TOKEN` don't chain). Per-app tag/counter logic (`+31/+60/+28`) is retired from release naming but its numbers are kept as `versionCode`.
- New `store-build-sis.yml`: builds `Symstore.sis` (Windows runner + Qt SDK, same recipe as the other apps) and uploads it as an artifact.
- New `store-release.yml` (manual + triggered by the above): downloads the **latest successful artifact of each of the four build workflows**
  (`gh run download`), computes `sha256` + size, writes `catalog.json` (per app: `id`, `name`, `uid3`, `version`, integer `versionCode`, `sisFile`,
  `size`, `sha256`, `changelog`, `minFirmware`), and creates release `store/build-N` marked Latest with all `.sis` files + `catalog.json`.
  Release notes list which apps changed. Unchanged apps are re-attached byte-identical (same sha256), so the phone only downloads what changed.
- `catalog.json` URL: `releases/latest/download/catalog.json`; each `.sis` is `releases/latest/download/<file>` (both 302 → `release-assets.githubusercontent.com`).
- Artifact retention (default 90 days) matters: if an app hasn't been built within retention, `store-release.yml` falls back to the `.sis` attached to the
  previous `store/*` release instead of an artifact.

### 2. Manager app `apps/store/` (new, Qt Quick 1.1, same conventions as the other three)
- Screens: app list (installed vs available version, "Update" badge), app detail (changelog, size), download progress, settings (fetch path).
- Fetch layer with two backends behind one QML-facing API (mirrors `apps/discord` relay/direct split): **direct** (HTTPS to
  `releases/latest/download/…`, follows the 302) and **relay** (HTTPS to a1 with the trust-on-first-use certificate pin pattern from `apps/discord/phone/pinning.h`).
- Native bits (C++ plugin, pattern from `apps/discord/phone/native`): installed-version lookup by UID, launch installer, free-space check.
- Integrity: verify the downloaded `.sis` against the catalog `sha256` before launching the installer; refuse on mismatch.
- Self-update: the manager's own entry in the catalog (`Symstore.sis`, same release), same as AppList's `version.xml` idea.
- New UID3 in the unprotected test range (pick one distinct from the three above); self-signed like the others.
- CI: see section 1 (`store-build-sis.yml`, `store-release.yml`).

### 3. General relay on a1 (fallback path)
- A small `location /store/` in the existing nginx on a1 that caches/proxies `catalog.json` and the `.sis` release assets from GitHub, served with a TLS
  configuration old phones can negotiate and a self-signed certificate the app pins (same TOFU approach as the discord/spotify relays).
- Deploy files alongside the existing ones (`apps/*/relay/deploy/`), e.g. `apps/store/relay/deploy/nginx-store.conf`; reuse the existing
  forced-command deploy pattern only if it needs code (pure nginx proxy needs none).

## Phases (each independently verifiable)
0. **Hardware probe (gates everything):** tiny QML/Qt test on the N8 (Reborn): HTTPS GET of a release `catalog.json` URL, follow the release-asset 302,
   download a `.sis`, `openUrl` it into the installer, read an installed app's version by UID. Decides direct vs relay-only.
1. Pipeline: switch the three build workflows to artifacts-only, add `store-release.yml` + catalog generation, publish the first `store/build-N`
   (with the three existing `.sis`; manager `.sis` joins in phase 2).
2. Manager MVP: list, compare versions, download, verify hash, install. Direct backend first.
3. a1 proxy + relay backend + pinning.
4. Self-update, update badge/notification, polish.

## Critical files (existing, to reuse as patterns)
- `.github/workflows/{whatsapp,spotify,discord}-build-sis.yml` (release step, tag prefixes, `--latest=false`)
- `apps/discord/phone/pinning.h`, `apps/discord/phone/native/`, `apps/discord/docs/DIRECT-MODE.md` (TLS, pinning, native layer, direct vs relay)
- `apps/whatsapp/client/app/Symchat.pro`, `apps/discord/phone/symbiscord.pro`, `apps/spotify/phone/shell/project.json` (UID3 + version fields)
- `apps/*/relay/deploy/` + `apps/whatsapp/gateway/nginx-belle-chat.conf` (nginx/deploy conventions on a1)

## Verification
- Phase 1: run `store-release.yml` by hand; `curl -L` `releases/latest/download/catalog.json`; confirm every app's version/sha256 matches its artifact;
  confirm the three app workflows now create no release but still upload artifacts; confirm `sha256sum` of each downloaded asset equals the catalog.
- Phase 0/2: on the N8, the manager lists the three apps with correct installed/available versions; install Symspot (new version), see the
  Symbian install prompt, app launches; tamper test (wrong hash) must refuse.
- Phase 3: switch the manager to relay mode, repeat the install; stop the relay and confirm a clear error, not a crash.
- Desktop-side: unit-test catalog diff/version compare in JS with `node --test` like `apps/spotify/phone/tools/test_*.js`.

## Deviations from this plan, as built

- **Trigger:** `store-release.yml` runs on `workflow_run` (an app build on main succeeded) instead of the app workflows calling `gh workflow run`. It is the supported way to chain workflows, needs no `actions: write` in the build workflows, and the finished run's artifact is already uploaded.
- **Phase 0 became a screen in the app:** Settings > Test this phone runs the probe (catalog fetch with redirect, a real `.sis` download with hash check, the SIS registry lookup of the manager itself, free space, hand-off to the installer). It has not been run on hardware yet, so the direct-vs-relay decision is still open.
- **Release publishing is draft-then-publish,** and the job fetches `releases/latest/download/` back anonymously and compares hashes, so a phone never sees a catalog whose files are still uploading.
- **Installed version vs build counter:** the SIS registry only reports `major.minor.build` of the package, and the apps keep one version across many builds, so for an equal version the manager uses the build it last handed to the installer (see the README). The plan's "comparison key = build counter" holds for the catalog; the phone side needed this addition.
- **Relay has no key check:** the content is public release assets, so the a1 block rate-limits and serves one fixed upstream instead; a commented `X-Relay-Key` line is in the config. It caches nothing (an app keeps its file name across builds).
- **Symspot's licence files** (GPL-3.0) stay attached to the release as `symspot-LICENSE.txt` / `symspot-NOTICE.txt`, as they were on its own releases.
- **Bootstrap:** an app with no artifact and nothing in a previous store release is taken from its newest old per-app release, so `store/build-1` can be published before the app workflows have run in their new form.
