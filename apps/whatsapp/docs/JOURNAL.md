# Quality plan journal

Running log of the work on `docs/quality-plans/WHATSAPP-QUALITY-PLAN.md` (milestones W0-W8), branch `quality/whatsapp`.
Words used: *tested against the fake gateway*, *rendered* (UI harness), *compile-checked*, *not verified on N8*.

## 2026-12-09 — W0 baseline

Set-up: branch `quality/whatsapp` from `main` at `717b330`; the plan files (`docs/quality-plans/`, untracked on `main`) came along
in the first commit. Python 3.12 venv in `apps/whatsapp/.venv` (now git-ignored), CI's pins (`pytest==8.3.5`, `pytest-asyncio==0.26.0`,
`PySide6-Essentials==6.12.1`). Homebrew ffmpeg. `tools/qml4check` runs in podman (`ubuntu:18.04`), as its header says.

Baseline, before any change:

| Check | Result |
|---|---|
| relay pytest | 160 passed, 4 skipped (3 emoji-font tests: no Noto Color Emoji on this Mac; 1 AMR test: Homebrew ffmpeg cannot encode AMR) |
| `test_util_js.py` | 92 passed |
| `test_pr_ui.py` (harness behaviour) | 10 cases; `jump` timed out once while the full harness ran beside it, passed twice alone: a timing flake under load, not a failure |
| `run.py` (all scenarios) | exit 0, 46 screenshots, ~100 s on this Mac |
| qml4check (whatsapp) | ok: 0 compile errors, 7 run-time messages, all from the stand-in stubs (`uploader`/`recorder` signals, `pageStack` before the window exists) |

Facts found while reading (they correct the plan or old docs):

- The gateway engine is **Baileys** (`gateway/docker-compose.yml`: `ENGINE_TYPE=${ENGINE_TYPE:-baileys}`); `docs/PLAN.md` §1 said whatsapp-web.js (corrected in W0). README and `gateway/README.md` were right.
- `relay/belle_relay/app.py` is 1346 lines, `ChatPage.qml` 1189 (the plan says 1331 and 1271: it was measured on an older tree).
- Location and contact cards are already turned into text by the relay (`convert.location_text`, `convert.contact_text`); the phone shows them as `other` bubbles without tappable links. W5 builds on that.
- The pinned-certificate digest is SHA-1 (`client/app/src/relay.cpp`, `RelayNam::onSslErrors`), trusted silently on first use, as the plan says.
- A local branch `wip/whatsapp-outbox-failed` holds uncommitted outbox work rescued from an old worktree during a folder clean-up today (failed sends stay in the outbox for Retry). It is not part of this branch; see the final report.

Open "pending" items collected from README, PLAN.md and gateway/README.md (each now has a row in HARDWARE.md or VERIFY-LIVE.md):

1. Device test of the app on an N8 (README) → HARDWARE.md.
2. First run against a real WhatsApp account (README) → VERIFY-LIVE.md.
3. M0a: OpenWA linked with the owner's number, history real, pairing-code link (PLAN §6) → VERIFY-LIVE.md.
4. M0b: TLS 1.2 on Reborn, unsigned/self-signed installs (PLAN §1, §7) → HARDWARE.md H1, H4.
5. Opus playback on Belle "unverified, probably absent" (PLAN §3) → stays relay-converted (plan 4.9, X4).
6. `cacheBuffer` "tuned on the device" (PLAN §4) → PERFORMANCE.md (W4).
7. Battery cost of the background long-poll (PLAN §7) → HARDWARE.md H32.
