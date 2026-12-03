# Symspot

Spotify for the Nokia N8, in the Symbian Belle design language.

Symspot has two parts:

- **The phone app** (Qt/QML, Symbian Belle) for Nokia N8 phones on Reborn CFW. It browses your library and controls playback, and it can play Spotify live on the phone itself.
- **The relay** (Python), which runs on a computer on your home network. It talks to Spotify over modern TLS, which the phone can't, and runs [librespot](https://github.com/librespot-org/librespot) as a Spotify Connect device called "N8". It streams that audio to the phone over your WLAN.

Sign-in follows [Spotifast](https://github.com/crmne/spotifast): you register your own Spotify app, sign in once for your library, and once more for playback.

**Status:** early development (milestone M0). See [PLAN.md](PLAN.md) for the design and roadmap.

## Requirements

- Spotify **Premium**. Spotify requires it for the account that owns the developer app, and for any playback control.
- A Nokia N8 (Symbian Belle; developed on Reborn CFW).
- A computer on the same network to run the relay (macOS or Linux).

## Running the relay (development)

```sh
cd relay
uv run --python 3.13 --extra dev pytest      # tests
uv run --python 3.13 python -m symspot_relay # serves on port 8800
```

## Legal

Symspot is an independent project. It is not affiliated with or endorsed by Spotify; Spotify is a trademark of Spotify AB.

Library access and remote control use Spotify's official Web API, through a developer app you register yourself. Playback on the phone uses librespot, an unofficial open-source implementation of the Spotify Connect protocol, the same approach as Spotifast and other librespot-based clients. Use it only with your own Premium account, for personal use. The relay doesn't store or redistribute audio, and it is meant to listen only on your home network.

This repository contains no Nokia or Symbian SDK files. The build downloads the toolchain from the sources listed in `phone/toolchain/`.

## License

MIT, see [LICENSE](LICENSE).
