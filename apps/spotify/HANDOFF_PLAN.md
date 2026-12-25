# Handoff plan: the BitChord work in Symspot

This file is for an AI agent (or a person) picking up this work cold. It says what the owner
asked for, what is already done, what is left, and exactly how to do each remaining piece. Read
it all once before you change anything.

The short version of the feature list lives in `BITCHORD_PLAN.md` (the checkbox roadmap). This
file is the long version: it explains each box, names the files and lines, and lists the traps.
**Tick boxes in `BITCHORD_PLAN.md` as you finish things**, using its markers:
`[x]` = done and tested, `[~]` = built but not yet tried on the real Nokia N8, `[ ]` = not started.

---

## 1. What the owner asked for, in order

The owner is a hobbyist. They own a Nokia N8, an M2 Mac with Parallels, and this repo. Explain
infrastructure plainly. Look at the machine and the code before you ask them anything.

1. They saw [BitChord](https://github.com/kushagrasinghx/BitChord), an Android/Jetpack Compose
   YouTube Music client, and liked it on their phone. They asked: "what can we take from it?
   especially the design ui, but also some cool features maybe and for lyrics too, make a plan".
2. On the licence: "we can copy their code, we just can't make a PR [to BitChord]. And Symspot,
   you can make it GPL-3, I don't care." They want BitChord's code **ported**, not only its ideas.
   So Symspot was relicensed from MIT to GPL-3.0-only (BitChord grants no "or later"), and every ported file credits BitChord.
3. "Start with phase A, and make a detailed roadmap/plan before you do it, to tick off stuff."
   They like checkbox roadmaps.
4. "Continue with phase B."
5. "What more can we take? I really like the smooth, the UI, the UX and the features, but this is
   probably too advanced for the tiny N8." That led to the feasibility table and Phases C to F in
   `BITCHORD_PLAN.md`. They also asked for a PR for phases A and B; that is PR #3.
6. "C and D quick wins." That is **step 6 of the Order** in `BITCHORD_PLAN.md`: C1, C2, C3, D1,
   D3 and D5. This was in progress when the work was handed off (see section 4).
7. "Make a plan file with everything you still plan to do, in detail, so I can let another AI
   agent do it." That is this file.

Each time the owner said "Commit the working tree changes with a sensible message", a commit was
made. Commit when they ask, or at the end of a finished, checked phase. Don't push or open a PR
unless they ask (they did ask for PR #3).

---

## 2. The project in one page

**Symspot** is a Spotify client for the Nokia N8 (Symbian^3 / Belle). It has two halves:

| Part | Where | Language | What it does |
|---|---|---|---|
| Relay | `relay/symspot_relay/` | Python 3.12+, aiohttp | Runs on a computer. Talks to Spotify's Web API, runs librespot for audio, serves a small JSON API to the phone, and does all heavy work (images, lyrics lookup, colour maths). |
| Phone app | `phone/qml/` and `phone/shell/` | QML (Qt Quick **1.1**) + ES5 JavaScript; a C++ shell | The UI on the N8. Long-polls the relay for state, sends commands, plays PCM or MP3 audio. |

**The N8's limits decide everything.** It has a 680 MHz ARM11 CPU and Qt Quick 1.1. There are no
shaders, no blur, no per-glyph clipping or drawing, and no Canvas. JavaScript is ES5 only: no
`let`, `const`, arrow functions, template strings, `Array.prototype.find`, and so on. Files in
`phone/qml/js/` start with `.pragma library`. Every full-screen repaint costs. The rule:
**the relay does heavy work once; the phone draws flat images and text; nothing animates while
nobody is looking.**

Belle components come from `import com.nokia.symbian 1.1` (`PageStackWindow`, `ToolBarLayout`,
`ToolButton`, `InfoBanner`, `ContextMenu`, `MenuLayout`, `MenuItem`, `SelectionDialog`,
`QueryDialog`, `ButtonRow`, `TextField`, `SearchBox` from `com.nokia.extras 1.1`).
Haptics come from `import QtMobility.feedback 1.1` (`ThemeEffect`).

### Files you will touch most

Relay:
- `relay/symspot_relay/app.py`: `Account` (one per Spotify user) holds `api`, `hub`, `sync`,
  `audio`, `librespot`, `commands`. Has `start()` and `async stop()`.
- `relay/symspot_relay/state.py`: `StateHub`. `state` dict keys: `playing`, `track`, `pos_ms`,
  `at_ms`, `device`, `shuffle`, `repeat`, `context_uri`, `epoch`, `phone`, `signed_in`, `error`.
  `update(**fields)` changes keys and bumps `rev` (which wakes long-polls). `extrapolated_pos()`.
  `now_ms()` is the wall clock in ms.
- `relay/symspot_relay/commands.py`: `Commands.run(op, args)` calls `op_<op>(args)`. Raise
  `CommandError(code, message)` for bad input. `_int(value, lo, hi)` clamps numbers. Existing ops:
  `play`, `resume`, `pause`, `toggle`, `next`, `skip_to`, `prev`, `seek`, `volume` (`{"pct"}`),
  `volume_step`, `shuffle`, `repeat`, `transfer`, `queue`, `save`, `playlist_add/remove/create`.
- `relay/symspot_relay/api.py`: the phone's HTTP API. Commands arrive at `POST /v1/cmd` with a
  JSON body `{"op": "...", ...args}` and go to `a.commands.run(body["op"], body)`.
- `relay/symspot_relay/shapes.py`: turns Spotify JSON into the small shapes the phone gets. Tracks
  already carry `"explicit": bool` and `"ms"` (duration).
- `relay/tests/`: pytest with `pytest-aiohttp`. `conftest.py` has a fake Spotify server and the
  fixtures `client`, `auth_headers`, `signed_in`, `spotify`, `services`. Look at
  `test_flows.py::test_pause_is_optimistic` (line ~174) for how a command test looks.

Phone:
- `phone/qml/main.qml`: the window, the mini player (`MiniPlayer`, placed at
  `y: window.pagesBottom - height`), `toast(text)` which opens an `InfoBanner` (`id: banner`).
- `phone/qml/components/Store.qml`: all shared state. Key properties: `player` (the relay state),
  `track`, `trackUri`, `device`, `serverPlaying`, `playing`, `epoch`, `phoneIsPlayer`, `volume`,
  `clockOffset`, `positionMs`, `durationMs`, `audioFormat`, `playFormat` ("pcm" or "mp3"),
  `audioLatencyMs`, `secure` (https relay), `barSpace`. Signals: `toast(text)`,
  `navigate(page, props)`. Functions: `command(op, args)`, `cover()`, `mesh()`.
- `phone/qml/pages/NowPlayingPage.qml`: the player page.
  - Toolbar (lines ~70–90): queue button, lyrics button, a menu button that opens `TrackMenu`.
  - "Playing on …" line (lines ~186–196): a `Text` above the cover.
  - Title block (lines ~380–430): `titleBlock` Column; the title `Text` uses `elide: Text.ElideRight`.
- `phone/qml/components/Haptic.qml` + `phone/qml/js/haptic.js`: haptic feedback (see D1).
- `phone/qml/pages/SearchTab.qml`: search. `search()` reads `box.searchText`; the empty-state
  Column ("Search Spotify") is around line 150.
- `phone/qml/pages/LibraryTab.qml`: Liked Songs, then link rows to Albums and Artists, then playlists.
- `phone/qml/pages/HomeTab.qml`: shelves; the horizontal `ListView` is around line 134.
- `phone/qml/components/MediaRow.qml`: the list row used everywhere. `subtitle()` already puts
  "E" in front of explicit tracks' artists (line ~58).
- `phone/qml/components/TrackMenu.qml`, `MediaRow.qml:43`: where "added to the queue" toasts come from.

### Checks you must run (all must pass before a commit)

From the repo root:

```bash
cd relay && uv run --extra dev pytest -q
```

```bash
cd relay && uvx ruff check <the files you changed>
```

```bash
python3 phone/tools/qmlcheck.py phone/qml
```

```bash
node phone/tools/test_lyricclock.js
```

At handoff: 190 relay tests pass, 11 lyric-clock tests pass, qmlcheck is clean.
Ruff over the whole relay reports ~17 old findings in files this work didn't touch (CI doesn't run
ruff). Keep the files **you** change clean; don't mass-fix unrelated files in this branch.
The `sleep.py` draft has one: SIM102 at line ~131 (nested `if`), fix it while finishing C1.
`qmlcheck.py` only checks QML **syntax**. It cannot tell you a property or enum doesn't exist on
the N8. Be conservative with APIs, and say in your summary what still needs the real phone.

CI (`.github/workflows/build-sis.yml`, `relay.yml`) builds the `.sis` installer and runs the same
tests. You can't run the N8 build locally in a useful way; CI does it.

---

## 3. Rules for this work

- **Licence and credit.** Symspot is GPL-3.0-only. When you port code from BitChord, put a
  header in the file saying so and naming the BitChord source file (see `lyrics.py`, `art.py`,
  `sleep.py` for the style), and add the file to the table in `NOTICE.md`. BitChord was read at
  commit `a085ac6fa7690f017f10ad49a22992c68061cd5f`. Never open a PR or issue on BitChord.
- **Comments say why**, in plain English, like the existing code. Match the style around you.
- **Don't break the remote case.** The phone can be the speaker (`store.phoneIsPlayer`) or just a
  remote for another Spotify device. Every feature must work in both.
- **Git.** Work in this worktree. Never run bare `git stash` / `git stash pop` (the stash is shared
  with other worktrees). Commit messages end with the co-author line your harness gives you.
- **Don't poll CI.** If a PR exists, use the app's PR tools to read its status once.
- **The N8 tests are the owner's job.** A8 and B9 (and any new "check on the N8" items) need the
  real phone. Leave them `[ ]` and say what to look for.

---

## 4. Where things stand at handoff

### Branches and PRs
- `main`: the base.
- `claude/beautiful-ramanujan-7200d5`: Phases A and B, pushed. **PR #3**
  (https://github.com/SSoggyTacoMan/symspot/pull/3), base `main`. Commits:
  - `1ffeb3b` Relicense to GPL-3.0
  - `684e083` Lyrics (Phase A)
  - `621ca19` Now Playing polish (Phase B)
  - `2bd5dda` Plan for Phases C–F
- `claude/bitchord-c-d`: branched from `2bd5dda` for the C/D quick wins. **Not pushed.** It has
  one **uncommitted** file: `relay/symspot_relay/sleep.py` (a draft, see C1 below) and this
  `HANDOFF_PLAN.md`. When you open a PR for C/D, base it on `claude/beautiful-ramanujan-7200d5`
  while PR #3 is still open (a stacked PR), or on `main` once PR #3 is merged. Ask the owner first.

### Update: step 6 is built
Step 6 (C1, C2, C3, D1, D3, D5) was finished on `claude/stoic-ardinghelli-afde8e`, branched from
`21587b7` (the tip of `claude/bitchord-c-d`). Relay parts are tested (`test_sleep.py`); phone parts
are `[~]` until tried on the N8. Two small departures from the brief below: the explicit badge sits
before the artist line (not the title) so the marquee title stays one piece, and a search is
remembered when you pick one of its results (not when results arrive) so half-typed words don't
fill the list. Next is the owner's N8 test of A, B and step 6, then steps 7 to 9.

### Update, 2026-12-25: what is left
Everything in this plan that can be built without the phone is built, E1, E3, E4, C4 and the static items
(F3, G3, G5, G6, U3, U5, U7, U8) included. The quality plan's S5–S9 work, which sat unmerged on
`stack/spotify-7` … `-13`, is ported onto this branch (not the light theme). What is left:
- **The phone:** every `[~]` box, `docs/HARDWARE.md`, and D2, D4, E2 and F2, which wait for frame numbers
  (`docs/PERFORMANCE.md`). The C++ shell changes compile on desktop Qt 4.8 and 5,
  but need a CI (Symbian) build before anyone installs them.
- **Owner decisions:** the light theme, a second playback backend (`docs/go-librespot-spike.md`), Pigler
  (`docs/pigler-spike.md`).

The roadmap list below is from the handoff and out of date; `BITCHORD_PLAN.md` has the boxes.

---

## 5. The work left, in order

Do these in this order. Each one ends with: checks pass, boxes ticked in `BITCHORD_PLAN.md`,
`NOTICE.md` updated if code was ported. One commit per item or per small group is fine.

### Step 6 of the Order: the quick wins (the owner's current request)

#### C1. Sleep timer (relay part): finish the draft

**Port from:** BitChord `SleepTimer.kt` (deadline, presets, custom, end of song) and its fade.

**Already written:** `relay/symspot_relay/sleep.py`, uncommitted, ~180 lines. Read it first.
It has `fade_volume(start, remaining_ms)` and a `SleepTimer(hub, commands, clock=time.monotonic)`
class:
- `start(minutes)`: deadline = `clock() + minutes*60`; clamps 1..720.
- `start_after_track()`: remembers the current track uri; pauses `END_LEAD_MS` (400 ms) before
  that song ends, or at once if the song has already changed. Returns `False` with no track.
- `cancel()`: puts the volume back, clears, publishes.
- `remaining_ms()`, `tick()` (one step: fade or pause), `_loop()` (ticks every `TICK_S`),
  `snapshot()` → `{"mode": "timer", "minutes", "ends_at_ms"}` / `{"mode": "track"}` / `None`,
  `_publish()` → `hub.update(sleep=snapshot)`.
- The fade starts in the last 30 s (`FADE_MS`), only while playing, only if the device reports a
  volume. It sends a volume call only when the level moved by ≥ 3 (`VOLUME_STEP`), because each
  is a Web API request. At the deadline: pause (if playing), then restore the starting volume.

**Fix in the draft:**
1. Pause and volume go straight to `commands.op_pause` / `op_volume`, which skips the
   `sync.nudge()` that `Commands.run()` does. Call `await self.commands.run("pause", {})` and
   `run("volume", {"pct": n})` instead (still inside the existing `try/except`; `run` raises
   `CommandError`).
2. `_loop` sleeps a flat 1 s. In "track" mode that can let ~0.6 s of the next song play. Sleep
   `min(TICK_S, max(0.05, remaining_ms/1000))` instead, so it wakes right at the deadline.
3. Make sure `cancel()` called from inside the loop (deadline reached) doesn't cancel its own
   task. It checks `asyncio.current_task()`; keep that, and add a test for it.

**Wire it in:**
1. `state.py`: add `"sleep": None` to `StateHub.state` so the key always exists.
2. `commands.py`: add `self.sleep = None` in `Commands.__init__`, and an op:
   ```python
   async def op_sleep(self, args):
       # {"minutes": n} | {"end_of_track": true} | {"off": true}
   ```
   - `off` → `await self.sleep.cancel()`.
   - `end_of_track` → `await self.sleep.start_after_track()`; if it returns `False`, raise
     `CommandError("bad_args", "nothing is playing")`.
   - `minutes` → `_int(args.get("minutes"), 1, MAX_MINUTES)`, then `start(minutes)`.
   - Return `{"sleep": self.sleep.snapshot()}`.
   - Note `run()` calls `sync.nudge()` after every op; that's harmless here.
3. `app.py` `Account.__init__`: after `self.commands = Commands(...)`, add
   `self.sleep = SleepTimer(self.hub, self.commands)` and `self.commands.sleep = self.sleep`.
   In `Account.stop()`, `await self.sleep.cancel()` first, so the volume is put back and the task ends.

**Tests** (`relay/tests/test_sleep.py`, new). Unit tests with a fake clock and a fake commands
object are simplest; add one end-to-end test through `POST /v1/cmd`.
- `fade_volume`: full above 30 s, 0 at 0, half at 15 s, never negative.
- Deadline: start(15), advance the fake clock 15 min, `tick()` → pause called once, then volume
  restored, then `hub.state["sleep"] is None`.
- Fade: at 20 s left with volume 60 → a volume call near 40; small moves under 3 send nothing.
- No fade when the device has `volume: None`; no fade while paused; still pauses at the deadline.
- End of track: track `ms` 200000, position 199700 → pauses. Track uri changed → pauses at once.
- Cancel mid-fade puts the volume back to the start level.
- Starting a new timer while one runs replaces it (one task, new deadline).
- Through the API: `POST /v1/cmd {"op":"sleep","minutes":30}` → 200 and `/v1/state` has
  `sleep.mode == "timer"` and `ends_at_ms` about 30 min ahead; `{"op":"sleep","off":true}` clears it;
  `{"op":"sleep","minutes":"x"}` → 400 `bad_args`.
- Tests mustn't wait real seconds. Drive `tick()` directly, or patch `TICK_S`.

Then: `NOTICE.md` row for `sleep.py` ← `SleepTimer.kt`. Tick C1's relay boxes.

#### C1. Sleep timer (phone part)

1. `Store.qml`: `property variant sleep: player.sleep ? player.sleep : null`.
2. `NowPlayingPage.qml`: a "Sleep timer" entry. The toolbar menu button currently opens
   `TrackMenu` (song actions). Either add a page `Menu` with "Sleep timer" and "This song…", or
   add "Sleep timer" as the last item of `TrackMenu` when it's opened from Now Playing. Pick the
   one that needs fewer taps and keep `TrackMenu` working everywhere else.
3. A picker: a Belle `SelectionDialog` with: Off (only when a timer runs), 15 min, 30 min, 45 min,
   1 hour, End of this song, Custom…. Custom opens a second dialog that steps in 5-minute units up
   to 12 h (720 min); a `Slider` with `stepSize: 5`, `minimumValue: 5`, `maximumValue: 720` and a
   live "2 h 35 min" label is fine. Send `store.command("sleep", {minutes: n})`,
   `{end_of_track: true}` or `{off: true}`.
4. Under (or in place of) the "Playing on …" line, a second small line when `store.sleep` is set:
   "Sleeps in 12 min" (minutes left = `ceil((ends_at_ms - (now - clockOffset)) / 60000)`; note
   `clockOffset` = local − relay) or "Sleeps after this song". Update it with a `Timer` every
   30 s **only while the page is active**. Under a minute: "Sleeps in under a minute".
5. Haptic `select` (see D1) when a choice is made.
6. Tick C1's phone box `[~]` (not tried on the N8).

#### C2. Song info / stats for nerds

**Port from:** BitChord `SongInfoDialog.kt` (the idea and layout; the numbers are ours).

1. Hold (`onPressAndHold`) the "Playing on …" line in `NowPlayingPage.qml` (give the `Text` a
   `MouseArea`). Open a `QueryDialog` or a simple custom dialog with label/value rows:
   - Song: name, artists, album, length, Spotify uri, explicit yes/no.
   - Device: name, type; "this phone" if `phoneIsPlayer`.
   - Audio (only when `phoneIsPlayer`): format `store.playFormat` (PCM/MP3), `audioStatus`,
     buffer `store.audioLatencyMs` ms. Bitrate: PCM is 44.1 kHz 16-bit stereo = 1411 kbps; MP3 is
     160 kbps (`libmp3lame -b:a 160k` in `relay/symspot_relay/api.py` around line 37).
   - Sync: `store.epoch`, `store.clockOffset` ms, relay round trip ms.
   - Connection: relay address `store.base`, TLS yes/no (`store.secure`), remote or local network
     (`store.remote`).
   - Lyrics: source and per-song offset, if lyrics were loaded (`lyricsModel.source`,
     `lyricsModel.offsetMs`).
2. Round trip: `Store` doesn't measure it today. Add `property int rttMs: -1`, and time one cheap
   request when the dialog opens: `GET /v1/health` (public, returns at once; route in `api.py`). Don't add a permanent timer for it.
3. Haptic `expand` when it opens.

#### C3. Recent searches

1. `SearchTab.qml`: keep the last 10 queries in `settings` (the global settings object used
   elsewhere as `settings.value(key, default)` / `settings.setValue(key, value)` /
   `settings.remove(key)`). Store them as one JSON string, e.g. `search/recent`.
2. Add a query when a search *returns results* (inside the `Relay.get` callback when
   `!err`), not on every keystroke (results update as you type). Move it to the front if it's
   already there; trim to 10; ignore blanks.
3. When the field is empty (`tab.query === ""`), show the recent list under the "Search Spotify"
   heading (or replace the hint text with it when the list isn't empty). Each row: a clock icon or
   none, the text. **Tap** → put it in the box (`box.searchText = q`) and `search()`.
   **Hold** → remove it (haptic `toggleOff`). Add a "Clear" link if there's more than one.
4. Tick C3.

#### D1. Haptic vocabulary

**Port from:** BitChord `Haptics.kt` (the names and what each is for).

1. In `haptic.js`, accept the new kinds: `tick`, `tap`, `select`, `toggleOn`, `toggleOff`,
   `skipNext`, `skipPrev`, `resume`, `pause`, `expand`. Keep the old names working as aliases
   (`light` → `tick`, `confirm` → `select`, `long` → `expand`) so nothing breaks while you move
   callers over.
2. In `Haptic.qml`, one `ThemeEffect` per kind, mapped to the nearest Belle effect. Suggested
   mapping (check each enum value exists in QtMobility 1.1's `ThemeEffect`; the safe ones already
   used are `BasicButton`, `SensitiveItem`, `ItemDrop`, `LongPress`):
   | kind | ThemeEffect |
   |---|---|
   | tick | `SensitiveItem` (or `ItemScroll`) |
   | tap | `BasicButton` |
   | select | `ItemDrop` (or `BasicItem`) |
   | toggleOn | `CheckBox` |
   | toggleOff | `CheckBox` (or `SensitiveButton`) |
   | skipNext / skipPrev | `BasicButton` (or `Flick`) |
   | resume / pause | `BasicButton` (or `PopupOpen` / `PopupClose`) |
   | expand | `PopupOpen` (or `LongPress`) |
   If an enum name is wrong, the whole `Haptic.qml` fails to load on the phone. The `Loader` in
   `main.qml` then leaves haptics off and the rest still runs, but nothing buzzes. So keep to
   names you can find in the QtMobility 1.1 docs, and say which ones are unverified.
3. Move callers to the meaningful kind. Current callers:
   - `MediaRow.qml:31` (armed for swipe) → `tick`; `:40` (swipe done) → `select`;
     `:262` → `tick`; `:269` (hold) → `expand`.
   - `IconButton.qml:35` → `tap` (the generic default).
   - `MiniPlayer.qml:153`, `:159` (swipes to next/prev) → `skipNext` / `skipPrev`;
     `:168` (play/pause) → `resume` or `pause` depending on the new state.
   - `NowPlayingPage.qml:335` (cover swipe) → `skipNext` / `skipPrev`; also the big play
     button → `resume` / `pause`; shuffle/repeat/heart → `toggleOn` / `toggleOff`.
   - `LyricsView.qml:172` (tap a line) → `tap`; `:224` (offset nudge) → `tick`.
4. Update `NOTICE.md` (haptic names from `Haptics.kt`). Tick D1 `[~]`.

#### D3. Titles

**Port from:** BitChord `SongText.kt` (the scroll-instead-of-ellipsis idea and the badge).

1. **Marquee** on the Now Playing title (`NowPlayingPage.qml`, the bold `Text` in `titleBlock`).
   - Wrap the `Text` in an `Item { clip: true }` the width of the column.
   - When `paintedWidth > width`: wait 1.5 s, scroll left at about 40 px/s to show the end, wait
     1.5 s, jump back (or scroll back), repeat. Use a `SequentialAnimation` on `x` with
     `PauseAnimation` steps. When it fits, `x = 0` and no animation.
   - Run it **only** when `page.status === PageStatus.Active` and the screen is on, and restart
     it from 0 on every song change (`onTrackUriChanged`). Stop it while the cover is being
     swiped (`artBox.offset !== 0`).
   - Clip is cheap; a moving `Text` repaints only its own box. That's why this is safe on the N8.
     A fade-out edge would need a gradient over a solid background, which the mesh backdrop isn't,
     so no fade.
2. **Explicit badge**: a small rounded box with "E" before the title, in the secondary colour
   (`page.chromeDim` on Now Playing, `platformStyle.colorNormalMid` in lists), when
   `track.explicit`. `MediaRow.subtitle()` already writes a plain "E" into the subtitle text;
   replace that with a real badge `Rectangle` in the row (keep the row height the same), and add
   the badge on Now Playing and in `MiniPlayer` too. Make it a small component
   (`components/ExplicitBadge.qml`, add it to `components/qmldir`).
3. Tick D3 `[~]`.

#### D5. Small UX

**Port from:** BitChord `QueueActionNotice.kt`, `ShelfRow.kt`, `PillSegmentedControl.kt`.

1. **"Added to queue" notice above the mini player.**
   - Today `MediaRow.qml:43` and `TrackMenu.qml:51` call `store.toast("“name” added to the queue")`,
     which opens Belle's `InfoBanner` at the top of the screen.
   - Add a signal on `Store`, e.g. `signal notice(string text)`, and use it for queue adds instead
     of `toast`.
   - In `main.qml`, a small rounded dark pill just above the mini player
     (`y: miniPlayer.y - height - 8`, or above the toolbar when the mini player is hidden). It
     slides up 12 px and fades in (150 ms), stays 2 s, fades out. A new notice while one shows
     replaces the text and restarts the 2 s.
   - Keep `toast` for errors and everything else.
2. **Shelves snap.** In `HomeTab.qml` (horizontal `ListView` around line 134), add
   `snapMode: ListView.SnapToItem`. Check the header spacer still lines the first card up with
   the left padding; if snapping pulls the first card to the edge, set
   `preferredHighlightBegin`/`highlightRangeMode` or drop the header spacer and use a left margin
   another way. One line if it behaves.
3. **Sliding pill filter in Library.**
   - Today `LibraryTab.qml` shows Liked Songs, then two link rows (Albums, Artists) that open
     other pages, then the playlists.
   - Replace the two link rows with a segmented pill at the top: **Playlists / Albums / Artists**.
     The list below switches its `path` (`/v1/playlists`, `/v1/albums`, `/v1/artists` with
     `cursor: true` for artists, the same as `ListPage` uses). Liked Songs stays the first row of
     the Playlists view.
   - The pill: a rounded track `Rectangle` (`#22ffffff`) with three labels, and one highlight
     `Rectangle` that slides under the selected label (`Behavior on x { SpringAnimation {
     spring: 3; damping: 0.3 } }` or a 200 ms `NumberAnimation` with `Easing.OutCubic`). Flat
     fills only. Haptic `select` on change. Remember the choice in settings (`library/filter`).
   - Make it a component (`components/PillSegmented.qml`, in `qmldir`), with `model` (labels)
     and `currentIndex`, so the search tab can reuse it later.
4. Tick D5 `[~]`.

#### Wrap up step 6
1. Run all four checks (section 2). Fix anything red.
2. Tick the boxes in `BITCHORD_PLAN.md` (relay-tested → `[x]`; phone → `[~]`).
3. `NOTICE.md`: rows for every new ported file or idea (`sleep.py` ← `SleepTimer.kt`,
   `haptic.js` ← `Haptics.kt`, `PillSegmented.qml` ← `PillSegmentedControl.kt`,
   queue notice ← `QueueActionNotice.kt`, marquee/badge ← `SongText.kt`,
   song info ← `SongInfoDialog.kt`).
4. Commit on `claude/bitchord-c-d`. Ask the owner before pushing or opening a PR (stacked on
   PR #3's branch, see section 4).
5. Tell the owner what to try on the N8: sleep timer set from the phone and from another device
   (fade audible, pauses, volume back afterwards), "end of this song", the stats dialog numbers,
   recent searches surviving an app restart, every haptic kind actually buzzing, marquee not
   stuttering the audio, queue notice position with and without the mini player, shelf snapping,
   the pill sliding.

### Step 5 (owner, can happen any time): N8 test of A and B
- A8: lyrics sync with PCM, with MP3, and as a remote; scrolling smooth; no audio stutter.
- B9: backdrop fade, cover spring and scrubber smooth; no audio stutter.
The owner does these on the real phone. If they report problems, fix those **before** steps 7–9:
they add more motion.

### Step 7: Phase E1–E3, word-timed lyrics
Read Phase E in `BITCHORD_PLAN.md`. In short:
- **E1 (relay)**: port BitChord's TTML parser (`TtmlLyrics.kt`) and the sources `BetterLyrics.kt`,
  `LyricsPlus.kt`, `BiniLyrics.kt` into `lyrics.py` as more sources in the existing `ask_all` list,
  ahead of LRCLIB. These are **unofficial mirrors of Apple Music lyrics: off by default**, behind a
  config switch (e.g. `SYMSPOT_WORD_LYRICS=1`) and later a setting. Lines gain
  `"w": [[startMs, endMs, "word"], ...]`; singer (`ttm:agent`) and background vocals kept.
  Line-only answers stay as they are. Test with recorded fixture responses in a fake server, as
  `test_lyrics.py` does for LRCLIB. Don't hit the real hosts in tests.
- **E2 (phone)**: only the *current* line is built from words: a `Flow` of `Text`s, each at 0.45
  until sung, then 1.0. Other lines stay one `Text`. Spike first: is rebuilding one `Flow` per line
  change smooth on the N8? Ask the owner to try a test build before finishing.
- **E3**: duet sides (lines alternate alignment when the singer changes; flip the whole song if
  nearly all lands right) and background vocals smaller (0.94) and dimmer (0.72).

### Step 8: Phase D2, D4, D6, motion (only after the owner's N8 test says there's headroom)
- **D2**: spike first: can the N8 slide a full Now Playing page at 30 fps? If yes, open it from the
  mini player on a critically damped spring (~0.45 s), drag down to close (past ¼ height), cover
  flies between mini and big. If no, keep the page push and only fly the cover image.
- **D4**: next/prev triangles slide one slot on tap (two images in a clipped box); play↔pause
  scale-and-cross-fade.
- **D6**: a "Reduce animation" switch in `SettingsPage.qml` (springs become short fades, backdrop
  fade becomes a cut, marquee off); artist page header tinted via `/v1/palette` (as
  `CollectionPage.qml` already does for albums).

### Step 9: E4, E5, C4, then F1–F3
- **E4**: lyrics source list in Settings with on/off and order (BitChord `LyricsSourcesDialog`).
- **E5**: landscape Now Playing: cover and controls left, lyrics right (`LandscapePlayer.kt`).
- **C4**: Last.fm and ListenBrainz scrobbling on the relay, set up on the relay's setup page;
  scrobble after half the song or 4 minutes. Keys/tokens live in the relay's config, never on the phone.
- **F1**: Replay: the relay logs each song played per month; a phone page with cards for minutes,
  top song, artist, album.
- **F2**: lift-to-menu lite: holding a row scales it to 1.03, dims the page, opens the menu under it.
- **F3**: lyrics share card: the relay renders a 9:16 PNG on the cover's colours; shown as a QR code
  or on the relay's setup page.

### Never (the N8 can't, see the table in `BITCHORD_PLAN.md`)
Live blur / frosted glass, per-syllable sweep with glow, Automix, lossless/EQ/speed, video canvas,
lyrics translation, Discord/Listen Together/backup/Wear/TV. Don't start these.

---

## 6. Traps already hit (so you don't hit them again)

- **QML id clashes.** An `id` that equals a property name of a child component shadows it. In
  `NowPlayingPage.qml` the lyrics model is `lyricsModel`, not `lyrics`, because `LyricsView` has a
  `lyrics` property.
- **Lyrics offset sign.** Positive `offsetMs` means "words later": position = `pos_ms − offsetMs`;
  seek target = `t + offsetMs`. The caption matches this. Don't flip it.
- **Clocks.** The relay's `at_ms` is relay wall time; the phone's `clockOffset` = local − relay. To
  turn a relay time into phone time, add `clockOffset`. The sleep timer's `ends_at_ms` is relay
  wall time.
- **Pillow.** `Image.getdata()` gives a deprecation warning in new Pillow; use `getpixel` or
  `tobytes`. 8-bit rounding makes colour maths land a hair off (a palette test needed 0.61, not 0.62).
- **Ruff.** The repo uses ruff with UP/SIM/RUF rules. Run `uvx ruff check --fix <your files>` and then fix the
  rest by hand (nested `if` → one `if`; unused unpacked names → `_name`).
- **Relay 404s.** `Relay.get` on the phone reports `err.status === 404` for an unknown track; the
  lyrics model treats it as "none", not "error". Follow the same pattern for new endpoints.
- **Spotify Web API per-call cost.** Every volume/pause is a request with rate limits. Don't send
  one per frame (the sleep fade only sends when the level moves by ≥ 3).
- **Things that need the N8.** Anything about smoothness, haptics, fonts, or `ThemeEffect` names
  can't be checked on the Mac. Mark it `[~]` and list it for the owner.

---

## 7. Done means

- Every item in step 6 is built; the four checks pass; `BITCHORD_PLAN.md` boxes are ticked
  honestly; `NOTICE.md` lists the new ports; work is committed on `claude/bitchord-c-d`.
- The owner has a short list of what to try on the N8.
- Steps 7–9 are only started after the owner says so (they choose the order after the N8 test).
