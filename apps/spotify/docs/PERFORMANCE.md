# Symspot performance on the N8

The N8 has a 680 MHz ARM11, 256 MB RAM (well under 100 MB free for apps) and
Qt 4.7.4's QML 1 with the raster engine. Every effect below was ported from
BitChord on a desktop. **None of the frame numbers here come from an N8 yet**:
the frame meter (Phone test → 4 · Motion) produces them, and the owner writes
them into [HARDWARE.md](HARDWARE.md) rows M1–M11. Until then:
not verified on N8.

## Lite mode

Settings → Look and feel → Lite mode. **On by default** (quality plan 4.4)
until measurements of the affected effects below (backdrop crossfade, marquee,
cover breathing, skeleton pulse) show full motion keeps 30 fps — M1 alone is
only the limited baseline described at the end, not such a measurement.
Stored as `ui/lite` in QSettings;
`Store.lite` drives Now Playing at once, and `js/motion.js` gives other
components the value when they are created (so a change shows on the next
screen opened).

| Effect | Where | Lite mode |
|---|---|---|
| Backdrop mesh crossfade (B2, 900 ms over the whole screen) | `NowPlayingPage.qml` `backdrop.fadeMs` | Cut, no fade |
| Title marquee (D3) | `NowPlayingPage.qml` `marquee` | Off; long titles are clipped |
| Cover "breathing" on pause (B5, spring) | `NowPlayingPage.qml` `artBox.breathe` | Off; cover stays full size |
| Play button spring (D1) | `NowPlayingPage.qml` `playPause` | No spring; scale snaps |
| Skeleton row pulse (B8) | `Placeholder.qml` | Rows stay still |
| Swipe/skip slides (B6), row swipe-to-queue | `NowPlayingPage.qml`, `MiniPlayer.qml`, `MediaRow.qml` | Kept: they follow the finger and are short (200–240 ms) |
| Short opacity fades (≤ 300 ms) on covers, headers, controls | many | Kept |

## Budget

| Item | Budget | How it is checked |
|---|---|---|
| Cold start to first screen | < 4 s | `startup.log` timestamps (HARDWARE.md L1) |
| Tap on a song to Now Playing | < 1 s screen, < 2 s sound on WLAN | A4, A15 |
| Images per screen | ≤ 1 full-screen image (Now Playing backdrop), covers at list size | code review: `sourceSize` set |
| Image decode | never larger than shown: relay sends the size asked for, `sourceSize` caps the decode | `Cover.qml`, `HeroHeader.qml` |
| Hidden pages | nothing animates or polls while hidden or in the background | `running:` bindings check `PageStatus.Active` and `Qt.application.active` |
| Per-frame JavaScript | none: bindings and Animations only; no repeating `Timer` faster than 100 ms except the frame meter (16 ms, only while measuring) and the lyric clock (100 ms, only while lyrics show); the 1 ms timers are one-shot deferrals | code review |
| Motion | ≥ 30 fps average, no frame > 50 ms on M1 | frame meter |

## Image audit (S4)

Checked against Nokia's "QML Performance" notes for Qt 4.7 (`sourceSize`,
`asynchronous`, `smooth`, `clip`):

- `Cover.qml`: asynchronous, `sourceSize` = shown size, `clip` only on the
  cover itself. OK.
- `HeroHeader.qml`: asynchronous; **was missing `sourceSize`**, now set to the
  header's size (the relay already sends that size, so this only stops a
  bigger decode if it ever doesn't).
- `MediaRow.qml`, `MiniPlayer.qml`: only small bundled icons (`smooth` on an
  icon scaled while pressed). Covers go through `Cover.qml`. OK.
- `MediaTile.qml`: no `Image` of its own (uses `Cover`). OK.
- `cache`: left at the default (on). Covers repeat across screens; turning
  the cache off would re-decode them.

## Kill list

If a measurement that exercises one of these effects (the fps rows in
HARDWARE.md: M2 backdrop crossfade, M3 cover breathing, M5 marquee, M6 skeleton
pulse) shows **under 20 fps** or a frame over 100 ms while it runs, remove that
effect and measure that same screen again, in this order. M1 is the baseline
only: its rectangle slide exercises none of these effects, so repeating M1
cannot show a removal's benefit. Each removal is one place in the code:

1. Backdrop crossfade → always cut (`fadeMs: 0`), or drop the mesh for a flat colour.
2. Cover breathing spring.
3. Title marquee.
4. Skeleton pulse.
5. Play button spring.
6. Short opacity fades on list covers (`Cover.qml` 180 ms).

## Not started until the owner's numbers exist

Quality plan 4.4 and the goal rules: **D2** (page slide), **D4** (conveyor
motion), **E2** (word-by-word lyrics `Flow`), and any new animation. M1 is
only a limited baseline: PhoneTestPage's meter is 120 px high and
FrameMeter's panel is rectangle stand-ins, not a representative page, so it
is not a full-page D2 measurement. D2 still needs a representative full-page
slide measured on the N8 as its own prerequisite.
