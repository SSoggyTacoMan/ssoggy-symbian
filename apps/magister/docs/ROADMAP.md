# Roadmap

[x] done · [~] built, but not checked where it counts · [ ] not started. Task numbers are those of the plan
(`~/Symbian/SYMMAGISTER-PLAN.md`, §10).

CI (first run 2026-12-26, branch `symmagister/devin`): `magister / tests` and `magister / UI tests` pass, including the
Qt 4.8 run of the app. `magister / Build .sis` has not run.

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

- [~] C1 Skeleton, QML guard, node tests, `magister-build-sis.yml`: written; the C++ compiles with desktop Qt 4.8, the
  `.sis` has never been built
- [x] C2 `api.js`, `cache.js`, `format.js`, `strings.js`, their node tests green in CI
- [~] C3 Setup page against `--demo`: rendered in the harness
- [~] C4 Vandaag and Rooster: rendered in the harness
- [~] C5 Cijfers and the calculator: rendered in the harness
- [~] C6 Berichten: rendered in the harness; the attachment saver (C++) is tested with desktop Qt 4.8
- [~] C7 Offline, errors, unpairing: rendered in the harness
- [x] C8 Harness screenshots, HARDWARE.md, UI-CHECKLIST.md, PERFORMANCE.md
- [ ] C9 On the N8. Needs the owner

## Phase D

- [~] Relay: study guides (with their parts and files), assignments, activities with sign-up, absences, contacts,
  sending and answering messages. Tested against the demo school and the fake Magister only
- [~] Phone screens for those, absence line on Vandaag, week view, child switcher, news banner, downloaded pictures shown
  in the app: rendered in the harness
- [ ] Home-screen widget (a separate native Symbian task; needs the SDK and the N8)
- [ ] On-device tuning. Needs the owner's N8

## Open decisions for the owner

- License: GPL-3.0-only is in place; nothing copied so far forces it.
- Tokens at rest: the relay refuses to listen on the network without `SYMMAGISTER_SECRET_KEY`, unless
  `SYMMAGISTER_ALLOW_PLAINTEXT=1`. Fine as a default?
- The operator page always asks for the relay key (the plan made it optional). Without one, anybody on the Wi-Fi could pair
  a phone and read the grades.
- Where the relay will run (a Pi at home, a1), and with that a deploy workflow and HTTPS.
- Running `magister-build-sis.yml` (a Windows runner costs minutes; it also runs on a push to `main`).
- Symstore entry, once the app has been verified on an N8.
