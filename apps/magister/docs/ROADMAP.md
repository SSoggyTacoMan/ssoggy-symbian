# Roadmap

[x] done · [~] built, but not checked where it counts · [ ] not started. Task numbers are those of the plan
(`~/Symbian/SYMMAGISTER-PLAN.md`, §10).

CI (first run 2026-12-26, branch `symmagister/devin`): `magister / tests` and `magister / UI tests` pass, including the
Qt 4.8 run of the app. The newest package is 0.1.4 (`b76b73f0`: the new look, the public relay). No package has been
installed on a phone.

## Phase A: live facts and fixtures

- [ ] A1-A4 Sign in, call the API, refresh and hit the rate limit with a **real account**. Needs the owner: [VERIFY-LIVE.md](VERIFY-LIVE.md)
- [x] A5 Fake Magister, synthetic fixtures, [PROTOCOL.md](PROTOCOL.md)
- [x] A6 License (GPL-3.0-only, the plan's choice), CLAUDE.md, README, branch

## Phase B: relay

- [x] B1 Skeleton, configuration, SQLite, `/health`, demo school
- [~] B2 Sign-in and token refresh: tested against the fake Magister only
- [x] B3 Pairing, operator page
- [~] B4 Timetable, grades, messages, attachments, events, cache, rate limit: tested against the fake Magister only
- [x] B5 Redaction, sanitiser corpus, caps, file modes, systemd unit
- [ ] Gate B: `/grades` returns real grades after a browser-only login. Needs the owner

## Phase C: phone app

- [~] C1 Skeleton, QML guard, node tests, `magister-build-sis.yml`: compile-checked in CI (0.1.4); never installed
- [x] C2 `api.js`, `cache.js`, `format.js`, `strings.js`, their node tests green in CI
- [~] C3 Setup page against `--demo`: rendered in the harness
- [~] C4 Vandaag and Rooster: rendered in the harness
- [~] C5 Cijfers and the calculator: rendered in the harness
- [~] C6 Berichten: rendered in the harness; the attachment saver (C++) is tested with desktop Qt 4.8
- [~] C7 Offline, errors, unpairing: rendered in the harness. Fixed in 0.1.2:
  - Qt 4 hid the relay's error texts, every error looked like a relay that is away ([PROTOCOL.md](PROTOCOL.md), "Errors on Qt 4")
  - a late answer could land on another child, folder or year, and in its cache
  - a school that switches grades or messages off gave a permanent "offline" banner on Vandaag
  - the five tabs had no width in Belle's toolbar, so they couldn't be tapped (found with Nokia's own `ToolBarLayout.qml`)
  - "Meer laden" and any news threw the reader back to the top of a list; news also dropped the pages loaded so far
  - "Nu" and "Vandaag" stayed at the moment of the last answer, also with saved data from yesterday
  - no way to close the app or to leave the setup page; the long-poll went on in the background
  - pictures too large for the heap were opened in the app
- [~] New look (in 0.1.4): one set of colours and sizes in `Theme.qml`, text large enough for the N8's
  screen, a card for the lesson that is going on, the day as one block, a chart per subject, icons, a light theme, and
  a page per lesson with all of its homework. Rendered in the harness and in Qt 4.8. Found on the way: in Qt 4 a line
  with `maximumLineCount` is never cut off, so long texts ran out of their card
- [x] C8 Harness screenshots, HARDWARE.md, UI-CHECKLIST.md, PERFORMANCE.md
- [ ] C9 On the N8. Needs the owner

## Phase D

- [~] Relay: study guides (with their parts and files), assignments, activities with sign-up, absences, contacts,
  sending and answering messages. Tested against the demo school and the fake Magister only
- [~] Phone screens for those, absence line on Vandaag, week view, child switcher, news banner, downloaded pictures shown
  in the app: rendered in the harness
- [ ] Home-screen widget (a separate native Symbian task; needs the SDK and the N8)
- [ ] On-device tuning. Needs the owner's N8

## The public relay and Symstore (decided by the owner, 2026-12-26)

- [~] An account per phone, no address or code to type, sign-in on a computer with a code from the phone, everything
  encrypted with a key from the phone: tested against the fake Magister, rendered in the harness and in Qt 4.8
- [x] Running on a1 since 2026-12-26 ([deploy/README.md](../relay/deploy/README.md)); `smoke.py` passes against it
- [ ] The first real login on it. Needs the owner
- [x] Everything for the Symstore entry that needs no account or phone: the catalog entry, the licence files in the build,
  texts, privacy, questions ([store/README.md](../store/README.md)); `test_listing.py` keeps them true
- [ ] The app in Symstore, after that login and a try on the N8

## Quality pass (2026-12-26, in the first package after 0.1.4)

Read through relay and app, and fed the relay odd answers and requests (`test_robust.py`). Fixed:

- Relay, what a real school could trigger: the date .NET uses for "never" (`9999-12-31T23:59:59Z`) broke a whole list; an
  answer in a shape nobody foresaw gave an error instead of the saved answer
- Relay, signing in: a second click on "Inloggen afronden" used the code twice and said it had failed; closing the tab
  could lose the login
- Relay, signing in: the page said to copy the address bar, but Chrome leaves the login page's own address there. It now
  explains the Console (F12), and takes the whole line from it
- Relay, open to everybody: made-up phones could keep it full for a day; every search was kept; a full disk left an account
  half closed; odd requests gave a 500
- Relay, privacy: with Sentry on, a report could name the school, a pupil's number or text from an exception. The log now
  has the place of an error, not its text
- App: "Bijgewerkt." after a refresh that failed; a typed message was gone after Back; "vandaag" and "bijgewerkt om" stayed
  a day behind; a needed grade was rounded down; 5,46 was shown as 5,5 in red; a day ill filled Vandaag with eight lines;
  "Opnieuw proberen" showed nothing for 15 s; a search that is too short said nothing; "Andere relay" could replace a
  working account; attachments without an E: drive; Meer showed 0.1.0 for every package
- Readable for more people: all text has a contrast of 4.5 or more in both themes (`api.test.js`), and the relay's page
  tells a screen reader about errors

## Open decisions for the owner

- License: GPL-3.0-only is in place; nothing copied so far forces it.
- Tokens at rest: the relay refuses to listen on the network without `SYMMAGISTER_SECRET_KEY`, unless
  `SYMMAGISTER_ALLOW_PLAINTEXT=1`. Fine as a default?
- The operator page always asks for the relay key (the plan made it optional). Without one, anybody on the Wi-Fi could pair
  a phone and read the grades.
- A deploy workflow for the public relay, like Sympress has. It needs a Better Stack API token on a1.
