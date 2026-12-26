# CLAUDE.md: working on Sympress

Sympress is an RSS and Dutch news reader for a Nokia N8 (Symbian Belle, Qt 4.7, Qt Quick 1.1) with a small Python relay.
Read [README.md](README.md) first; [docs/PROTOCOL.md](docs/PROTOCOL.md) is the contract between the two halves.

- Run every check with `sh apps/press/run-checks.sh`. Relay tests alone: `cd relay && .venv/bin/python -m pytest -q` (set up with `uv sync --python 3.13 --frozen --extra dev --no-install-project`).
- UI work: `relay/.venv/bin/python tools/uiharness/run.py` renders the real QML against `sympress_relay --demo` and fails on any QML error. It is not the phone.
- Before committing QML, compile it with Qt 4.8: `tools/qml4check/run.sh press` inside `ubuntu:18.04` (see the top of that script; Podman works). The Qt 6 harness accepts things the phone rejects.
- After a phone change, also walk the app through on Qt 4.8: `tools/qt4run/run.sh` (same kind of container, with a fresh `--demo` relay on its network). It catches what the Qt 6 harness can't: lost XHR error answers, `null` in a variant, cut-off wrapped text.
- Qt 4 traps: keep the status and text of an error answer from readyState 2/3 (`js/api.js`); compare `property variant` values by truth, not with `null`; never let a wrapped `Text` elide without `maximumLineCount`.
- The public relay (`SYMPRESS_OPEN=1`) is used by strangers: every account is its own database, and nothing may cross
  between them (`tests/test_open.py`). New features that fetch or store need a limit there.
- `phone/certs/relay.crt` is the relay's certificate and installed apps trust only that: never change the server's
  certificate without releasing the app first. `phone/qml/js/config.js` holds the built-in address.
- A push to `main` that touches `relay/` deploys to a1 by itself (`relay/deploy/`).
- Every route must be in `docs/PROTOCOL.md` (tested). Change the relay, the phone's `js/api.js` and that page together.
- Never get around a paywall, cookie wall or `robots.txt`, and keep the honest User-Agent. The summary with a reason is the right answer.
- Feed addresses come from the phone, so all fetching goes through `Fetcher`: it blocks private addresses on every hop. Check hosts with yarl (what aiohttp uses), not `urllib`.
- `sanitize.py` writes its own tags and passes none through. Keep it that way: the phone shows the result as rich text.
- Never log an exception's message (it can quote an address or a title): its type and traceback frames only.
- Logs hold feed numbers and counts only. No addresses, titles, tokens or codes (`tests/test_redaction.py`). No reading data, tokens or `*.db` in git.
- Preset feeds are data. Check a changed address by hand and record it with the date in `docs/VERIFY-LIVE.md`.
- QML: Qt Quick 1.1, ES3 JavaScript (no `let`, `const`, arrows, template strings), Dutch text in `js/strings.js` only, `XMLHttpRequest` in `js/api.js` only. Remote text is `Text.PlainText`; only relay markup is rich text.
- No `Loader`, animation or timer in a list delegate. Every animation is off in Lite mode (default on), except the frame meter, which only exists while someone switches it on. Every request has a 15 s timeout, the long-poll 32 s.
- Load QML from `E:\Data` in dev builds only; release builds never do.
- Performance budget (N8, 680 MHz ARM11): heap cap 32 MB (`EPOCHEAPSIZE 0x40000 0x2000000`), cold start 3.5 s to the cached list, at most 100 rows, every `Image` has `sourceSize` and `asynchronous: true`.
- Keep "compile-checked in CI", "rendered in the harness" and "verified on an N8" apart in every status table. Only the owner marks a row in `docs/HARDWARE.md` as passed.
