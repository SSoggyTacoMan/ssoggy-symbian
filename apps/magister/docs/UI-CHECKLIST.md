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
| Parent with two children | child switcher | yes (`parent`) | no |
| Attachment download | saving, picture shown in the app | yes: Python stand-in in `school`/`write`; the C++ saver itself in `tools/qt4` | no |
| Week view | all seven days in one list | yes (`school`) | no |
| Opdrachten, Verzuim | list, statuses, feedback; absence line on Vandaag | yes (`school`) | no |
| Studiewijzers | list, parts, a part's text, links and file | yes (`school`) | no |
| Activiteiten | list, parts, confirm, sign up and off | yes (`school`) | no |
| Writing | reply, new message, recipient search, confirm, shows in Verzonden | yes (`write`); "niet zeker of verstuurd" has relay tests only | no |

Rules for every screen: 360x640, tap targets of 44 px or more, single-line labels elide, all text Dutch, no horizontal
scrolling except the year, folder and child chips.

## Qt 4

`sh tools/qt4/run.sh` drives pairing, Vandaag, Rooster and week, a subject, the inbox, a message with a picture, a reply,
opdrachten, a studiewijzer part, sign-up and Meer in QtQuick 1.1 (Qt 4.8), and tests the C++ attachment saver against a
small server (whole files, no overwriting, 401, 413, cut and stalled connections, nothing half-written). Screenshots: `dist/qt4/`.

What neither can see: Belle's fonts and theme, its own Qt Quick components, Qt 4.7.4 itself, the on-screen keyboard,
speed and memory.
