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

## What else BitChord has, sorted by what the N8 can do

BitChord is written for phones with GPUs that blur a full screen at 120 Hz. The N8 is a 680 MHz
ARM11 running Qt Quick 1.1: no shaders, no blur, no per-glyph drawing, and every full-screen
repaint costs. Most of what makes BitChord *feel* smooth isn't the blur, though: it's springs
instead of timed fades, things following the finger, small haptics with a meaning, and the
relay-side work being done once. Those all port. The table says which bucket each idea is in.

| BitChord feature (file) | N8 | Where |
|---|---|---|
| Haptic vocabulary: tick, tap, select, toggle on/off, skip next/prev, resume, pause, expand (`Haptics.kt`) | **Yes**, mapped onto Belle's `ThemeEffect`s | D1 |
| Player opens from the mini player on a critically damped spring, cover flies between them (`PlayerSheetMotion.kt`, `PlayerDock.kt`) | **Maybe**: one image moving is cheap; the whole page sliding has to be tested | D2 |
| Drag the player down to close, past a quarter of its height (`PlayerDrawer.kt`) | **Yes** | D2 |
| Long titles fade or scroll instead of "…"; explicit badge before the title (`SongText.kt`) | **Yes** (scroll; a fade needs a solid background) | D3 |
| Skip button "conveyor" and play/pause morph (`PlayerSkipMotion.kt`, `PlayerPlayPauseMotion.kt`) | **Lite**: slide and cross-fade two images, no path morph | D4 |
| Brief "Added to queue" notice just above the mini player (`QueueActionNotice.kt`) | **Yes** | D5 |
| Shelves snap to a card instead of stopping mid-card (`ShelfRow.kt`) | **Yes**, one line per shelf | D5 |
| Sliding pill segmented control for filters (`PillSegmentedControl.kt`) | **Yes**, flat fills only | D5 |
| "Reduce animation" switch honoured everywhere | **Yes**, and useful as an N8 "lite mode" | D6 |
| Artist page and header tints from the photo (`ArtworkPalette.kt`) | **Yes**, `/v1/palette` already exists | D6 |
| Sleep timer: presets, custom up to 12 h, "end of this song", volume fades over the last 30 s (`SleepTimer.kt`) | **Yes**, on the relay | C1 |
| Song info / stats for nerds (`SongInfoDialog.kt`) | **Yes** | C2 |
| Recent searches | **Yes** | C3 |
| Last.fm / ListenBrainz scrobbling | **Yes**, on the relay | C4 |
| Word-synced lyrics from Apple-style TTML (`BetterLyrics.kt`, `LyricsPlus.kt`, `BiniLyrics.kt`, `TtmlLyrics.kt`) | **Yes, word by word**: each word its own `Text` in a `Flow`, lit as it is sung. No sweep inside a word | E1–E2 |
| Duet sides and smaller background vocals (`LyricAlignments.kt`, `BACKING_*`) | **Yes**, comes with TTML | E3 |
| Lyrics source picker and priority (`LyricsSourcesDialog.kt`, `LyricsSource.kt`) | **Yes**, in Settings | E4 |
| Landscape player: cover left, lyrics right (`LandscapePlayer.kt`) | **Yes**: 640×360 suits lyrics well | E5 |
| Replay: minutes, top song/artist/album as cards (`ReplayCard.kt`) | **Yes**: the relay sees every song change already | F1 |
| Held item lifts into its menu over a blurred page (`HeldContextMenu.kt`) | **Lite**: lift the row and dim the page, no blur | F2 |
| Lyrics share card (`LyricsShareCard.kt`) | **Maybe**: the relay renders the PNG; getting it off the phone is the hard part | F3 |
| Frosted / Liquid Glass bars, live blur (`LiquidGlass.kt`, `PlayerFrost.kt`, `OptimizedHaze.kt`) | **No**: no blur in QML 1.1, and Belle draws its own toolbar | — |
| Per-syllable sweep with glow and rising words (`PlayerLyrics.kt` sweep) | **No**: needs per-glyph clipping and blur | — |
| Automix: beat-matching, tempo stretch, crossfade (`AutoMix*.kt`) | **No**: librespot plays one stream; no DSP on the phone | — |
| Lossless, bit-perfect USB, playback speed, skip silence, EQ | **No**: librespot and Spotify decide the audio | — |
| Animated album canvas, music videos | **No**: no video decoder worth using, and no Canvas API | — |
| Lyrics translation | **Not now**: only an unofficial Google endpoint | — |
| Discord presence, Listen Together, Drive backup, Wear OS, TV | **Out of scope** | — |

