# Performance budget (D9)

Targets for the N8 (680 MHz ARM11, 256 MB RAM, Qt 4.7). Phone numbers are **not measured yet** —
rows for them are in `docs/HARDWARE.md` (owner fills them). Host numbers below are from the
Node/Qt 6 harness on this Mac and only prove the code paths, not the phone.

## Budgets

| What | Budget | Measured (host) | N8 |
|---|---|---|---|
| Cold start to first paint | ≤ 3 s | not measured (needs N8) | H-row |
| Open a 50-message channel from cache | ≤ 1.5 s | not measured (needs N8) | H-row |
| Huge-account bootstrap (200 guilds / 5000 channels / 20k members) | JSON ≤ 3 MiB, no crash, member map ≤ 3000 | 0.95 MiB JSON, ~0.76 s, 24 MB heap (Node, arm64 Mac) — `direct.test.js` "huge account" | H33 |
| JS heap ceiling | 64 MB cap (README) | n/a | H-row |
| Images per message row | ≤ 2 (thumb + one emoji row of ≤ 8 at 20 px) | by construction | — |
| Rows alive in the chat ListView | ListView cacheBuffer ≤ 600 rows worth | by construction | — |
| Message delegates | no animations except the one arrival slide; `sourceSize` set on every Image; async loads | enforced in `MessageDelegate.qml` header | — |
| Attachment downloads | ≤ 25 MiB, aborted mid-stream over the cap | tested (relay + native) | H41 |
| Background battery | one long-poll per 25 s (normal), ~1/min (slow), none (off) | setting exists (D7) | H44 |
| Paged lists | mentions and forum posts capped at 200 rows; chat at 100 (trimmed at the bottom); channel cache 6 × 60 messages; drafts 30 | by construction | — |

## Rules in the code (Nokia "QML Performance" for Qt 4.7)

- `Image.sourceSize` on every image (avatar, thumb, emoji, sticker, embed thumb).
- No `Loader` per delegate, no `clip` in delegates, no animations in delegates (except the single
  arrival slide-in, gated to the newest row).
- **Reduce animation (Lite mode)**: settings row on the home menu (default **on** until the N8
  frame numbers say otherwise) gates every animation on `client.liteMode` — the arrival slide, the
  badge pop, the status-pill pulse/fade, the recording-dot pulse, the skeleton pulse. `check_qml.sh`
  fails on any ungated `Behavior on …` or ungated `Animation.Infinite` loop. Applies at once.
- IDs and timestamps stay strings (Symbian `qreal` is 32-bit).
- Direct mode: the gateway frame slimming in `wire.c` drops heavy fields; the member map is
  capped at 3000 entries (resets); messages per channel are LRU-capped in `store`.

## Measured here (host, arm64 Mac, 2026-12-11)

- Huge-account bootstrap: 952,631 bytes of JSON for 200 guilds × 25 channels; ~758 ms and 24 MB heap
  in Node (includes JSON serialization). Test: `phone/tests/direct.test.js` "D9 huge account".
- Opus decode: 1112× realtime (0.9 ms CPU per audio second) — see `docs/opus-spike.md`
  (host-only; the N8 rows are not measured).
