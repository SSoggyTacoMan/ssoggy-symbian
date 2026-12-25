# Notices

Symspot is licensed under the GNU General Public License, version 3 only (GPL-3.0-only), the same
license as BitChord. See [LICENSE](LICENSE).

Until December 2026 Symspot was MIT-licensed. It moved to GPL-3.0 so it can include code ported
from BitChord.

## BitChord

Parts of Symspot are ported from **BitChord** by Kushagra Singh and contributors,
<https://github.com/kushagrasinghx/BitChord>, licensed under the GNU GPL v3. The ports are based on
commit `a085ac6fa7690f017f10ad49a22992c68061cd5f`.

BitChord is written in Kotlin, so nothing is copied byte for byte. Its logic, constants and comments
are translated into Python (relay) and ES5 JavaScript / QML 1.1 (phone). Each ported file says
which BitChord file it comes from in its header.

| Symspot file | Ported from (BitChord) |
|---|---|
| `relay/symspot_relay/lyrics.py` | `shared/.../data/lyrics/LrcLib.kt`, `LyricGaps.kt`, `LyricSections.kt`, `LyricsRepository.kt` |
| `relay/symspot_relay/wordlyrics.py` | `shared/.../data/lyrics/TtmlLyrics.kt`, `LyricAlignments.kt`, `LyricGaps.kt`, `BetterLyrics.kt`, `LyricsPlus.kt`, `BiniLyrics.kt`, `LrcRed.kt` (matching a recording) |
| `phone/qml/pages/LyricsSourcesPage.qml` | `app/.../ui/components/LyricsSourcesDialog.kt` (idea) |
| `phone/qml/js/lyricclock.js` | `sharedUi/.../ui/player/LyricClock.kt`, `LyricFocus.kt` |
| `phone/qml/components/LyricsView.qml` | `sharedUi/.../ui/player/PlayerLyrics.kt` (constants and behaviour) |
| `relay/symspot_relay/art.py` | `sharedUi/.../ui/player/ArtworkMeshBackdrop.kt`, `sharedUi/.../ui/theme/ArtworkPalette.kt`, `DetailScreen.kt` (full-bleed sleeve), `graphics/FadeCurve.kt` |
| `phone/qml/components/Scrubber.qml` | `sharedUi/.../ui/player/ThinSlider.kt` (shape and behaviour) |
| `phone/qml/components/Placeholder.qml` | `sharedUi/.../ui/components/Skeletons.kt` (row skeletons) |
| `phone/qml/pages/NowPlayingPage.qml` | `NowPlayingScreen.kt` (`artScale`), `PlayerChrome.kt`, `SongInfoTransition.kt`, `ArtworkMeshBackdrop.kt` (scrim, fade), `SongText.kt` (title marquee) |
| `relay/symspot_relay/sleep.py` | `shared/.../playback/SleepTimer.kt` (deadline, end of song, `calculateFadeVolume`) |
| `phone/qml/components/SleepPicker.qml` | `SleepTimer.kt` (presets, custom up to 12 h, end of song) |
| `phone/qml/components/SongInfo.qml` | `sharedUi/.../ui/player/SongInfoDialog.kt` (idea and layout) |
| `phone/qml/js/haptic.js`, `phone/qml/components/Haptic.qml` | `Haptics.kt` (the names and what each is for) |
| `phone/qml/components/ExplicitBadge.qml` | `SongText.kt` (explicit badge) |
| `phone/qml/components/PillSegmented.qml` | `PillSegmentedControl.kt` |
| `phone/qml/main.qml` (queue notice) | `QueueActionNotice.kt` |
| `phone/qml/pages/HomeTab.qml` (shelf snapping) | `ShelfRow.kt` |
| `phone/qml/components/HeroHeader.qml`, `PlayActions.qml` | `app/.../ui/screens/DetailScreen.kt` (header, action row) |
| `phone/qml/components/MiniPlayer.qml`, `phone/qml/main.qml` (fade) | `app/.../ui/components/MiniPlayer.kt`, `FloatingBottomBar.kt`, `BottomFadeScrim.kt` |
| `phone/qml/pages/NowPlayingPage.qml` (lyrics full screen) | `sharedUi/.../ui/player/LyricsControlsGesture.kt` (the idea) |
| `relay/symspot_relay/webapi.py` (`history`) | `app/.../ui/screens/HistoryScreen.kt` (the idea) |
| `phone/qml/js/util.js` (`fold`, `matchesWords`) | `app/.../ui/components/PlaylistFilter.kt` |
| `relay/symspot_relay/card.py`, `phone/qml/pages/LyricsCardPage.qml` | `app/.../ui/player/LyricsShareCard.kt` (idea and layout) |
| `relay/symspot_relay/art.py` (`pick_jpeg`), `phone/qml/components/PickCard.qml` | `sharedUi/.../ui/screens/TopPicksShelf.kt` |
| `phone/qml/components/Cover.qml`, `phone/tools/make_icons.py` (`cover_empty`) | `app/.../ui/components/CoverPlaceholder.kt` |
| `phone/qml/pages/WelcomePage.qml`, `phone/qml/components/CapsuleButton.qml` | `app/.../ui/onboarding/OnboardingScreen.kt` (look) |
| `phone/qml/pages/ReorderPage.qml` | `app/.../ui/components/ReorderPlaylistPage.kt` |
| `phone/qml/pages/DevicesPage.qml` (volume) | `sharedUi/.../ui/player/AudioOutputSheet.kt` (idea) |
| `phone/qml/pages/ReplayStoriesPage.qml` | `app/.../ui/replay/ReplayStories.kt` |
| `relay/symspot_relay/scrobble.py` | `app/.../data/scrobbling/ScrobbleManager.kt`, `ListenBrainzManager.kt`, `ScrobbleOutbox.kt` |
| `relay/symspot_relay/replay.py` | `app/.../data/stats/ListeningStats.kt` (month files, periods, top lists, 36 months kept), `ui/replay/ReplayModel.kt` ("member since") |
| `phone/qml/pages/ReplayPage.qml` | `app/.../ui/replay/ReplayScreen.kt`, `ReplayCard.kt` (layout, cards on the cover's colours) |

## Lyrics data

Lyrics come from [LRCLIB](https://lrclib.net), a free community database. The relay fetches them
on demand and caches them on the relay host; they aren't part of this repository.

With `SYMSPOT_WORD_LYRICS=1` the relay also asks BetterLyrics, BiniLyrics and LyricsPlus, which are
unofficial mirrors of other services' lyrics. That is off by default.
