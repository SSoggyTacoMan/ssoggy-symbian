# Symspot on the N8: hardware test sheet

One table per area. **Only the owner fills in *N8 result*** (pass / fail / note), with the date and the firmware
(`*#0000#`, Reborn version, SSL patch yes/no). Agents never mark a row pass; everything here is
*not verified on N8* until a human writes a result. A failing row becomes an issue for the next milestone.

How to run the long parts (relay, tone, report) is in [phone/TESTING.md](../phone/TESTING.md); Back/Exit
details are in [phone/TESTING_BACK.md](../phone/TESTING_BACK.md). The **Phone test** page (Settings → Phone test)
sends its numbers to the relay (`~/.config/symspot/diag/`); quote the file name in the result column. Each
report also gets a `.md` file beside it with ready-made rows (numbers only, no verdict), and the page's
**Summary** block is one screen to photograph.

Phone facts for this run: firmware ____ · Reborn ____ · SSL patch ____ · Qt (Settings → About) ____ · build ____

## 0. Launch

Symspot opened and closed again by itself (reported 2026-12-10). The branch `quality/spotify` adds a start-up guard
and a "safe" test build; these rows find the cause.

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| L1 | startup.log | Rename or delete any existing `E:\Data\Symspot\startup.log` first (an older build's log survives a launch that dies before writing), then open Symspot once and read it. | Last line `running` (good) or a step name. No file = the phone refused to load the program, or the build never reached/wrote the log | | | |
| L2 | Release build opens | Install `symspot-sis`, open it | The app shows the welcome or home screen and stays open | | | |
| L3 | Guard | If L2 closed and the log ended in `media keys`, `widget start` or `library`: open again | Opens; Settings → About says what it left out | | | |
| L4 | Safe build | Install `symspot-safe-sis`, open it | Opens; About says "without widget, keys, pcm" | | | |
| L5 | qmake build | Install `symspot-qmake-sis`, open it | Opens (same toolchain as Symchat) | | | |
| L6 | Widget build | Only if L2 passes: build with `--variant full`, open it | Opens; the widget is offered under *Add content* | | | |

Reading the result: L2 fails + L4 passes → one of the libraries only the safe build leaves out (QtMultimedia, RemCon — the widget is out of the release build too); L4 fails +
L5 passes → `tools/symbuild.py` (GCC 4.6.3 link) is at fault; L5 fails too → something both builds share
(QML start, capabilities, Qt Quick Components missing).

## 1. Install, TLS, pairing (TESTING.md steps 1–4)

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| T1 | Install | Copy `.sis`, open in File manager | Installs after one "untrusted" question | | | |
| T2 | Pair | Find relay / type address, compare key, approve code | Paired; key matches setup page | | | |
| T3 | HTTPS (S6) | Phone test → Test HTTPS | ✓ with protocol and cipher shown | | | |
| T4 | TLS version | Note the protocol T3 shows | TLSv1.2 (relay accepts 1.0+) | | | |
| T5 | SNI | Relay behind nginx with **two** HTTPS vhosts on one IP; point the phone at the second | Connects to the right certificate. Fail = the phone sends no SNI → public relay needs its own IP/port | | | |
| T6 | `supportsSsl()` | Phone test page top line | "SSL in Qt: yes" | | | |
| T7 | Certificate change | Regenerate the relay certificate, open Symspot | Clear message that the key changed; no silent re-pin | | | |

## 2. Sound (S1, TESTING.md step 5)

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| A1 | PCM 30 min | Tone, PCM, 30 minutes, 3 skips at minute 5 | No gaps except the skips | | | |
| A2 | MP3 30 min | Same with MP3; listen at 2:15 | Plays past 2:15 and to 30 min (QTMOBILITY-2052) | | | |
| A3 | AAC 10 min | AAC, 10 minutes | No cut-off | | | |
| A4 | Skip latency | Note "restart" time per format | < 2 s on WLAN | | | |
| A5 | Weak WLAN | Walk to the far end and back during A1 | Dropouts recover by themselves; underrun counter rises | | | |
| A6 | Relay restart mid-song | Stop and start the relay while a song plays | Phone shows "Reconnecting…", resumes within ~10 s | | | |
| A7 | librespot crash mid-song | `pkill librespot` while a song plays | Relay restarts it; phone resumes or says why not | | | |
| A8 | WLAN loss | Turn WLAN off 20 s, on again | Resumes; no app close | | | |
| A9 | Phone call | Call the N8 during playback | Pauses, resumes after the call | | | |
| A10 | Alarm | Clock alarm during playback | Pauses for the alarm, resumes | | | |
| A11 | Headset unplug | Pull a wired headset | Pauses (does not blast the speaker) | | | |
| A12 | Bluetooth disconnect | Switch off a BT headset | Pauses | | | |
| A13 | Battery | Screen off 30 min, PCM, charger off | Note bars / % before and after | | | |
| A14 | Battery per hour | Screen off 60 min, MP3 | Note % used | | | |
| A15 | Tap-to-sound | Next on Now Playing; time to new song | Note seconds (Phone test shows epoch restart time) | | | |
| A16 | Quality Auto | Settings → Auto; play on WLAN, then over the public relay | PCM on WLAN, MP3 160 over the internet (state `stream.format`) | | | |
| A17 | Quality High / Low | High then Low, 10 min each, public relay | MP3 320 / MP3 128 play without gaps; note data used | | | |
| A18 | Buffer presets | Mobile buffer on 3G, 10 min; WLAN buffer on WLAN | Fewer cut-outs on Mobile; skips still < 3 s | | | |
| A19 | Stream warnings | Stop librespot while playing on the phone | State shows `degraded: no_audio`; phone says why | | | |
| A20 | Local file seek | Local MP3, seek 5 times while playing and once paused | Lands where tapped; no stall (QML writes `Audio.position` once, guarded) | | | |
| A21 | AAC through the player | Phone test, AAC 10 min | Plays; if yes, "Low" may move to AAC 96 (owner decision) | | | |

## 3. Keys and the rest of the phone (TESTING.md steps 6, 6b)

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| K1 | Volume keys | Vol +/− on the Phone test page | Counters rise | | | |
| K2 | Headset keys | Play/pause, next, previous | Counters rise; actions work while playing | | | |
| K3 | Widget | (only with a widget build, L6) Add content → Symspot | Cover + 3 lines, follows skips | | | |
| K4 | Popups | Background + skip from another device | Popup ~1.5 s later; tap opens Symspot on the right page | | | |
| K5 | Car / BT display | Connect a car stereo with a screen | Title, artist, duration and play state show | | | |
| K6 | Widget update on song change | With K3, skip | Widget changes within 2 s | | | |

## 4. Back and Exit (TESTING_BACK.md)

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| B1 | Back while playing | Back from Home/Search/Library roots, reopen from task switcher | No prompt; audio continues; same tab returns | | | |
| B2 | Back with local file playing | Back on root, tap widget | Audio continues; widget restores the app | | | |
| B3 | Remote playback | Back while another device plays; skip there; tap popup | Widget updates; popup restores | | | |
| B4 | Paused | Back on root while paused | Closes without prompt; gone from task switcher | | | |
| B5 | Exit | Options → Exit while playing: Cancel, then Exit | Cancel keeps playing; Exit closes and stops phone playback | | | |

## 5. Screens and motion (BitChord `[~]` items)

Every row is built and **not verified on N8**. Run each with Lite mode **on** (default) and then **off**
(Settings → Look and feel → Lite mode), and read the frame meter (Phone test → 4 · Motion) where a row says *fps*.

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| M1 | Frame meter baseline | Phone test → 4 · Motion → "Measure motion", Lite on then off | Note average fps, worst frame and frames under 20 fps (D2 asks: 30 fps?) | | | |
| M2 | Backdrop crossfade (B2) | Skip on Now Playing, Lite off | Smooth fade, no audio stutter; fps | | | |
| M3 | Cover breathing (B5) | Pause/play, Lite off | Smooth; fps | | | |
| M4 | Title slide with swipe (B6) | Swipe the cover | Title follows and settles | | | |
| M5 | Marquee (D3) | Long title | Scrolls after 1.5 s; Lite on: no marquee | | | |
| M6 | Skeleton rows (B8) | Open a big playlist | Rows pulse, no jank | | | |
| M7 | Scrubber (B4) | Drag the bar | Grows under finger, seek on release | | | |
| M8 | Lyrics (A3–A7) | Lyrics at start, middle, end of a song; PCM, MP3, remote | Line in sync; scroll smooth; tap a line seeks | | | |
| M9 | Lyrics offset (A7) | ± buttons, hold to reset | Moves 250 ms per tap; remembered per song | | | |
| M10 | Lyrics area grow (G) | Tap lower part in lyrics mode | One relayout, smooth | | | |
| M11 | Now Playing stack | Lyrics + sleep timer + queue open together | Still responsive; fps | | | |
| M12 | Queue jump with lyrics open | Tap a queue row while lyrics show | Jumps; lyrics follow the new song | | | |
| M13 | Sleep timer (C1) | 1 min, then "end of song" | Fades over the last 30 s, pauses, volume restored | | | |
| M14 | Song info (C2) | Hold "Playing on" | Format, bitrate, buffer, epoch shown | | | |
| M15 | Recent searches (C3) | Search 3 things, clear field | Listed; hold removes | | | |
| M16 | Haptics (D1) | Tap, toggle, skip | Distinct short buzzes, none too long | | | |
| M17 | Explicit badge, queue notice, shelf snap, library pill (D3, D5) | Look around Home/Library | Readable; snapping works | | | |
| M18 | Headers (G1, G2) | Open an album and an artist | Header dissolves into the page colour | | | |
| M19 | Mini player pill and list fade (G) | Scroll a list | Fade above the pill, no blur | | | |
| M20 | Replay page (F1) | Library → Replay | Opens in < 2 s; note seconds | | | |
| M21 | History and playlist filter (G) | Recently played; Add to playlist filter | Works with accents and word order | | | |
| M22 | Landscape Now Playing | Turn the phone on Now Playing | Turns; other pages stay portrait | | | |
| M24 | Duets and background vocals (E3) | Relay with `SYMSPOT_WORD_LYRICS=1`; a duet with lyrics open | Second singer on the right, backing line smaller; scrolling still smooth | | | |
| M25 | Lyrics sources (E4) | Settings → Where lyrics come from; switch one off, move one up, reopen lyrics | Remembered; lyrics come from the first one that is on | | | |
| M26 | Scrobbling (C4) | Connect ListenBrainz or Last.fm on the setup page; play a song past half; open Settings | The song is in that account's history once; Settings names the account | | | |
| M27 | Lyrics card (F3) | Now Playing → menu → Share lyrics…; pick 3 lines; scan the code with another phone | The other phone shows the picture | | | |
| M28 | Top picks and placeholders (G3, G5) | Open Home on a slow connection; swipe the tall cards | Cards snap and read well; empty covers show the note | | | |
| M29 | Welcome on the mesh (G6) | Unpair, look at both screens | Text readable in daylight; pills easy to hit | | | |
| M30 | Reorder a playlist (U3) | Your own playlist → lines in the toolbar; drag a song down past one screen, then up | Row follows the finger; same order in Spotify afterwards | | | |
| M31 | Volume on Devices (U5) | Devices; drag the volume of the playing device | That device changes; the row is lit | | | |
| M32 | Song menu tiles (U7) | Hold a song; try all three tiles | Menu closes, each does its job; the tiles fill the menu's width | | | |
| M33 | Replay cards (U8) | Replay → play button; tap right and left | Cards change at once; past the last one goes back | | | |
| M23 | Light/high contrast and font size (S9) | Settings → Theme, Text size (blocked: those settings do not exist yet — S9) | Readable in sunlight; nothing clipped | | | |

## 6. Local files and offline

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| F1 | Library scan | Library → On this phone, 2000 files | Note time and whether memory warnings appear | | | |
| F2 | Local playback | Play, next, previous, seek, auto-advance | All work; seek in C++ (no `Audio.position` write) | | | |
| F3 | Offline open | Relay off, open Symspot | Last library shows with "Can't reach relay: showing what was saved at hh:mm" | | | |
| F4 | Offline while open (S5) | Home loaded; stop the relay; pull down to reload | The rows stay, with the "saved at" line; nothing goes blank | | | |
| F5 | Relay health (S5) | Settings → Phone test → *Check relay* | One line: relay version and `player ok`/`idle`; librespot version; Spotify calls; disk free | | | |
| F6 | Unplayable song (S5) | Play a song that is not available in your country | Toast "Spotify won't play that song here, so it was skipped.", and the next song starts (no silence) | | | |
| F8 | Podcast resume (S6) | Library → Podcasts → a show; play an episode you stopped halfway on another device | Starts at that point; the row said "nn min left" | | | |
| F9 | Device volume (S6, U5) | Devices page: move the slider of a device that is not playing | That device's volume changes; the playing one keeps its volume | | | |
| F10 | Autoplay (S6) | Play the last song of an album on the phone | Similar songs follow (relay `SYMSPOT_AUTOPLAY=on`, the default); `off` stops | | | |
| F11 | Pin upgrade (S9) | Pair over HTTPS with a build from before S9, install this build, open Symspot | Still connects; Settings shows a relay key matching the setup page's SHA-256 | | | |
| F12 | Changed relay key (S9) | Reinstall the relay (new certificate), open Symspot | Settings says the key changed; "Forget relay key and pair again" goes back to pairing | | | |
| F7 | Quota message (S5, only if reachable) | When Spotify answers 429 QUOTA_EXCEEDED | Toast names the quota and the wait; lists show their saved copy | | | |

## 7. Public relay

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| P1 | MP3 over 3G | Public relay, WLAN off, MP3 160 | Plays 10+ min | | | |
| P2 | AAC 64/96 over 3G | Same with AAC (blocked: no AAC playback path yet — the Phone test AAC option plays a tone only) | Plays 10+ min; note data used | | | |
| P3 | Relay uptime | Relay up 1 hour, librespot restart | Phone keeps working | | | |

## Results log

| Date | Build | Who | Summary |
|---|---|---|---|
| | | | |