---

## Phase C roadmap: small features

### C1. Sleep timer (relay, from `SleepTimer.kt`)
- [x] A **deadline**, not a countdown, on the relay's monotonic clock, so it survives the phone sleeping
- [x] Presets 15 / 30 / 45 / 60 min, custom in 5-min steps up to 12 h, and "end of this song"
- [x] Volume fades linearly over the last 30 s, then pause, then volume put back
- [x] Works when the phone is only a remote; `sleep` in the state so every screen can show it
- [~] Phone: Now Playing menu item, a picker, and "Sleeps in 12 min" under "Playing on" (tap it to change)
- [x] Tests: deadline, end-of-song, fade curve, cancel (`relay/tests/test_sleep.py`)

### C2. Song info / stats for nerds (`SongInfoDialog.kt`)
- [~] Hold the "Playing on" line: format (PCM/MP3), bitrate, buffer ms, epoch, relay round trip,
      TLS or not, lyrics source and offset

### C3. Recent searches
- [~] Last 10 queries in settings, shown under the empty search field; tap to search, hold to remove
      (a query is remembered when you pick one of its results, so half-typed words don't pile up)

### C4. Scrobbling (relay)
- [x] Last.fm and ListenBrainz, set up on the relay's setup page; scrobble after half the song or 4 min
      (`relay/symspot_relay/scrobble.py`: any device counts, listens are kept until delivered, tokens stay on
      the relay). Tested against fake services; **owner: connect a real account once**
- [~] Phone: Settings says which account songs go to, and when it has to be connected again

## Phase D roadmap: how it feels (cheap smoothness)

### D1. Haptic vocabulary (`Haptics.kt`)
- [~] `tick`, `tap`, `select`, `toggleOn`, `toggleOff`, `skipNext`, `skipPrev`, `resume`, `pause`,
      `expand`, each mapped to the closest Belle `ThemeEffect`; every control says what it *meant*

### D2. Player motion (`PlayerSheetMotion.kt`, `PlayerDrawer.kt`, `PlayerDock.kt`)
- [ ] Spike first: can the N8 slide a whole Now Playing page at 30 fps?
- [ ] Opens from the mini player on a critically damped spring (~0.45 s, no bounce)
- [ ] Drag down anywhere above the controls to close; past ¼ of the height it closes, otherwise springs back
- [ ] The cover travels between the mini player and its big slot

### D3. Titles
- [~] Now Playing title scrolls (marquee) when too long, after a 1.5 s pause, instead of "…"
- [~] "E" explicit badge everywhere, in the secondary text colour (before the artist line, where
      the plain "E" was, so the scrolling title stays one piece)

### D4. Transport motion
- [ ] Next/previous: the triangles slide one slot along on tap (two images in a clipped box)
- [ ] Play ↔ pause: scale-and-cross-fade between the two icons

### D5. Small UX
- [~] "Added to queue" notice above the mini player for 2 s
- [~] Home shelves snap to a card (`snapMode: ListView.SnapToItem`)
- [~] Library filter as a sliding pill (Playlists / Albums / Artists)

### D6. Settings and tints
- [~] "Reduce animation" switch: built as **Lite mode** (Settings, on by default): springs, backdrop crossfade,
      marquee and breathing cover off (`Store.liteMode`, `js/motion.js`)
- [~] Artist page header tinted from the artist photo via `/v1/palette` (`ArtistPage.qml`)

## Phase E roadmap: lyrics, round two

### E1. Word-timed lyrics on the relay (from `TtmlLyrics.kt`, `BetterLyrics.kt`, `LyricsPlus.kt`, `BiniLyrics.kt`)
- [x] Port the TTML parser: words, syllables joined into words, singer (`ttm:agent`), background vocals
      (`relay/symspot_relay/wordlyrics.py`; DTDs refused, documents capped at 1 MB)
- [x] Sources ahead of LRCLIB in BitChord's order (BiniLyrics, BetterLyrics, LyricsPlus); all asked at
      once, a word-timed answer wins, else the first line-timed one
- [x] These hosts are unofficial mirrors of Apple Music lyrics: **off by default**, one switch to turn on
      (`SYMSPOT_WORD_LYRICS=1` on the relay). Tested against fake hosts only, never the real ones
- [x] Shape gains `"w": [[startMs, endMs, "word"], ...]` per line; line-only sources unchanged

### E2. Word-by-word lighting on the phone
- [ ] Only the sung line is built from words: a `Flow` of `Text`s, each at 0.45 (`UNSUNG_ALPHA`)
      until sung, then 1.0. Other lines stay one `Text` each
- [ ] Spike: is one `Flow` rebuild per line change smooth on the N8?

### E3. Duets and background vocals (`LyricAlignments.kt`)
- [~] Lines alternate sides when the singer changes; the whole song flips if nearly all of it lands right
      (sides worked out and tested on the relay)
- [~] Background vocals smaller (0.94) and dimmer (0.72) under their line

### E4. Lyrics settings
- [~] Source list with on/off and order, like BitChord's `LyricsSourcesDialog` (Settings → Where lyrics
      come from; kept per account on the relay, `GET`/`POST /v1/lyrics-sources`)

