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
| Meer | account, theme, animations, uncouple button | yes (`main`, `look`; the confirm dialog and uncoupling in `setup`) | no |
| Light theme | the five tabs and a message | yes (`look`) | no |
| A lesson | time, room, teacher, all of the homework | yes (`look`) | no |
| Offline | stale banner with cached data and its day, a failed refresh says so | yes (`offline`, `background`) | no |
| Public relay | first start without a choice, code, signed in, own relay and back, uncoupled, account removed | yes (`open`) | no |
| Contrast | text on everything it is drawn on, both themes, 4.5 or more | yes (`phone/tests/api.test.js`) | no |
| Login ran out / phone removed | banner; back to setup, cache gone | yes (`auth`; `needs_login` is injected into the app) | no |
| Parent with two children | child switcher; late answers and an absent relay never show the other child's data | yes (`parent`) | no |
| School switched things off | no tab, no lines on Vandaag, no "offline" banner; also when it happens while the app is open | yes (`rights`) | no |
| Long lists | 60 messages in three pages, news in between keeps the pages and the place; a message longer than the limit | yes (`paging`) | no |
| News | one banner for what arrives together, Vandaag follows | yes (`background`, with the relay's "Nieuws maken") | no |
| In the background, and a day later | "Nu" and "Vandaag" follow the clock without asking the relay; polling stops, starts again in front; setup can be left while paired | yes (`background`; being in front is injected) | no |
| Attachment download | saving, picture shown in the app | yes: Python stand-in in `school`/`write`; the C++ saver itself in `tools/qt4` | no |
| Week view | all seven days in one list | yes (`school`) | no |
| Opdrachten, Verzuim | list, statuses, feedback; absence line on Vandaag | yes (`school`) | no |
| Studiewijzers | list, parts, a part's text, links and file | yes (`school`) | no |
| Activiteiten | list, parts, confirm, sign up and off | yes (`school`) | no |
| Writing | reply, new message, recipient search, confirm, shows in Verzonden, back asks first | yes (`write`; "niet zeker of verstuurd" in `unsure`) | no |

Rules for every screen: 360x640, tap targets of 44 px or more, single-line labels elide, all text Dutch, no horizontal
scrolling except the year, folder and child chips.

## Qt 4

`sh tools/qt4/run.sh` drives a wrong and a right pairing code, an error answer, Vandaag, Rooster and week, a subject, the inbox, a message with a picture, a reply,
opdrachten, a studiewijzer part, sign-up and Meer in QtQuick 1.1 (Qt 4.8), and tests the C++ attachment saver against a
small server (whole files, no overwriting, 401, 413, cut and stalled connections, nothing half-written, which
pictures the app shows itself). Screenshots: `dist/qt4/`.

What neither can see: Belle's fonts and theme, its own Qt Quick components, Qt 4.7.4 itself, the on-screen keyboard,
speed and memory.
