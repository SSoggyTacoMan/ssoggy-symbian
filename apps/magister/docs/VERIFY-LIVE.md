# What needs a check against the real Magister

Magister's API is undocumented. **Nobody has run this relay against a real account yet.** Every raw shape comes from
reading [Discipulus](https://github.com/DiscipulusApp/Discipulus) at commit `c75ac5e` (2026-12-16) for facts: addresses,
parameters and key names. The fake Magister in [`relay/tests/fixtures/fake_magister.py`](../relay/tests/fixtures/fake_magister.py)
pins what the relay *sends*; what it *receives* there is our own synthetic data in those shapes.

Status words: **from source** = read in Discipulus, not tried · **guess** = our own reading, no source ·
**pass / fail (date)** = tried with a real account.

Rules for the live run: put no token, code, password, name, grade or message in this file, in git or in a chat. Write down
shapes ("`Einde` is UTC with 7 decimals"), never values.

## The run (owner, on the Mac)

```sh
cd apps/magister/relay
export SYMMAGISTER_SECRET_KEY=$(openssl rand -hex 24) SYMMAGISTER_RELAY_KEY=$(openssl rand -hex 12)
export SYMMAGISTER_DATA_DIR=$(mktemp -d)          # thrown away afterwards
.venv/bin/python -m symmagister_relay --local
```

1. Open `http://127.0.0.1:8787/`, unlock with `echo $SYMMAGISTER_RELAY_KEY`, start a login **with** your school. Note L1-L4.
2. "Account verwijderen", then log in again **without** a school. Note L2.
3. In a second terminal, look at the API as the phone would:

   ```sh
   B=http://127.0.0.1:8787
   CODE=$(curl -s -X POST -H "X-Relay-Key: $SYMMAGISTER_RELAY_KEY" $B/pair/new | python3 -c 'import sys,json;print(json.load(sys.stdin)["code"])')
   TOKEN=$(curl -s -H 'Content-Type: application/json' -d "{\"code\":\"$CODE\",\"name\":\"curl\"}" $B/api/v1/pair | python3 -c 'import sys,json;print(json.load(sys.stdin)["device_token"])')
   get() { curl -s -H "Authorization: Bearer $TOKEN" "$B/api/v1/$1" | python3 -m json.tool; }
   get session; get schedule; get grades; get messages
   ```

   Compare each with Magister's own site. Note the rows below. `upstream_changed` in an answer names a wrong guess; the
   relay's log says on which address.
4. Leave it running for over an hour with a `get messages` now and then: R1-R3.
5. "Account verwijderen", stop the relay, delete `$SYMMAGISTER_DATA_DIR`.

On the public relay the same goes with the app itself, or without a phone: `POST /api/v1/register`, `POST /api/v1/link`, and
the code on <https://symmagister.ssoggy.com>. Do the run above first: its log is on your own screen.

## Signing in

| # | What | Where | Status | If it's wrong |
|---|---|---|---|---|
| L1 | The authorize address with `client_id=M6LOAPP`, `response_type=code id_token`, PKCE S256 works in a normal browser | `auth.authorize_url` | from source | No login at all |
| L2 | `acr_values=tenant:<school>.magister.net` + `prompt=select_account` picks the school; without it you can still choose one. `login_hint` fills in the name (Discipulus only sends it together with a school) | `auth.authorize_url` | from source | Drop the parameter that hurts |
| L3 | The browser is sent to `m6loapp://oauth2redirect/#code=…&state=…` and **the address can be copied from the Console**: Chrome and Edge write `Failed to launch 'm6loapp://…'`, Firefox `Prevented navigation to “m6loapp://…”`. The address bar of Chrome keeps the login page's own address (tried with a redirect of our own) | `auth.parse_paste`, `pages._login` | from other projects that sign in this way; not tried with Magister | The page needs other instructions: the Network tab is on it as the second way |
| L4 | The code matches `[A-Za-z0-9._~-]{16,512}` | `auth.CODE` | guess | "Hier staat geen inlogcode in" on a good paste |
| L5 | `/connect/token` answers `access_token, refresh_token, expires_in` | `auth._token` | from source | |
| L6 | `host-meta.json?rel=magister-api`: `links[0].href` is the school. **The plan says `https://<school>.magister.net/`, but Discipulus appends paths directly to it, which suggests it ends in `/api`.** The relay takes only the host, so both work | `magister.Http.api_base` | from source (contradictory) | |
| L7 | A wrong school: what does Magister's page say? | `pages._login` | open | Mention it on the page |

## Tokens

| # | What | Where | Status | If it's wrong |
|---|---|---|---|---|
| R1 | A refresh gives a new refresh token (the relay handles both) | `auth._refresh` | open | |
| R5 | Uncoupling a phone or "Account verwijderen" only forgets the tokens here. Does Magister have an address to end the session there (OpenID's `revocation_endpoint`)? | | open | The session at Magister lives until it runs out |
| R2 | How long a refresh token lives; what a password change does | | open | More frequent logins; say so in the README |
| R3 | An early-expired token gives an error with the text `SecurityToken Expired` (the relay also refreshes on any 401) | `magister._call` | from source | |
| R4 | Two refreshes at once void each other (the relay never does that) | `auth.refresh` | open | |

## Data

| # | What | Where | Status | If it's wrong |
|---|---|---|---|---|
| D1 | `account?noCache=0`: `Persoon.{Id,Roepnaam,Tussenvoegsel,Achternaam}`, `Groep[].Privileges[].{Naam,AccessType[]}` | `normalize.account` | from source | |
| D2 | Tabs depend on `Afspraken`; `Cijfers` + `Aanmeldingen`; `Berichten` (`Update` to mark read) | `service.CAPABILITIES` | from source | A tab is missing or gives 403 |
| D3 | `personen/{id}/afspraken?van&tot`: `Items[]` with `Start`, **`Einde`** (the plan says `Eind`; that is only on absences), `LesuurVan`, `LesuurTotMet`, `Vakken[].Naam`, `Docenten[].Naam`, `Lokatie`, `Lokalen[].Naam`, `Inhoud`, `Opmerking`, `Afgerond` | `normalize._appointment` | from source | |
| D4 | `tot` is inclusive; an item that began before `van` but is still going is included | `service._week` | guess | Sundays or long trips are missing |
| D5 | `InfoType`: 1 homework, 2 proefwerk, 3 tentamen, 4 SO, 5 MO, 6 info, 7 note | `normalize.TESTS` | from source | |
| D6 | `Status`: 4, 5 cancelled; 3, 9, 10 changed/moved. `Type` 13 = lesson | `normalize.CANCELLED` | from source | |
| D7 | Times are UTC with `Z`; without a zone they are Dutch | `normalize.when` | guess | Everything is an hour or two off |
| D8 | `leerlingen/{id}/aanmeldingen?begin=2013-01-01&einde=<next year>-01-01`: `items[]` with `id, begin, einde, groep.code, isHoofdAanmelding`. Discipulus sends *this* year's January 1st | `service._years` | from source, `einde` changed | The current year is missing |
| D9 | `cijferoverzichtvooraanmelding` with the year's end as `peildatum`: `Items[]` with `CijferId, CijferStr, TeltMee, IsVoldoende, Inhalen, Vrijstelling, Docent, Vak, CijferPeriode, CijferKolom` | `normalize.grade_list` | from source | |
| D10 | `KolomSoort` 1 = a grade, 2 = an average | `normalize.GRADE_COLUMN` | from source | Averages show up as grades |
| D11 | Is `Weging` in the overview? If so, nothing needs fetching in the background | `service._fill_columns` | open | Slower weights than needed |
| D12 | `extracijferkolominfo/{kolom}`: `Weging, WerkInformatieOmschrijving, KolomOmschrijving, InvoerDatum, WerkinformatieDatumIngevoerd` | `normalize.column` | from source | |
| D13 | Is there a field for the kind of grade (toets, opdracht, …)? | | open | Left out of the protocol until known |
| D14 | `berichten/mappen/alle`: `items[]` with `id, naam, aantalOngelezen, links.berichten.href` (`/api/…`); the inbox is folder 1 | `normalize.folders` | from source | |
| D15 | The folder's link takes `top`, `skip`, `trefwoorden`. Discipulus turns spaces into `+` itself; the relay lets the URL encoder do it | `service.messages` | from source | Searching for two words finds nothing |
| D16 | Does the list contain `inhoud`? Then previews are there at once | `normalize.messages` | open | Previews appear after opening |
| D17 | `links.self.href` of a message, or else `berichten/berichten/{id}`: `inhoud, ontvangers[].weergavenaam, kopieOntvangers, links.bijlagen.href`. Reading it doesn't mark it read | `service._message` | from source / fallback is a guess | |
| D18 | `PATCH berichten/berichten` with `/IsGelezen` | `service.mark_read` | from source | Stays unread |
| D19 | Attachment: `links.download.href` + `?redirect_type=body` → `{location}`, an HTTPS address that needs no token and doesn't redirect | `magister.download` | from source / the last part is a guess | Downloads fail with `upstream_unavailable` |
| D20 | A parent (`Kinderen` right): `personen/{id}/kinderen?openData=''`, then the child's id in the schedule and grade addresses | `magister.load_profile` | from source | |

## Limits

| # | What | Where | Status | If it's wrong |
|---|---|---|---|---|
| G1 | `429` with `{"secondsLeft": N}` | `magister._seconds_left` | from source | The relay waits 30 s instead |
| G2 | The real limit, and whether it is per user or per address. The relay uses 20 at once, 10 a minute after that | `magister.Governor` | guess | Set `burst` / `per_minute` |
| G3 | 403 with `Fouttype: OngeldigeSessieStatus` = the school closed Magister for the holidays | `errors.not_allowed` | from source | The message is a bit off |

## Phase D: assignments, study guides, activities, absences, writing

Lines marked **writes** change something real at school: try them only with something harmless (a message to yourself or
a mentor who knows, an activity you can sign off again).

| # | What | Where | Status | If it's wrong |
|---|---|---|---|---|
| P1 | `personen/{id}/opdrachten?startdatum&einddatum`: `Items[]` with `Titel, Vak, InleverenVoor, IngeleverdOp, BeoordeeldOp, Omschrijving, Beoordeling, Docenten, Afgesloten, MagInleveren` | `normalize.assignment` | from source | |
| P2 | Which date do `startdatum`/`einddatum` filter on? The relay takes it to be the due date | `service.assignments` | guess | Assignments are missing: widen the window |
| P3 | `leerlingen/{id}/studiewijzers` and `/projecten?peildatum`: `Items[]` with `Titel, Van, TotEnMet, IsZichtbaar, Links[Self]`; the guide has `Onderdelen.Items[]` | `normalize.study_item` | from source | |
| P4 | A part's `Self` link + `?gebruikMappenStructuur=true`: `Omschrijving, Bronnen[]` | `normalize.section_detail` | from source | |
| P5 | `Bronnen[]`: `BronSoort` 0 folder, 1 file, 3 link; `Links[]` with `download`/`Contents`/`Self`; the file comes via `?redirect_type=body` as for messages. Folders are left out | `normalize.section_detail` | from source | Files missing or downloads fail |
| P6 | `personen/{id}/activiteiten`, then `{Self}/onderdelen`: the fields in `normalize.activities` | `normalize.activities` | from source | |
| P7 | **writes** Sign up: `POST` the `Subscriptions` link with `{persoonId, activiteitId, onderdeelId}`; sign off: `DELETE` it | `service.activity_signup` | from source | The answer is an error and nothing changes |
| P8 | `personen/{id}/absenties?van&tot`: `Items[]` with `Start, Eind, Lesuur, Geoorloofd, Verantwoordingtype` (1 absent, 2 late, 3 sick, 4 sent out, 6 exempt, 7 books, 8 homework) | `normalize.absence` | from source | |
| P9 | The absences tab needs the `Absenties` right | `service.CAPABILITIES` | guess | No tab, or a 403 |
| P10 | Writing needs `Berichten` with `Create` | `service._require_compose` | guess | No "Nieuw bericht" button although Magister allows it |
| P11 | `contacten/personen?q&top&type=alle`: `items[]` with `id, roepnaam, voorletters, tussenvoegsel, achternaam, code, klas` | `normalize.contacts` | from source | |
| P12 | **writes** Send: `POST berichten/berichten` with `ontvangers[{id, type:"persoon"}], onderwerp, inhoud (HTML), verzendOptie, bijlagen[]`. Discipulus also sends the names along; the relay sends only id and type | `service.send_message` | from source, shortened | 400: add the names from the contact |
| P13 | **writes** Answer: the same with `verzendOptie:"beantwoord"`, `gerelateerdBerichtId`, and the sender's `afzender.id` as the recipient | `service.send_message` | from source | The answer goes to the wrong person: check in "Verzonden items" before trusting it |