### E5. Landscape Now Playing (`LandscapePlayer.kt`)
- [~] Turn the phone: cover on the left, title and controls on the right; full-screen lyrics grow over the cover
      (`js/nowplayinglayout.js`, row M22 in `docs/HARDWARE.md`)

## Phase F roadmap: bigger extras

### F1. Replay (`ReplayCard.kt`, `ListeningStats.kt`)
- [x] Relay files each song played into `replay/<YYYY-MM>.json` (per account, 36 months kept).
      Source: Spotify's recently-played list every 20 min, not librespot, so plays on *any*
      device count and nothing is lost while the phone sleeps (librespot only sees "N8")
- [x] Minutes are an estimate: `played_at` is when a song stopped, so a song counts at most the
      gap since the song before it stopped, at most its length, at least 30 s (`listened_ms`)
- [x] `GET /v1/replay?period=week|month|year|all&tz=<min east>`: minutes, plays, distinct
      songs/artists/albums, top 5 of each, "since MM/YY"; answers from disk if Spotify is down
- [x] Tests (`relay/tests/test_replay.py`): filing once, months, pruning, gap estimate, periods,
      the phone's time zone, endpoint, pairing
- [~] Phone: Replay page from Library (period pill, minutes card, top song card, ranked lists
      on the top song's colour mesh); tap a song to play the top songs from there

### F2. Lift-to-menu (`HeldContextMenu.kt`, lite)
- [ ] Holding a row lifts it (scale 1.03, shadow), dims the page, and opens the menu under it

### F3. Lyrics share card (`LyricsShareCard.kt`)
- [x] The relay renders a 9:16 card on the cover's colours and keeps it for an hour under an address
      nobody can guess (`relay/symspot_relay/card.py`, `POST /v1/lyrics-card`)
- [~] Phone: Now Playing's menu → Share lyrics…: pick up to 8 lines, scan the QR code with another phone
      (the setup page half was dropped: the QR code does the same with fewer steps)


## Phase G roadmap: the second look at BitChord (looks and feel)

From a second pass over BitChord (same commit, `a085ac6`) for UI and UX the first table missed.
Same markers: `[x]` done and tested, `[~]` built but not yet tried on the N8, `[ ]` not started.

### Started now (picked by the owner)

#### G1. Album / playlist header (`DetailScreen.kt`)
- [x] Relay `GET /v1/header?u=<cover>&w=&h=&fade=`: the cover at the page width, its foot dissolving
      into the palette's `bg` along a smootherstep (BitChord's `FadeCurve.kt`), one baseline JPEG
