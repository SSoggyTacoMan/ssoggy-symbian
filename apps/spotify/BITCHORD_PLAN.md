# What Symspot borrows from BitChord

Source: [kushagrasinghx/BitChord](https://github.com/kushagrasinghx/BitChord), an Android/Compose
YouTube Music client with an Apple Music-style player.

**Licence:** BitChord is GPL-3.0. Symspot switches from MIT to **GPL-3.0** too, so we can port
their code directly (Kotlin → Python on the relay, Kotlin → ES5 JavaScript on the phone). Ported
files say so in their header and name the BitChord file they came from. See `NOTICE.md`.

**N8 limits:** Qt Quick 1.1 has no shaders, blur or per-glyph drawing, on a 680 MHz ARM11 CPU. The
rule is the same as BitChord's own lesson in `MeshGradient.kt`: the relay does the heavy work once,
the phone draws flat images and text, and nothing animates while nobody's looking.

---

## Phase A roadmap: Lyrics

Tick these off as they land. `[x]` done, `[~]` built but not yet tried on the N8.

### A0. Groundwork
- [x] Relicense to GPL-3.0 (`LICENSE`, `relay/pyproject.toml`, README), credit BitChord in `NOTICE.md`

### A1. Relay: lyrics lookup (`relay/symspot_relay/lyrics.py`)
Ported from BitChord `LrcLib.kt`, `LyricGaps.kt`, `LyricSections.kt`, `LyricsRepository.kt`.
- [x] `parse_lrc()`: stamps `[mm:ss.xx]`, `[mm:ss:xx]`, 3-digit ms
  - [x] multi-stamp lines (`[00:12.00][00:45.00]Chorus`), also with spaces between stamps
  - [x] strip enhanced-LRC word stamps `<mm:ss.xx>` from the text
  - [x] bare stamp = instrumental break, kept only if ≥ 4 s to the next line (`MIN_GAP_MS`)
  - [x] trailing bare stamp (outro) always kept
  - [x] intro gap at 0 when the first line starts ≥ 4 s in
  - [x] metadata tags (`[ar:…]`, `[ti:…]`) fall out
- [x] `clean_title()`: drop "(feat. …)", "- Remastered 2011", "(Live)"-style noise for matching
- [x] `LrcLib` client: exact `/api/get` (artist, title, album, duration), then `/api/search` picking the
      hit **closest in duration**, synced lyrics preferred over plain
- [x] Plain (unsynced) lyrics fallback: `synced: false`, no timestamps; Genius-style `[Chorus]` headers dropped
- [x] Instrumental tracks (`instrumental: true` from LRCLIB) → `{"instrumental": true}`
- [x] Disk cache `~/.cache/symspot/lyrics/<track id>.json` (hits forever, misses for 24 h),
      in-flight requests for the same id shared
- [x] Source list kept pluggable (ordered, all asked at once, answers taken in priority order)

### A2. Relay: endpoint
- [x] `GET /v1/lyrics/{id}`: track info from the player state if it's the current song, else `/v1/tracks/{id}`
- [x] Shape: `{"id", "source", "synced", "instrumental", "lines": [{"t": ms, "x": "text"} | {"t": ms, "gap": 1}]}`
- [x] No lyrics: `200` with empty `lines` (cached 24 h). Unknown track: `404`. LRCLIB down: `502 lyrics_unavailable` (not cached)
- [x] `lrclib_base` in `Config` (env `SYMSPOT_LRCLIB_BASE`) so tests use a fake LRCLIB
- [x] Tests: parser cases, exact hit, fuzzy pick by duration, plain fallback, instrumental,
      miss cached, upstream error not cached, unpaired → 401

### A3. Phone: lyric clock (`phone/qml/js/lyricclock.js`)
Ported from BitChord `LyricClock.kt` (all of it: anchors, learned rate, suspect readings, glide).
- [~] Readings = relay `pos_ms` dated by `at_ms` (already the relay's clock, shifted by `clockOffset`)
- [~] Discontinuity = relay **epoch** plus track uri: the only things allowed to move lyrics back
- [~] Phone-is-speaker: subtract `audioLatencyMs` (PCM buffer) like `Store.updatePosition()` does
- [~] Per-song user offset (±250 ms steps), saved in settings
- [~] `currentIndex(lines, ms)`: last line whose stamp has passed
- [x] Node test script (`phone/tools/test_lyricclock.js`): steady play, 1.5× rate, bad reading
      refused, seek with epoch glides, pause holds, never goes back without an epoch

### A4. Phone: lyrics model (`phone/qml/components/Lyrics.qml`)
- [~] Fetches `/v1/lyrics/<id>` when the song changes (only while a lyrics view is showing)
- [~] States: `loading`, `ready`, `none`, `instrumental`, `error`
- [~] Runs the clock on a `Timer` (≈ 100 ms) only while visible and playing; stops otherwise

### A5. Phone: current-line strip (BitChord `CurrentLyricStrip`)
- [~] The sung line as a subtitle along the bottom of the cover (no layout cost), fades between lines,
      hidden when there are no lyrics or during a swipe

### A6. Phone: full lyrics view (BitChord `PlayerLyrics.kt`, the parts QML 1.1 can do)
- [~] Tap the cover, or the new speech-bubble toolbar button, to flip cover ↔ lyrics (remembered)
- [~] `Flickable` + `Repeater` (so each line's y is known), current line held a third of the way down
- [~] Opacity falloff by distance: `1, 0.74, 0.60, 0.48, 0.40, 0.34`; inactive scale `0.98`
- [~] Scroll to the next line starting 350–500 ms early (`scrollLead`), easing like `LYRIC_EASING`
- [~] Instrumental gap row: three dots lighting up over the break, rest scale `0.76`
- [~] Tap a line to seek there (corrected for the user offset); press dips to `0.96`
- [~] Dragging stops auto-follow for 3 s; lines sit at `0.8` while browsing
- [~] Plain lyrics: scrollable text, no highlight, "Not synced" caption
- [~] Caption with the source ("Lyrics from LRCLIB")

### A7. Phone: offset control (BitChord `LyricsOffsetSheet.kt`)
- [~] − / + buttons under the lyrics, ±250 ms per tap, hold to reset; saved per song

### A8. Check on the N8
- [ ] Sync looks right with PCM, with MP3, and as a remote
- [ ] Scrolling stays smooth; no stutter in the audio while the lyrics run

## Phase B roadmap: Now Playing design polish

Same markers as Phase A: `[x]` done and tested, `[~]` built but not yet tried on the N8.

### B1. Artwork mesh backdrop (relay `art.py`, from `ArtworkMeshBackdrop.kt`)
- [x] Average the cover (read at 120 px) into a 6×6 grid, **flipped top to bottom** as it is read,
      so row 0 is the cover's bottom edge
- [x] Rows below the seam **rotated sideways** by a seeded amount (and mirrored half the time),
      seeded by the URL, so the same cover always lands the same way and never reads as a reflection
- [x] `lifted()`: saturation ×1.12 to undo the averaging's greying, lightness floored at 0.045
- [x] Resampled to 32×32 with smoothstep (no creases), 3 box-blur passes of radius 1
- [x] `GET /v1/mesh?u=<cover>&w=&h=`: baseline JPEG at the page's own size (a smooth gradient
      compresses badly as PNG, and the N8 then needn't scale it), cached in memory
- [x] Tests: proportions kept (a mostly-black cover stays mostly black), same URL gives the same mesh,
      rejects non-Spotify URLs, needs pairing

### B2. Backdrop crossfade (Now Playing)
- [~] Two backdrop images; a new song's mesh fades in over the old one (900 ms, `MESH_FADE_MS`)
      instead of cutting through black
- [~] Scrim lightened to BitChord's `FullArtworkScrim` (0.34 → 0.48 → 0.64), a touch darker at the
      foot for the N8's white controls

### B3. Artwork palette (relay `art.py`, from `ArtworkPalette.kt`, dark theme)
- [x] Quantise to 24 swatches; **dominant** = most pixels (near-black and near-white included),
      **vibrant** = max saturation × √population (near-black and near-white excluded)
- [x] Bottom-edge colour = flat mean of the bottom 18 %
- [x] Dark palette: `bg` (L 0.13), `wash` (edge, L 0.14–0.24), `elevated` (L 0.22),
      `accent` (L 0.62–0.78), `textDim` (L 0.80); greys stay grey (`adaptedArtworkSaturation`)
- [x] `GET /v1/palette?u=<cover>`: `{"bg", "wash", "elevated", "accent", "text", "textDim"}` as `#rrggbb`
- [x] Tests: grey cover stays grey, red cover gets a red accent, values are valid colours
- [~] Phone: album/playlist header washes from the cover's colour into the page; subtitle in `textDim`

### B4. Hairline scrubber (`ThinSlider.kt`)
- [~] No knob; 4 px bar (`idleHeight` 7 dp on a ~2× screen) that grows to 8 px under the finger
- [~] Played part white, the rest white at 20 %; times in softer white

### B5. Cover breathes with play state (`NowPlayingScreen.kt` `artScale`)
- [~] Cover at 0.86 while paused, 1.0 while playing, on a low-bouncy spring (`SpringAnimation`)
- [~] Play/pause button dips to 0.9 on press and springs back (`SpringAnimation`)

### B6. Title and artist slide with the cover swipe (`SongInfoTransition.kt`)
- [~] The title block moves with `artBox.offset` (at half the distance) and fades as it goes
- [~] On commit it settles with the new song's text

### B7. Softer chrome (`PlayerChrome.kt`)
- [~] Secondary text in white at 0.73 (`CHROME_FULL_ALPHA`) instead of grey, so the backdrop
      tints it. Icons stay the grey PNGs for now

### B8. Skeleton rows instead of the spinner (`Skeletons.kt`)
- [~] `Placeholder` loading state draws song-row skeletons: 52 px block + two bars at BitChord's
      title/subtitle widths (`0.68, 0.46, …` / `0.34, 0.44, …`)
- [~] One slow opacity pulse on the whole group (not a moving shimmer per row: too costly on the N8)

### B9. Check on the N8
- [ ] Backdrop fade, cover spring and scrubber look smooth; no audio stutter during them

## Phase C: Small features

| # | Feature | Notes |
|---|---|---|
| C1 | **Sleep timer**: 15/30/45/60 min or "end of this song" | Run it on the relay so it also works when the phone is only a remote. |
| C2 | **Stats for nerds**: long-press the "Playing on" line | codec (PCM/MP3), bitrate, buffer ms, epoch, relay RTT. Already in diag, and useful for the M4 phone test. |
| C3 | **Lyrics offset sheet** | See A2. |
| C4 | Scrobbling (Last.fm / ListenBrainz) on the relay | Optional, later. |

**Not taking:** Automix/crossfade, lossless, Discord presence, Canvas video, lyric translation
(unofficial Google endpoint), share cards, EQ. Either the N8 can't do them or they're out of scope.

---

## Order
1. **A0–A2** relay lyrics endpoint plus tests. No phone build needed.
2. **A3–A5** lyric clock and the one-line strip. This proves sync on the real N8 cheaply.
3. **A6–A8** full lyrics view, offset, phone test.
4. **B1–B9**: relay colours first (testable), then the QML changes.
5. **C1, C2**.
