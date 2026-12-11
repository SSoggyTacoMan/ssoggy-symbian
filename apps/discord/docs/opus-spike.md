# D8 — Opus spike in direct mode: report

**Status: not measured on the N8. Host numbers below are from this Mac (arm64), not the phone.**
Per the plan, only the spike and its report were written; no Opus code was added to the app.
Direct mode stays "voice messages are files": it sends recordings as audio files and can't play
Opus voice messages (relay mode does both via ffmpeg).

## Question

Can the N8 (680 MHz ARM11) decode a Discord voice message (Opus in OGG, mono 16–24 kbit/s,
48 kHz) fast enough to play, and encode a recording fast enough to send, without janking the UI?

## Evidence it is plausible

- TriCord (Nintendo 3DS, also ARM11 @ ~268 MHz dual-core) bundles libopus and plays voice
  messages. The N8's CPU is faster per core.
- A voice note is mono 20 ms frames at ~20 kbit/s — far easier than music.

## What was measured here (host only, NOT the N8)

`phone/native/tests/opus_bench.c` (host build only, links system libopus 1.6.1; never shipped):
encodes 60 s of synthetic voice at 24 kbit/s (avg 54 bytes per 20 ms frame = 21.4 kbit/s), then
decodes it 10× (600 s of audio):

```
decoded 600.0 s of audio in 0.539 s wall -> 1112x realtime, 0.90 ms CPU per audio second
payload: 3000 frames of 20 ms, avg 54 bytes/frame = 21.4 kbit/s
```

Apple Silicon, clang -O2, 2026-12-11. **This says nothing about the N8**: ARM11 at 680 MHz with
no NEON guarantee for libopus is roughly two orders of magnitude slower per core than this.

## The N8 measurement (owner-run; every row currently "not measured: needs N8")

Build the same `opus_bench.c` for Symbian against a libopus (BSD-3-Clause) static build and run it
on the N8 (Reborn CFW), plus a variant that decodes a real voice message from the relay demo:

| Row | What | Expected if it works | N8 result |
|---|---|---|---|
| O1 | decode 60 s of 21 kbit/s voice, 10 passes | ≥ 20× realtime (i.e. ≤ 50 ms CPU per audio second) and no underruns | not measured: needs N8 |
| O2 | encode 60 s at 24 kbit/s | ≥ 10× realtime | not measured: needs N8 |
| O3 | decode+play a real voice message in the app while the chat list scrolls | no audio dropouts, UI responsive | not measured: needs N8 |

Decision rule (plan D8/D8): if O1–O3 pass, add native `opusdecoder`/`opusencoder` wrappers and make
direct-mode voice messages real (off by default, a setting). If decode is only just fast enough,
the setting stays off by default (decision D8). If it fails, document "relay only" and stop.

## If the spike passes: the shape of the change

- `phone/native/opusdecoder.cpp` / `opusencoder.cpp`: thin QObject wrappers around a static
  libopus (BSD-3-Clause — allowed in this MIT app with notice in `phone/3rdparty/README.md`).
- Direct mode: `GET /voice?u=…` answers by decoding OGG/Opus frames to PCM in chunks and
  feeding the existing audio player; `/voice` upload encodes the recording to OGG/Opus before
  the create-message call. Relay mode is unchanged (ffmpeg already does this).
- Protocol: no new route; `/voice` in direct mode changes from "plain audio only" to "Opus decoded",
  recorded as a deliberate mode difference in `docs/DIRECT-MODE.md` until both modes match.
- Memory bound: decode in 20 ms frames into a small ring buffer; never hold a whole message.

## License note

libopus is BSD-3-Clause — copying/adapting it into Symbiscord (MIT) is allowed with the notice kept.
No GPL reference influenced this spike.
