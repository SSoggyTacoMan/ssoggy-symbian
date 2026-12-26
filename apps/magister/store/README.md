# Symmagister in Symstore

**Not listed yet.** Everything here is ready; two checks by the owner come first, because the store offers an app to
everybody:

1. A login with a real Magister account on the public relay ([VERIFY-LIVE.md](../docs/VERIFY-LIVE.md)).
2. The app started, signed in and read on an N8 ([HARDWARE.md](../docs/HARDWARE.md), at least H1-H7 and H30).

## Listing it

One pull request:

1. Add [`catalog-entry.json`](catalog-entry.json) at the end of `apps` in `apps/store/catalog/apps.json`.
2. Add `- "magister / Build .sis"` to the `workflow_run` list in `.github/workflows/store-release.yml`.
3. Add `apps/magister/phone/Symmagister.pro` where `Symao3.pro` stands in `.github/workflows/store-tests.yml` (twice) and in
   `apps/store/tools/test_store_tools.py`.
4. Run `python3 -m unittest discover -s apps/store/tools`.
5. Name the app in `README.md` (Releases, CI) and `apps/store/README.md`.

The next `magister / Build .sis` on `main` then puts it in a `store/build-N` release. The licence files travel along
(GPL-3.0). `relay/tests/test_listing.py` keeps the entry and the texts below in line with the app.

**What people see as news** are the subjects of the commits that touch `apps/magister/phone`. Pull requests are squashed, so
write a title a user understands.

## Texts

For the release page, a forum post or a later field in the catalog. Symstore itself only shows name, version and news.

### Nederlands

**Kort:** Je rooster, cijfers en berichten uit Magister, op je Nokia.

Symmagister laat Magister zien op een telefoon met Symbian Belle, zoals de Nokia N8.

- Vandaag in één oogopslag: de les van nu, het lokaal en hoe lang nog
- Rooster per dag en per week, met huiswerk, toetsen, wijzigingen en pauzes
- Cijfers met een grafiek per vak en een rekenhulp: wat moet ik halen voor een 6?
- Berichten lezen, zoeken, beantwoorden en schrijven, met bijlagen
- Opdrachten, studiewijzers, activiteiten en verzuim
- Ouders kiezen tussen hun kinderen
- Zonder verbinding zie je wat er het laatst was opgehaald
- Licht en donker thema

**Inloggen** doe je één keer, op een computer met Chrome, Edge of Firefox: de app toont een code, die typ je in op
symmagister.ssoggy.com. Daar staat stap voor stap hoe het verder gaat. Reken op een paar minuten. De inlogpagina van Magister
werkt niet op deze telefoons.

**Niet mogelijk:** opdrachten inleveren, berichten doorsturen, bijlagen meesturen, en meldingen als de app dicht is.

### English

**Short:** Your timetable, grades and messages from Magister, on your Nokia.

Symmagister shows Magister, the Dutch school portal, on a phone with Symbian Belle such as the Nokia N8: today at a glance,
the timetable, grades with a calculator, messages, assignments, study guides, activities and absences. The app is in Dutch.
You sign in once, on a computer, with a code from the phone. It can't hand in assignments, forward messages, send
attachments, or notify you while it is closed.

## Privacy, in words anybody can check

- Je wachtwoord vul je alleen in bij Magister zelf. De app en de relay zien het niet.
- De app praat met een relay, een klein programma op een server van de maker. Die vraagt je gegevens bij Magister op.
- Op die server staan je gegevens versleuteld, met een sleutel die op je telefoon staat. Terwijl je de app gebruikt, en tot
  20 minuten daarna, staan ze leesbaar in het geheugen van de server. Wie de server beheert, zou er dan bij kunnen.
- Ontkoppel je de telefoon, dan wordt alles gewist. Na 90 dagen niet gebruiken ook.
- Er zijn geen advertenties en er wordt niets bijgehouden over wat je doet.
- Wil je dit niet, dan kun je een relay op je eigen computer gebruiken ("Eigen relay gebruiken").
- Hobbyproject, niet verbonden aan Magister, Iddink, Sanoma of je school. De broncode is openbaar (GPL-3.0).

## Pictures

Not taken by hand: `relay/.venv/bin/python tools/uiharness/run.py --scenario all` draws them from the real QML with a made-up
pupil, in `dist/ui/`. Good ones, in this order: `main-01-today`, `main-02b-schedule-test-day`, `main-03b-subject`,
`main-04-messages`, `open-01-sign-in`, `look-05-light-today`. CI keeps them as the artifact `magister-ui-screenshots`. They
come from a desktop, so call them that until somebody photographs an N8.

## Questions people will ask

| | |
|---|---|
| "Deze code klopt niet of is verlopen" | A code works once, for 15 minutes. The app shows a new one by itself: type what is on the phone now |
| The page seems stuck after signing in | That is right: Magister wants to open its own app. The line to copy is in the browser's Console (F12); the page explains it |
| "Deze relay zit vol" | 100 phones is the limit. Unused ones make room after an hour, inactive ones after 90 days |
| "Opnieuw inloggen" | Magister ended the login. Tap the banner; the phone shows a new code |
| It says the certificate is wrong | Check the phone's date first |
| Something is missing or wrong | An issue on GitHub, with the version from Meer. No names, grades, codes or `m6loapp://` addresses |
