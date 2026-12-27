# Performance budget (N8, 680 MHz ARM11)

Status words are exact: *compile-checked*, *rendered* (UI harness), **not verified on N8**.
Budgets are limits to stay under, not measurements; device numbers come only from the owner's
N8 run (rows in [HARDWARE.md](HARDWARE.md)).

## Budget

- Heap cap 64 MB (`EPOCHEAPSIZE 0x40000 0x4000000` in `phone/symbslack.pro`).
- One `ListView` with plain delegates and `cacheBuffer`; ~100 messages in memory per
  conversation (older pages load scrolling up, trimmed when back at the bottom).
- No `clip` or animations inside list delegates; images are `asynchronous` with
  `sourceSize` set to the display size (relay pre-sizes and rounds avatars/covers).
- A chat row builds only what its message has: the rest (dividers, cards, photo, reactions,
  replies) sits in empty `Loader`s, without a size of their own (Qt 4 would stretch the item).
  A plain row went from 86 QML objects to 40 (counted in the harness; not measured on an N8).
- Reaction and emoji images share one small pool.
- Recent conversations cached in JS (4 channels × 60 messages); switching back is instant, then a quiet catch-up.
- All paged lists are count-capped, not just the chat view: the activity feed at 200 rows, live
  thread replies at 300 (root kept), so paging "load more" can never grow the heap without bound.
- All mrkdwn rendering, mention detection, link shortening and emoji decisions happen on the
  relay, never in phone JS. Message lookups stop early (`Client.indexIn`); an edit event only
  sets the roles that changed.
- Slack ids and timestamps stay strings in JS (`qreal` is 32-bit on Symbian ARM).
- `sh phone/tools/check_qml.sh` guards the QML rules (ES3, qrc completeness, remote-text
  PlainText, sourceSize, imports); the UI harness is the render check.

## Animations that exist (all page-level, none inside delegates)

- `StatusPill.qml`: 200 ms fade + a 1 s pulse loop while a status is "busy".
- `Sheet.qml`: 150/170 ms slide-up of the bottom sheet.
- `Skeleton.qml`: loading pulse.

**Reduce animation (Lite mode)** — You tab, default ON until the owner's N8 frame numbers say
otherwise — gates all three on `client.liteMode` (`Sheet`/`Skeleton` take a `lite` property).
`check_qml.sh` fails on any ungated `Behavior on …` or ungated `Animation.Infinite` loop. If the
N8 numbers come back bad anyway, the kill list order is: StatusPill pulse first, then Sheet
slide, then Skeleton pulse — all cosmetic; nothing in a delegate animates today.

## Checks

- `sh phone/tools/check_qml.sh` — syntax/guards, runs locally.
- `relay/.venv/bin/python tools/uiharness/run.py --scenario all [--theme light]` — renders every
  screen on Qt 6 and fails on any QML error (screenshots in `dist/ui*/`).
- `node --test phone/tests/` — JS unit tests. Relay: `cd relay && pytest` (183 passed on
  2026-12-12).
