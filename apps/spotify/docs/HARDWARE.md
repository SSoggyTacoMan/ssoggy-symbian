# Hardware test protocol (N8)

One table; the owner fills the **N8 result** column. Agents never mark a row pass — only the owner
can, after a hardware run. Status words are exact: *compile-checked* (CI `.sis` build), *rendered*
(desktop harness), **not verified on N8**. BITCHORD_PLAN.md markers follow the same rule: never turn
a `[~]` into an `[x]`.

As of 2026-12-12 **no row has been run on an N8**. Test rig: the `.sis` from a manual
`spotify-build-sis.yml` run of the current branch. The long first sitting is scripted in
[phone/TESTING.md](../phone/TESTING.md) (Settings → Phone test page drives it); this table is where
its numbers land.

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| P-H1 | Install + launch | Install the `.sis`, open | UI loads, relay reachable (S6 gate) | untested | | |
| P-H2 | Audio format for 30 min | Phone test page, each format | No dropouts; note which formats pass (decides D4 conveyor) | untested | | |
| P-H3 | Test-tone restart time | Phone test page | Note the gap when the tone restarts (decides D4) | untested | | |
| P-H4 | Volume/headset keys | During playback | Keys reach the app (S3) | untested | | |
| P-H5 | Frame rate, full UI | Frame meter in Settings, scroll a long list | Note fps; decides whether Lite mode stays default-on and whether motion work may start | untested | | |
| P-H6 | Lite mode | Toggle Lite, scroll | Rows render without the heavy decoration; default is on | untested | | |
| P-H7 | Connect playback | Play from another device to the phone | librespot session starts, audio plays | untested | | |
| P-H8 | Lyrics sync | Play a track with lyrics | Lines advance with the track | untested | | |
| P-H9 | Local playback | Phone-only track | Plays without the relay | untested | | |
| P-H10 | Cover art | Browse library/feed | Covers draw at the shrunk sizes; memory steady over 200 rows | untested | | |
| P-H11 | Search | Search a long library | Results within a second on the 680 MHz ARM11 | untested | | |
| P-H12 | Battery | App open in Now Playing, screen off, 1 h | Note drain per hour | untested | | |
| P-H13 | Replay queue | Queue a few tracks, replay | Queue persists across restart | untested | | |
