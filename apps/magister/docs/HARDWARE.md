# Hardware test protocol (N8)

The owner fills the **N8 result** column; agents never mark a row pass. Status words are exact: *compile-checked in CI*
(the `.sis` build), *rendered in the harness* (Qt 6 on a desktop), *verified on an N8*.

As of 2026-12-26 **no row has been run on an N8**, and the `.sis` has never been built: `magister-build-sis.yml` has not
run. The phone app is rendered on a desktop only: Qt 6 (`tools/uiharness`) and Qt 4.8 (`tools/qt4`), both with stand-ins
for the Belle components; CI runs both.

To test: run `magister-build-sis.yml`, install `Symmagister.sis`, start the relay with `--demo` (code `246810`) on the same
Wi-Fi. Repeat the rows that show school data with the real account once `VERIFY-LIVE.md` is done.

Build: `________`  Firmware: `________`  Date: `________`

| # | Test | Steps | Expected | N8 result |
|---|---|---|---|---|
| H1 | Install | Install the `.sis` | Installs without a certificate error; icon shows | untested |
| H2 | Cold and warm start | Start, close, start again | Setup or Vandaag within about 4 s | untested |
| H3 | Pair, wrong code | Relay address and `000000` | Dutch error; nothing stored | untested |
| H4 | Pair | The right code | Vandaag with the pupil's name | untested |
| H5 | Vandaag | Look, scroll | Current or next lesson, today's rows with start and end time, grades, unread count | untested |
| H6 | Rooster | Tap five days, an empty one, "Volgende lesdag" | Breaks, a changed and a test lesson marked; no clipped text | untested |
| H7 | Cijfers | Open a year and a subject, type in the calculator | Averages; the virtual keyboard doesn't hide the field; comma works | untested |
| H8 | Berichten | Scroll the inbox, "Meer laden", search | Smooth scrolling; search results | untested |
| H9 | Message text | Open a message with bold text, a list and a link | Qt 4.7 draws it: no tags shown, nothing turns bold after a link | untested |
| H10 | Links | Tap a link below a message | The browser opens it | untested |
| H11 | Attachment | Download a text file and an image | Saved in `E:\Symmagister`; opens | untested |
| H12 | Mark read | Open an unread message, go back | Dot gone, here and in Magister | untested |
| H13 | Relay away | Stop the relay, press Verversen, wait 20 s | "offline — bijgewerkt om …", old data stays, no endless spinner | untested |
| H14 | Relay back | Start it, wait a minute | Banner goes away by itself | untested |
| H15 | News | Keep the app open; change something on the relay (or wait for real news) | A banner within the long-poll | untested |
| H16 | Removed phone | Remove the phone on the relay page, press Verversen | Back at setup with the reason; no cached data | untested |
| H17 | Ontkoppel | Meer → Ontkoppel | Confirm dialog, then setup | untested |
| H18 | Page changes | Lite mode on and off, open and close a subject | On: no slide. Off: slides | untested |
| H19 | Memory | Use for 10 minutes, check free RAM | No crash, heap within 32 MB | untested |
| H20 | Battery | 30 minutes in the foreground on the long-poll | Note the percentage used | untested |
| H21 | School lists | Meer → Opdrachten, Studiewijzers, Activiteiten, Verzuim | Each loads; back returns to Meer | untested |
| H22 | Week view | Rooster → Week, tap a day's heading | Seven days; tapping a heading opens that day | untested |
| H23 | Sign up | A harmless activity: sign up, then off | Confirm dialog each time; Magister shows the change | untested |
| H24 | Write | Answer a message to yourself | Confirm dialog; arrives once; shows in Verzonden | untested |
| H25 | Keyboard in a message | Type a long message | The text field stays visible above the keyboard | untested |
| H26 | Picture | Download an image attachment | Shown in the app without running out of memory | untested |
