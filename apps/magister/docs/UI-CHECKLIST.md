# UI checklist

Run `relay/.venv/bin/python tools/uiharness/run.py --scenario all` and look through `dist/ui/`. "Harness" is what a
scenario asserts or what was seen in its screenshots; "N8" is the owner's, see [HARDWARE.md](HARDWARE.md).

| Screen | Checked | Harness | N8 |
|---|---|---|---|
| Setup | empty, wrong code, pairing | yes (`setup`) | no |
| Vandaag | current lesson, rows, breaks, homework, test | yes (`main`) | no |
| Rooster | week strip, changed lesson, empty day, next school day | yes (`main`) | no |
| Cijfers | years, averages, subject, calculator, bad input | yes (`main`) | no |
| Berichten | inbox, search, message, links, attachments, mark read | yes (`main`) | no |
| Meer | account, Lite mode, uncouple button | yes (`main`); the confirm dialog is not exercised | no |
| Offline | stale banner with cached data | yes (`offline`) | no |
| Login ran out / phone removed | banner; back to setup, cache gone | yes (`auth`; `needs_login` is injected into the app) | no |
| Parent with two children | child switcher | no screenshot | no |
| Attachment download | the C++ saver | not run anywhere: needs the `.sis` | no |

Rules for every screen: 360x640, tap targets of 44 px or more, single-line labels elide, all text Dutch, no horizontal
scrolling except the year, folder and child chips.

What the harness cannot see: Belle's fonts and theme, Qt 4.7's `StyledText`, the on-screen keyboard, speed and memory.
