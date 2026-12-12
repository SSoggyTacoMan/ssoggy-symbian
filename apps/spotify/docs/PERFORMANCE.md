# Performance budget and Lite mode (N8, 680 MHz ARM11)

Status words are exact: *compile-checked*, *rendered* (desktop harness / qmlcheck), **not verified on N8**.
Every number below is a budget to stay under, not a measurement; frame numbers come only from the
owner's N8 run (row P-H5 in [HARDWARE.md](HARDWARE.md)).

## Budget

- Heap cap 64 MB (`EPOCHEAPSIZE 0x20000 0x4000000` in `phone/shell/symspot.pro`).
- Cold start: QML loaded and the first screen drawn before the splash is dismissed; no network
  wait on the UI thread (pairing/state load in the background, skeletons via `Placeholder`).
- Time to first Now Playing content: cover art is `asynchronous: true` with `sourceSize` set to
  the displayed size; never decode a full-size image.
- Max one full-screen image at a time (the Now Playing backdrop pair: two `Image`s for the
  crossfade, both `sourceSize`-bound; all other images are row/tile-sized).
- List rows: shallow delegates, no `Loader`, no `clip`, no per-row `Timer`, no animation inside
  delegates. `sourceSize` on every network `Image` (qmlcheck's sourceSize guard enforces this).
- Nothing animates while a page is hidden; endless animations exist only for the skeleton
  pulse and the title marquee, both gated by Lite mode.
- No per-frame JavaScript: scrubber position updates come from the relay's state poll, not a timer.
- Every paged `Feed` is count-capped at 300 rows, so paging `more` never grows the heap without bound.
- Audio runs through librespot/the relay, never decoded in QML.

## Lite mode (Settings → Appearance → "Reduce animation", default ON)

Quality plan 4.4: the switch ships before any motion work and stays default-on until the owner's
N8 frame numbers (P-H5) say otherwise. While on:

- every `Behavior` in a file that has the store collapses to an instant change
  (`enabled: !store.liteMode`), and code-driven animations get `duration: 0`;
- the endless animations stop: the skeleton pulse (`Placeholder.lite`) and the Now Playing
  title marquee (`running: … && !store.liteMode`);
- what stays: the four store-less control components (IconButton, PillSegmented, PlayActions,
  Scrubber) keep their ≤ 220 ms press feedback — the "short fades" lite mode allows.

`qmlcheck.py`'s lite guard fails the build if a `Behavior on …` in a store-bearing file (or
`main.qml`) is not gated, or an `Animation.Infinite` loop is not gated.

## Kill list (if the N8 frame meter says < 20 fps)

Remove in this order, one commit each, re-measuring after each:

1. The Now Playing backdrop crossfade (the two full-screen `Image`s + `MESH_FADE_MS` fade) —
   show a single static image instead.
2. The cover-carousel slide (`artBox.offset` Behavior) — jump between sleeves.
3. The breathing sleeve (`artBox.breathe` SpringAnimation).
4. The title marquee (already off in Lite mode; make it opt-in).
5. Lyrics line transitions (`LyricsView` settle animations) — swap text instantly.
6. Hero header crossfade on scroll (`HeroHeader`).

## Frame meter

`components/FrameMeter.qml` (section 3 of Settings → Phone test, row P-H5) sweeps a bar for 10 s
while a 16 ms `Timer` counts the frames the UI actually drew, then reports average fps and the
worst single frame; the result also goes into the diag report (`frames: {avg_fps, worst_ms}`).
It animates even in Lite mode — it is the instrument, so qmlcheck exempts it by name. Only the
owner's numbers on the N8 count; until then every motion claim here is *not verified on N8*.
