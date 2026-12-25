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
| Attachment download | saving, picture shown in the app | with a Python stand-in (`school`, `write`); the C++ saver needs the `.sis` | no |
| Week view | all seven days in one list | yes (`school`) | no |
| Opdrachten, Verzuim | list, statuses, feedback; absence line on Vandaag | yes (`school`) | no |
| Studiewijzers | list, parts, a part's text, links and file | yes (`school`) | no |
| Activiteiten | list, parts, confirm, sign up and off | yes (`school`) | no |
| Writing | reply, new message, recipient search, confirm, shows in Verzonden | yes (`write`); "niet zeker of verstuurd" has relay tests only | no |

Rules for every screen: 360x640, tap targets of 44 px or more, single-line labels elide, all text Dutch, no horizontal
scrolling except the year, folder and child chips.

What the harness cannot see: Belle's fonts and theme, Qt 4.7's `StyledText`, the on-screen keyboard, speed and memory.
