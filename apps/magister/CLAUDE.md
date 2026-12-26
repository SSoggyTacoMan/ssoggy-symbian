# CLAUDE.md — working on Symmagister

Magister (Dutch school portal) for a Nokia N8 through a small Python relay. Read [README.md](README.md) and
[docs/PROTOCOL.md](docs/PROTOCOL.md) first. The full plan is `~/Symbian/SYMMAGISTER-PLAN.md`.

- Run the checks with `sh run-checks.sh` (relay only: `cd relay && .venv/bin/python -m pytest -q`; set up with `uv sync --extra dev`).
- License: GPL-3.0-only, the plan's choice. So far no Discipulus code is copied, only protocol facts (`NOTICE.md`), so the owner can still pick another license. Porting Discipulus code ends that: ask first, then credit it in `NOTICE.md`.
- Tokens, the relay key, `.env`, the database and real school data (names, grades, messages, a school's name) never go into git, logs or a chat. Fixtures are invented. `tests/test_redaction.py` runs every flow and fails when a log line needs redacting.
- Never store or ask for a Magister password.
- Magister's shapes are unverified until `docs/VERIFY-LIVE.md` says otherwise. Don't guess a new one: read it in Discipulus or leave it out, and add a row there. When a live answer disagrees with the plan or the docs, the live answer wins.
- Only `magister.py`, `auth.py` and `normalize.py` know about Magister. A link in one of its answers goes through `magister.relative`, so the token can't be sent elsewhere.
- Everything from Magister is untrusted text. HTML only leaves through `sanitize.py`, which rebuilds it from a whitelist; keep its tokenizer linear (`html.parser` isn't).
- Upstream calls go through the governor (`magister.Governor`) and lists through `service._cached`. Don't add polling, retries or loops around them.
- A new route needs a row and an example in `docs/PROTOCOL.md`; `tests/test_protocol_doc.py` compares both with the code and the demo's answers.
- Error `message`s are Dutch and shown on the phone as they are.
- A relay of your own is for the home network. Never tell anyone to forward its port.
- The public relay (`SYMMAGISTER_OPEN=1`, `accounts.py`) holds strangers' school data. Nothing may cross between accounts or
  reach the disk unencrypted (`tests/test_open.py`); what must survive a crash goes through a `SealedStore` method that saves.
- `phone/certs/relay.crt` is the public relay's certificate and installed apps trust only that: release the app before
  changing the server's. The harnesses replace the address in `phone/qml/js/config.js`, so tests never reach the real relay.
- Phone: Qt Quick 1.1 and ES3 JavaScript, no `Loader`, every animation off in Lite mode (Meer → Animaties; the line says `gated by liteMode`), 360x640, all texts Dutch, heap cap `EPOCHEAPSIZE 0x40000 0x2000000`. Say "compile-checked", "rendered in the harness" or "verified on an N8", never just "works".
- Phone requests go through `app.send`/`getJson`/`postJson`: Qt 4.7's `XMLHttpRequest` has no timeout, the app's timer is the only one (15 s, long-poll 32 s).
- Qt 4's `XMLHttpRequest` hides the status and text of most error answers, so the phone sends `X-Status-In-Body: 1` and `api.js` unpacks them. The Qt 6 harness can't show this; `tools/qt4` does.
- An answer can arrive after the user moved on: take the cache key before asking, and drop answers to anything but the latest question (`asked` in the pages).
- Belle's `ToolBarLayout` sizes its children by `implicitWidth`/`implicitHeight` (0 for an `Item`), and counts hidden ones too: set both.
- A `ListView` jumps to the top when its model is replaced: go through `app.keepPlace`.
- Qt 4.7's `StyledText` knows only `<b> <i> <br> <font>`: relay markup goes through `Format.styled`.
- Don't declare `data`, `children`, `state`, `status`, `resources` or `visible` as properties (they exist already; `Page.status` belongs to the page stack). `tools/check_qml.sh` guards this.
- Every `.qml` and `.js` file goes into `app.qrc`. Check UI changes with `relay/.venv/bin/python tools/uiharness/run.py --scenario all`, and with real Qt 4 (docker or podman) with `sh tools/qt4/run.sh`; a new screen gets lines in `tools/qt4/steps.txt`.
- Qt 4 is stricter than the Qt 6 harness: array and object properties are copies, `property int x: { … }` doesn't parse, and bindings run the moment a property is set, so in `applySession` everything the pages read comes before `account`.
- Looks: colours, text sizes, margins and card corners come from `Theme.qml` (`ui.…`). Only the inner shape of one component (a badge, an avatar, a chart) may have its own numbers, in that component. Two left edges: `ui.margin` for cards and titles, plus `ui.pad` inside a card. Colour means something (accent = now, chosen or tappable; bad = test or fail; warn = changed or old; good = done), the rest is grey. No text under 14 px except tab labels.
- Build pages from `PageHeader`, `Section`, `ListRow`, `Notice`, `EmptyState`, `Btn`, `Chip`, `Tag`, `Txt`. Icons: add a line to `tools/icons.py` and run it.
- Don't name a property `on…` with a capital (it reads as a signal handler) or `left`, `right`, `top`, `bottom` (anchors).
- An exception's text can quote a name or a grade: log `redact.place(e)`, never the exception or `exc_info`.
- `store/` is ready for Symstore but not listed; keep its texts true (`tests/test_listing.py`).
- Look at both `dist/ui/` and `dist/qt4/` after a change: eliding, `font.bold: undefined` and long words differ in Qt 4.
