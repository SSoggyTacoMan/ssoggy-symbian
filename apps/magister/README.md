# Symmagister

[Magister](https://magister.nl) (the Dutch school portal: timetable, grades, messages) on a Nokia N8 with Symbian Belle.
**Status: relay and phone app work against a demo school in the desktop harness, and the `.sis` is built in CI. Nothing has
been tried with a real account or on an N8.**

Unofficial and not connected to Iddink or Sanoma. It uses the same undocumented API as Magister's own app, for your own
account.

## How it works

```mermaid
flowchart LR
  phone["N8: Symmagister<br/>(Qt Quick app)"] -- "small JSON" --> relay["symmagister-relay<br/>(Python)"]
  browser["Your computer's browser<br/>(only to sign in)"] -- "you sign in at Magister and<br/>paste the last address" --> relay
  relay -- "HTTPS" --> magister["accounts.magister.net<br/>&lt;school&gt;.magister.net"]
```

Magister's login page needs a modern browser, and its answers are big. So the relay keeps the login, fetches and shortens
the data, remembers it for when Magister is away, and stays within a polite request rate. **It never sees your password**:
you type that on Magister's own page.

There are two kinds of relay. The app starts with the **public one** (`symmagister.ssoggy.com`): nothing to choose or fill in, just
type the code it shows on a computer to sign in. Every phone has its own account there, encrypted with a key that is on the phone
([what the server can and can't read](relay/deploy/README.md)). Or run **your own** at home and pair with its address and a code.

## Status

Three different things, never one word: *compile-checked in CI*, *rendered in the desktop harness*, *verified on an N8*.

| Part | State |
|---|---|
| Relay: sign-in, token refresh, pairing, timetable, grades, messages, attachments, news, demo school | Built; `pytest` green against the demo and the fake Magister. **Not tried with a real account** ([docs/VERIFY-LIVE.md](docs/VERIFY-LIVE.md)) |
| Public relay: an account per phone, sign-in with a code, encrypted at rest | Built; `pytest` green and rendered in the harness against the fake Magister. **Not tried with a real account** |
| Phone app: pairing, Vandaag, Rooster, Cijfers with calculator, Berichten with attachments, Meer | Rendered in the harness (Qt 6, and Qt 4.8 with stand-ins; the C++ compiled with desktop Qt 4.8). A first `.sis` was built in CI. **Not verified on an N8** ([docs/HARDWARE.md](docs/HARDWARE.md)) |
| Study guides, activities with sign-up, assignments, absences, week view, writing messages | Built; `pytest` green, screens rendered in the harness. Handing in work and forwarding aren't there ([docs/ROADMAP.md](docs/ROADMAP.md)) |

## Try it without an account

```sh
cd relay
uv sync --extra dev
.venv/bin/python -m symmagister_relay --demo
```

That is one made-up pupil with a timetable around today, two years of grades and an inbox. The pairing code is always
`246810`:

```sh
B=http://127.0.0.1:8787/api/v1
TOKEN=$(curl -s -H 'Content-Type: application/json' -d '{"code":"246810","name":"curl"}' $B/pair | python3 -c 'import sys,json; print(json.load(sys.stdin)["device_token"])')
curl -s -H "Authorization: Bearer $TOKEN" $B/schedule | python3 -m json.tool
```

The whole API is in [docs/PROTOCOL.md](docs/PROTOCOL.md). Running it for real: [relay/README.md](relay/README.md).

## The phone app

Build: run the `magister / Build .sis` workflow (`.github/workflows/magister-build-sis.yml`) and install the artifact; it
needs Qt Quick Components, which Belle has. It is not in Symstore yet: [store/README.md](store/README.md).

For a relay of your own: tap "Eigen relay gebruiken" and enter its address (`http://192.168.x.y:8787`) and the six-digit code from the relay page.

On a desktop, the harness runs the real QML against the demo relay and writes screenshots to `dist/ui/`:

```sh
cd relay && uv sync --extra dev --extra ui && cd ..
relay/.venv/bin/python tools/uiharness/run.py --scenario all
```

## Checks

```sh
sh run-checks.sh       # from apps/magister: ruff, pytest, node tests, QML guards, UI harness
```

With docker or podman there is a closer check, the same screens in real Qt 4.8 (QtQuick 1.1) plus the app's C++:

```sh
sh tools/qt4/run.sh            # or: sh tools/qt4/run.sh podman
```

CI runs them in `magister-tests.yml` and `magister-ui-tests.yml`. More: [docs/UI-CHECKLIST.md](docs/UI-CHECKLIST.md),
[docs/PERFORMANCE.md](docs/PERFORMANCE.md).

## License

GPL-3.0-only ([LICENSE](LICENSE)). Credits, and what was and wasn't taken from other projects: [NOTICE.md](NOTICE.md).
