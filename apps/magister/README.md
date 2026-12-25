# Symmagister

[Magister](https://magister.nl) (the Dutch school portal: timetable, grades, messages) on a Nokia N8 with Symbian Belle.
**Status: the relay works against a demo school and a fake Magister. It has not been tried with a real account, and there
is no phone app yet.**

Unofficial and not connected to Iddink or Sanoma. It uses the same undocumented API as Magister's own app, for your own
account. Run it for yourself; don't offer it to others as a service.

## How it works

```mermaid
flowchart LR
  phone["N8: Symmagister<br/>(not built yet)"] -- "home Wi-Fi<br/>HTTP + small JSON" --> relay["symmagister-relay<br/>(Python)"]
  browser["Your computer's browser<br/>(only to sign in)"] -- "you sign in at Magister and<br/>paste the last address" --> relay
  relay -- "HTTPS" --> magister["accounts.magister.net<br/>&lt;school&gt;.magister.net"]
```

Magister's login page needs a modern browser, and its answers are big. So the relay keeps the login, fetches and shortens
the data, remembers it for when Magister is away, and stays within a polite request rate. **It never sees your password**:
you type that on Magister's own page.

## Status

Three different things, never one word: *compile-checked in CI*, *rendered in the desktop harness*, *verified on an N8*.

| Part | State |
|---|---|
| Relay: sign-in, token refresh, pairing, timetable, grades, messages, attachments, news, demo school | Built; `pytest` green against the demo and the fake Magister. **Not tried with a real account** ([docs/VERIFY-LIVE.md](docs/VERIFY-LIVE.md)) |
| Phone app | Not started: nothing compile-checked, rendered or verified on an N8 |
| Study guides, activities, assignments, writing messages | Later ([docs/ROADMAP.md](docs/ROADMAP.md)) |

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

## Checks

```sh
sh run-checks.sh       # from apps/magister: ruff, compileall and the relay's pytest suite
```

CI runs the same in `.github/workflows/magister-tests.yml`.

## License

GPL-3.0-only ([LICENSE](LICENSE)). Credits, and what was and wasn't taken from other projects: [NOTICE.md](NOTICE.md).
