# Belle Chat

An **unofficial** chat client for Nokia Symbian^3 / Belle phones (N8, E7…) that talks to your own WhatsApp account through a self-hosted gateway on your home network.

> **Not affiliated with, endorsed by, or connected to WhatsApp or Meta.** "WhatsApp" is a trademark of its owner. This is a hobby project.

> ⚠️ **Ban-risk warning: read before linking your number.**
> Belle Chat links to your account as an *unofficial* linked device, using a reverse-engineered gateway ([OpenWA](https://github.com/rmyndharis/OpenWA)). WhatsApp's terms do not allow unofficial clients. **Your number can be restricted or banned, and nobody (not this project, not OpenWA) can undo that.** The relay enforces strict send limits and has no bulk or broadcast features, but that lowers the risk; it doesn't remove it. Only link a number you're willing to risk. You join at your own risk.

## How it works

```
your modern phone ──(scan QR / pairing code once)──▶ WhatsApp account
                                                         ▲
OpenWA gateway (Docker, localhost only) ◀────────────────┘
        │ REST + webhooks
relay (keys, rate limits, cache, media conversion)  ── LAN only
        │ HTTP(S) + JSON
Symbian phone running Belle Chat (Qt Quick, Belle UI)
```

Everything WhatsApp-related runs on a server you own. The phone only talks to that server, on your home network. Access is by invitation: whoever runs the server issues each friend a personal key.

## Status

Early development. See [docs/PLAN.md](docs/PLAN.md).

| Milestone | State |
|---|---|
| M0a: gateway running, number linked | files ready → [gateway/](gateway/README.md) |
| M0b: Windows CI builds a probe `.sis` | ✅ builds in CI; device test pending |
| M1–M4 | not started |

## Building the phone app

GitHub Actions builds the `.sis` on a Windows runner with the Qt SDK 1.2.1 Symbian toolchain (Belle target, Qt 4.7.4). The SDK is downloaded from the Internet Archive during the build, checked against published checksums, and **never stored in this repository**. See [`.github/workflows/build-sis.yml`](.github/workflows/build-sis.yml).

## License

MIT. See [LICENSE](LICENSE).
