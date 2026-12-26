# Symbian apps

Seven hobby apps for Nokia Symbian^3 / Belle phones (N8, E7, …), each a Qt/QML phone app plus a small self-hosted Python relay, and **Symstore**, an on-phone store that installs and updates them. One repo, one folder per app, full git history of each kept.

| App | Folder | What it is | Phone app | Relay | Original repo (archived) |
|---|---|---|---|---|---|
| **Symchat** | [`apps/whatsapp`](apps/whatsapp) | Unofficial WhatsApp client | `client/` | `relay/`, `gateway/` | [belle-chat](https://github.com/SSoggyTacoMan/belle-chat) |
| **Symspot** | [`apps/spotify`](apps/spotify) | Spotify client and Connect player | `phone/` | `relay/` | [symspot](https://github.com/SSoggyTacoMan/symspot) |
| **Symbiscord** | [`apps/discord`](apps/discord) | Discord client | `phone/` | `relay/` | [symbiscord](https://github.com/SSoggyTacoMan/symbiscord) |
| **Symao3** | [`apps/ao3`](apps/ao3) | AO3 reader: upload an EPUB, read it on the phone | `phone/` (Qt Quick 1.1, not yet on a device) | `relay/` | new here |
| **Symbslack** | [`apps/slack`](apps/slack) | Slack client (relay mode, plus an experimental direct mode) | `phone/` | `relay/` | [symbslack](https://github.com/SSoggyTacoMan/symbslack) |
| **Sympress** | [`apps/press`](apps/press) | RSS and Dutch news reader | `phone/` (Qt Quick 1.1, not yet on a device) | `relay/` | new here |
| **Symmagister** | [`apps/magister`](apps/magister) | Magister (Dutch school portal): timetable, grades, messages | `phone/` (built in CI, not yet tried on an N8) | `relay/` (not yet tried with a real account) | new here |
| **Symstore** | [`apps/store`](apps/store) | On-phone app store for the apps above (catalog: `apps/store/catalog/apps.json`) | `phone/` | `relay/deploy` (an nginx block, no code) | new here |

Each app keeps its own README, LICENSE and CLAUDE.md. They share no code: the relays are separate Python packages.

## Licenses

Each app is licensed on its own, and they share no code:

| App | License |
|---|---|
| `apps/whatsapp` | MIT |
| `apps/spotify` | GPL-3.0-only (parts ported from BitChord, see its `NOTICE.md`) |
| `apps/discord` | MIT |
| `apps/store` | MIT |
| `apps/ao3` | MIT |
| `apps/press` | MIT |
| `apps/slack` | none chosen yet (no LICENSE file) |
| `apps/magister` | GPL-3.0-only (see its `NOTICE.md`) |

Vendored third-party code, such as mbedtls in `apps/discord/phone/3rdparty`, keeps its own license.

## Phone UI rules shared by the four client apps

Qt Quick 1.1, ES3 JavaScript, no secrets in git, and **Reduce animation (Lite mode)** — a settings switch in each app, default on until the owner's N8 frame numbers say otherwise, gating every animation; each app's QML guard (`check_qml.sh` / `qmlcheck.py` / `test_util_js.py`) fails on an ungated one. See each app's `docs/PERFORMANCE.md`.

Every phone→relay HTTP request also has a **client-side timeout** (default 15 s: the request is aborted and reported as a network error instead of hanging a screen forever), and every long-poll gets a **watchdog** that cuts a hung poll and re-asks (the poll's own client timeout is disabled or set above the server's hold time: discord/slack 32 s vs 25 s server, whatsapp 40 s, spotify 35 s). New requests must follow the same pattern.

## Local checks

Run everything from the repository root with **`sh tools/run-all-checks.sh`**: each app's relay pytest suite, phone node tests, QML guards (`check_qml.sh` / `qmlcheck.py`), ruff over all relay trees, the UI harnesses where PySide6 is installed, and the store tools. A missing venv or tool is reported and skipped, not fatal; qml4check (Qt 4.8 in docker) is skipped without docker. qml4check's `com.nokia.*` stand-ins have exactly what Belle's components have (`tools/qml4check/symbian_api.json`), so a property that would blank a page on the phone fails there. After changing phone C++, also run `tools/qt47check/run.sh` in the same way (see its header): desktop Qt accepts code the N8's Qt 4.7 refuses. If one section fails while another session is editing that file mid-scan, re-run the single section before reading it as a regression.

## CI

Workflows live in `.github/workflows/` and are prefixed by app (`whatsapp-*`, `spotify-*`, `discord-*`, `slack-*`, `store-*`, `ao3-*`, `press-*`, `magister-*`). Each one only runs when files under its own `apps/<name>/` change. The test workflows (relay tests, phone node tests, UI harnesses, `phone-qml4check.yml`, `spotify-phone-tests.yml`) also run on `quality/continuous-all-apps`; build, deploy and release workflows stay `main`-only. The Symchat, Symspot, Symbiscord, Symbslack and Sympress build workflows only upload their `.sis` as a workflow artifact; `store-release.yml` turns the newest artifacts into the release. Symao3's build (`ao3-build-sis.yml`) is artifact-only as well, until the store catalog lists `symao3` (see `apps/ao3/README.md`). Sympress is in the store catalog: `store-release.yml` also runs after `press-build-sis.yml`. Symmagister's build (`magister-build-sis.yml`) is artifact-only too; its relay has no deploy workflow.

## Releases

There is one release stream, **`store/build-N`**, always marked *Latest*. It holds `Symstore.sis` (the on-phone manager), `Symchat.sis`, `symspot.sis`, `Symbiscord.sis`, `Symbslack.sis`, `Sympress.sis` and `catalog.json`. Sideload `Symstore.sis` once; every app installs and updates from inside it. [How it works](apps/store/README.md).

The 18 per-app releases imported with the history (`whatsapp/v1.1.0-build31`, `spotify/v0.3.0-b60`, `discord/build-28`, …) stay as history. Nothing makes new ones: the build workflows leave a workflow artifact, and `store-release.yml` publishes.

## History

Moving from the three old repos, including server deploys and secrets: [docs/MIGRATION.md](docs/MIGRATION.md).

Imported with `git filter-repo` from the original [`belle-chat`](https://github.com/SSoggyTacoMan/belle-chat), [`symspot`](https://github.com/SSoggyTacoMan/symspot) and [`symbiscord`](https://github.com/SSoggyTacoMan/symbiscord) repos (now archived), so `git log` and `git blame` work on the new paths. Every commit on their `main` branches is here, and so are all 18 releases with their `.sis` files (under the prefixed tags). Old issues, pull requests and unmerged branches stay in the archived repos.