- [x] Tests: top rows keep the cover, bottom row is the page colour, sizes clamped, Spotify covers only
- [~] Phone: the header image fills the width; the title rides up into the dissolve; the page is painted `bg`
- [~] White **Play** pill with round **Shuffle** and **Save** buttons either side (`DetailScreen.kt` action row);
      Save hidden on your own playlists and Liked Songs

#### G2. Artist header (`DetailScreen.kt`)
- [~] Photo a little taller than wide (1 : 0.95, BitChord's `ARTIST_PHOTO_RATIO`), dissolving into the page
- [~] The name hangs below the photo on the dissolved colour, not on the busy picture
- [~] Same Play pill and Shuffle (no Save: following artists needs a permission Symspot doesn't ask for)

#### G4. Floating mini player (`MiniPlayer.kt`, `BottomFadeScrim.kt`)
- [~] The mini player as a rounded pill (radius = half its height) with a gap at the sides and below
- [~] Lists fade out just above it: a short flat ramp into the page's own colour (`pageColor`), no blur

#### U1. Lyrics full screen (`LyricsControlsGesture.kt`)
- [~] In lyrics mode the controls fade away after a few seconds without a touch; tap the lower part
      of the screen to bring them back. Seeking from a line still works
- [ ] Check on the N8: does the lyrics area growing (one relayout) look smooth?

#### U2. Listening history (`HistoryScreen.kt`)
- [x] Relay `GET /v1/history`: Spotify's recently played songs (newest first, back-to-back repeats folded)
- [x] Tests: shape, folding, needs pairing
- [~] Phone: a "Recently played" page from Library; tapping a song plays it with the rest after it

#### U4. Find a playlist (`PlaylistFilter.kt`)
- [~] A filter box in "Add to playlist…": every word must appear, any order, case and accents ignored
      (`Util.matchesWords`, tested by `phone/tools/test_util.js`)

### Later
- [~] **G3** "Top picks" portrait cards on Home: cover on top, its foot blurred behind the caption (relay blurs once, `/v1/pick`) (`TopPicksShelf.kt`)
- [~] **G5** Empty-cover placeholder: soft diagonal gradient plus a glyph (`CoverPlaceholder.kt`)
- [~] **G6** Welcome / pairing screens on the colour mesh with white capsule buttons (`OnboardingScreen.kt`)
- [~] **U3** Reorder your own playlists: drag handles, saved at each drop (`ReorderPlaylistPage.kt`); relay op `playlist_move` tested
- [~] **U5** Volume slider on the Devices page, the playing device lit (`AudioOutputSheet.kt`): a slider per device, `volume` with `device_id` (S6)
- [ ] **U6** Swipe up on Now Playing for the queue, down to close (goes with D2's spike)
- [~] **U7** Quick tiles (Like, Queue, Playlist) across the top of the song menu. The lift itself (F2) is motion and waits
- [~] **U8** Replay as tap-through story cards, without a clock or motion (`ReplayStories.kt`)

### Not possible
- Frosted menus and bars, motion covers, fading text edges: the N8 can't draw them.
- Removing or reordering the *queue*, search suggestions, mood/category pages: Spotify's Web API
  doesn't offer them to Symspot.

---

## Order
1. **A0–A2** relay lyrics endpoint plus tests. No phone build needed.
2. **A3–A5** lyric clock and the one-line strip. This proves sync on the real N8 cheaply.
3. **A6–A8** full lyrics view, offset, phone test.
4. **B1–B9**: relay colours first (testable), then the QML changes.
5. **N8 test of A and B** before more motion is piled on.
6. **C1–C3** and **D1, D3, D5**: small, cheap, no performance risk.
7. **E1–E3** word-timed lyrics (relay first, then the N8 spike).
8. **D2, D4, D6** motion, after the N8 shows how much it can take.
9. **E4, E5, C4**, then **F1–F3**.
10. **G1, G2, G4, U1, U2, U4** (owner's pick, started), then the rest of Phase G.
