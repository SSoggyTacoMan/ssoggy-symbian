# Phone ⇄ relay protocol (v1)

Plain HTTP/1.1 + JSON on the home network, made for Qt 4.7's `XMLHttpRequest`. The source of truth is
[`relay/symmagister_relay/web.py`](../relay/symmagister_relay/web.py) (routes) and
[`normalize.py`](../relay/symmagister_relay/normalize.py) (field by field). `tests/test_protocol_doc.py` fails when a route
is missing here, and checks the examples below against the demo's real output.

## Conventions

- **Auth:** `Authorization: Bearer <device_token>` on everything under `/api/v1` except `/health`, `/pair` and
  `/register`. No or an
  unknown token → `401 unpaired`: the phone wipes its token and cache and shows Setup.
- **Errors:** `{"error": {"code", "message", "retry_after"?}}`. `message` is Dutch and can be shown as it is; decide on
  `code`. `retry_after` (seconds) is also in the `Retry-After` header.
- **Ids are strings.** A `qreal` is 32 bits on the N8's ARM and can't hold them.
- **Times** are ISO 8601 with Amsterdam's offset (`2026-12-17T08:30:00+01:00`); dates are `YYYY-MM-DD`.
- **JSON is ASCII-only** (`\uXXXX`). Characters above U+FFFF never occur: emoji arrive as `:four leaf clover:`.
- **HTML never leaves the relay raw.** `body_markup` can only contain `<b> <i> <u> <br> <a href>` (the N8 draws only a subset: see `Format.styled`), balanced, with
  `http(s)`/`mailto` links. Every other string is plain text: show it as `Text.PlainText`.
- **Old answers:** lists carry `updated_at` and `stale`. `stale: true` means Magister could not be asked just now (busy,
  down, or a new login is needed) and this is the last good answer: show "offline — bijgewerkt om HH:MM".
- **Timeouts:** the phone gives up after 15 s; the relay answers within 12 s, from its cache if it must. `/events` is held
  for 25 s; the phone's watchdog is 32 s.
- Unknown fields may be added. Ignore what you don't know.

### Error codes

**Errors on Qt 4.** Its `XMLHttpRequest` reports status 0 and no text for 400, 409, 413, 429 and every 5xx, and no text for
401, 403, 404 and 405 (measured on 4.8). So the phone sends `X-Status-In-Body: 1` with every request, and gets each error as
HTTP 200 with the status added: `{"status": 409, "error": {"code": "no_account", "message": "…"}}`. Without that header the
status is the HTTP one.

| Status | `code` | Meaning for the phone |
|---|---|---|
| 400 | `bad_request`, `bad_json` | A bug in the caller |
| 401 | `unpaired` | Pair again |
| 403 | `code_invalid`, `code_expired` | Pairing code wrong / used, old, or guessed at 5 times |
| 403 | `not_allowed` | The school switched this off (or it is closed for the holidays) |
| 404 | `not_found` | Gone from Magister, or no such route |
| 405 | `bad_method` | |
| 409 | `no_account` | Nobody is signed in on the relay yet |
| 409 | `needs_login` | The login ran out and nothing is cached. With a cached answer you get that, `stale` |
| 409 | `send_unsure` | The message may or may not have been sent. Send it again only after looking in "Verzonden items", with a new `nonce` |
| 409 | `signup_closed`, `signup_required` | Signing up isn't possible now / you have to stay signed up |
| 413 | `too_big` | Attachment over 15 MB |
| 429 | `too_many_tries`, `slow_down`, `busy` | Wait `retry_after` seconds |
| 500 | `internal` | A bug in the relay; its log has it |
| 502 | `upstream_unavailable`, `upstream_refused`, `upstream_changed` | Magister is down / refuses / answers something new |
| 503 | `rate_limited` | Magister asked for a pause and nothing is cached |
| 504 | `upstream_timeout` | Magister was too slow; asking again soon usually works |

## Endpoints for the phone

| Method | Path | Returns / does |
|---|---|---|
| GET | `/api/v1/health` | `{ok, app, version, demo, open}`. No auth |
| POST | `/api/v1/pair` | `{code, name}` → `{device_token, relay_name}`. No auth. The code has 6 digits, works once, for 5 minutes. The token is shown only here |
| POST | `/api/v1/register` | Public relay only. `{name}` → `{device_token}`. No auth and no code: the phone gets its own account. Refused with `too_many_accounts` (429, per address per day) or `relay_full` (403) |
| POST | `/api/v1/link` | Public relay only. `{}` → `{code, url, expires_in}`: the code to type at `url` on a computer, to sign in to Magister for this phone. Works once, for 15 minutes; asking again gives the same one while it has time left |
| POST | `/api/v1/unpair` | Forget this phone → `{unpaired: true}`. On the public relay this removes the whole account |
| GET | `/api/v1/session` | Who is signed in and which tabs to show |
| GET | `/api/v1/schedule?from=&to=&child=` | Days with items and breaks. Default: today and the next 6 days; 31 at most |
| GET | `/api/v1/grades?year=&child=` | One school year: subjects with averages, and all grades, newest first |
| GET | `/api/v1/messages?folder=&q=&skip=&limit=&since=` | Folders and one page of a folder, newest first |
| GET | `/api/v1/messages/{id}` | One message with its body. Does **not** mark it read |
| POST | `/api/v1/messages/{id}/read` | Mark it read in Magister → `{read: true}` |
| GET | `/api/v1/messages/{id}/attachments/{file}` | The file itself, with a safe name in `Content-Disposition` and always a `Content-Length`: fewer bytes than that is a failed download |
| POST | `/api/v1/messages` | Send or answer a message → `{sent: true}` |
| GET | `/api/v1/contacts?q=` | Who can be written to (2 to 50 characters) |
| GET | `/api/v1/assignments?from=&to=&child=` | Hand-in assignments by due date. Default: two weeks back and two ahead |
| GET | `/api/v1/studiewijzers?child=` | Study guides and projects |
| GET | `/api/v1/studiewijzers/{id}` | One guide with its parts |
| GET | `/api/v1/studiewijzers/{id}/sections/{section}` | One part in full: text, links, files |
| GET | `/api/v1/studiewijzers/{id}/sections/{section}/attachments/{file}` | That file |
| GET | `/api/v1/activities?child=` | Activities to sign up for |
| GET | `/api/v1/activities/{id}` | One activity with its parts |
| POST | `/api/v1/activities/{id}/elements/{element}/subscribe` | Sign up → `{subscribed: true}` |
| POST | `/api/v1/activities/{id}/elements/{element}/unsubscribe` | Sign off → `{subscribed: false}` |
| GET | `/api/v1/absences?from=&to=&child=` | Absences and late arrivals, newest first. Default: the last two weeks |
| GET | `/api/v1/events?since=&timeout=` | Long-poll for news; `204` when there is none |
| POST | `/api/v1/refresh` | `{resources?}`: ask Magister now. Default `["schedule","grades","messages"]`; also `assignments`, `studies`, `activities`, `absences`. Once per 30 s per phone |

### `/api/v1/session`

```json
{
  "account": {"name": "Sam de Vries", "school": "demo", "state": "ok", "children": []},
  "capabilities": ["schedule", "grades", "messages", "assignments", "studies", "activities", "absences", "compose"],
  "demo": true,
  "open": false,
  "last_event_id": 0,
  "now": "2026-12-15T10:00:00+01:00"
}
```

- `account` is `null` until someone signs in on the relay page. `state` is `ok` or `needs_login`: show the banner
  "Opnieuw inloggen nodig op de relay" and keep working from what is cached.
- `capabilities` is what the school allows **and** this relay serves. Hide the other tabs. `compose` is not a tab: it
  says whether writing messages is allowed.
- `children` (`[{id, name}]`) is filled for a parent's account. Pass one as `child=`; without it the first one is used.
  Show a switcher only when there is more than one. Messages belong to the parent, so they take no `child`.

### `/api/v1/schedule`

```json
{
  "days": [
    {
      "date": "2026-12-15", "is_today": true, "known": true,
      "items": [
        {"id": "7399656", "kind": "test", "label": "Proefwerk", "title": "Wiskunde B", "subject": "Wiskunde B",
         "location": "C201", "teachers": ["J. Kuipers"], "start": "2026-12-15T13:30:00+01:00",
         "end": "2026-12-15T14:20:00+01:00", "all_day": false, "period_label": "6", "status": "normal", "done": false,
         "homework": null, "note": "Proefwerk H3: afgeleide functies\n\nRekenmachine toegestaan."}
      ],
      "breaks": [{"start": "2026-12-15T10:10:00+01:00", "end": "2026-12-15T10:30:00+01:00"}]
    }
  ],
  "now": "2026-12-15T10:00:00+01:00", "now_id": "7399652", "next_id": "7399653",
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

- `kind`: `lesson`, `test`, `homework` or `other`. `label` is Magister's word for it (`Proefwerk`, `Tentamen`,
  `Schriftelijke overhoring`, `Mondelinge overhoring`, `Huiswerk`, `Informatie`, `Notitie`) or `null`.
- `status`: `normal`, `changed` or `cancelled`. `period_label` is `"3"`, `"3-4"` for a merged block hour, or `null`.
- Homework text is in `homework`, any other text in `note` (plain text, `\n` for line breaks). `done` = ticked off.
- `title` is the subject, or the description when there is no subject.
- `breaks` are gaps of 15 minutes or more. All-day items come first and don't count for breaks; a trip of several days is
  on each of them.
- `known: false` = this day could not be fetched. Say so; don't show "geen lessen".
- `now_id` / `next_id`: the lesson going on, and the first one to come that isn't cancelled.

### `/api/v1/grades`

```json
{
  "years": [{"id": "9026", "label": "2026/2027 · 5v2"}, {"id": "9025", "label": "2025/2026 · 4v1"}],
  "selected_year": "9026",
  "subjects": [
    {"id": "3", "name": "Wiskunde B", "teacher": "J. Kuipers", "average_magister": "6,6", "average": 6.6,
     "average_unweighted": 6.2, "points": 46.2, "weight_sum": 7.0, "weights_complete": true,
     "grades": ["90263031", "90263021", "90263011"]}
  ],
  "grades": [
    {"id": "90263031", "subject_id": "3", "subject": "Wiskunde B", "value": "7.5", "number": 7.5, "sufficient": true,
     "weight": 3.0, "date": "2026-12-13", "test_date": "2026-12-09", "description": "Proefwerk H2", "counts": true,
     "exempt": false, "to_catch_up": false, "retake": false, "period": "P2"}
  ],
  "weights_pending": false,
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

- `value` is a string: a number with a point, or a letter grade (`V`, `6V`) as it is. `number` is set only for numbers.
  `value: null` with `to_catch_up: true` = a missed test.
- `average_magister` is Magister's own figure, in its own spelling. `average` is the relay's weighted one and is `null`
  until every counting number has a weight; `average_unweighted` is the plain mean. Only grades with `counts: true` and a
  `number` are in either.
- **Weights come later.** Magister's overview has none, and asking costs a request per grade, so the relay fetches them in
  the background within its rate limit (`weights_pending: true`, a few minutes the first time). A `grade.changed` event
  with `reason: "weights"` says when to fetch again.
- **"Wat heb ik nodig?"** is arithmetic on the phone. For a target average `t` and a next grade of weight `w`:
  `needed = (t * (weight_sum + w) - points) / w`; after a grade `x`: `(points + x * w) / (weight_sum + w)`.
- There is no grade *type* (toets, opdracht, …): no field for it is known yet.

### `/api/v1/messages`

```json
{
  "folders": [{"id": "1", "name": "Postvak IN", "unread": 3}],
  "folder": "1",
  "items": [
    {"id": "9012", "subject": "Museumdag donderdag", "from": "F. Yilmaz", "date": "2026-12-15T07:00:00+01:00",
     "unread": true, "priority": false, "has_attachments": true, "preview": ""}
  ],
  "more": false,
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

- Without `folder` you get the inbox. `limit` is 25 by default, 50 at most; `more` says whether to ask for the next `skip`.
- `q` searches (2 to 100 characters). `since=<id>` returns only what is newer than that message.
- `preview` is empty until the message was opened once, if Magister's list has no bodies.

### `/api/v1/messages/{id}`

```json
{
  "id": "9012", "subject": "Museumdag donderdag", "from": "F. Yilmaz", "date": "2026-12-15T07:00:00+01:00",
  "unread": true, "priority": false, "has_attachments": true, "to": ["Sam de Vries"], "cc": [],
  "body_markup": "Beste allemaal,<br><br>Donderdag gaan we naar het <b>stadsmuseum</b>. …",
  "links": [{"text": "de site van het museum", "url": "https://example.org/museum"}],
  "truncated": false,
  "attachments": [{"id": "8101", "name": "inpaklijst.txt", "size": 69, "mime": "text/plain"}],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

`truncated: true` = the body was longer than 20 000 characters. Remote images are left out.

### `/api/v1/events`

Start with `since=<last_event_id>` from `/session`, then use each answer's `last_id`. Without `since` it waits from now.

```json
{"events": [{"id": 7, "type": "message.new", "data": {"id": "9013", "subject": "Toets verplaatst", "from": "J. Kuipers"},
             "created_at": 1797325200}], "last_id": 7}
```

| `type` | `data` |
|---|---|
| `message.new` | `id, subject, from` (inbox, unread) |
| `grade.new`, `grade.changed` | `person, year, id, subject_id, subject, value`; or `person, year, reason: "weights"` |
| `schedule.changed` | `person, dates: [YYYY-MM-DD]`, from today on |
| `auth.expired` | nothing: fetch `/session` and show the banner |
| `account.changed` | nothing: someone signed in (again) or the account was removed. Fetch `/session`; drop what is cached if the name or school differs |

`{"events": [], "last_id": N, "reset": true}` = your place in the log is gone (another database, or you were away for more
than 500 events): fetch everything again and go on from `last_id`. `401` = this phone was removed.

The relay finds news when it fetches: every 10 minutes while a phone was seen in the last 30, and on any request that goes
to Magister. The first fetch of anything is never news.

### `/api/v1/messages` (POST)

```json
{"nonce": "3f9c2a1b7d5e4c60", "to": ["603"], "subject": "Vraag over opgave 27", "body": "Moet 27c ook?"}
```

- `nonce` (8 to 64 letters, digits or `-`) names this one message. Make it when the user opens the form, and keep it
  until the message is sent or the form is closed: asking again with it never sends a second one.
- `to` are ids from `/contacts`, 20 at most. `body` is plain text, 4000 characters at most; `subject` 200.
- To answer, send `reply_to: "<message id>"`. Then `to` and `subject` may be left out: the answer goes to the sender,
  as "RE: …".
- Ask the user before sending ("Versturen?"). On `send_unsure` tell them to look in "Verzonden items" first.
- At most 5 messages per 10 minutes per phone (`429 slow_down`).

### `/api/v1/contacts`

```json
{"items": [{"id": "603", "name": "Joris Kuipers", "info": "KUI"}]}
```

### `/api/v1/assignments`

```json
{
  "items": [
    {"id": "7104", "title": "Project webpagina", "subject": "Informatica", "due": "2026-12-03T10:00:00+01:00",
     "submitted_at": "2026-12-02T10:00:00+01:00", "graded_at": "2026-12-05T10:00:00+01:00",
     "description": "Bouw een webpagina met HTML en CSS.", "feedback": "Netjes gedaan.", "teachers": ["T. de Boer"],
     "status": "closed", "can_submit": false, "resubmit": false, "closed": true, "version": 1}
  ],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

`status`: `open` (not handed in; late when `due` is past), `submitted`, `graded` or `closed`. Handing in is not possible
from the phone.

### `/api/v1/studiewijzers`

```json
{
  "items": [
    {"id": "8301", "kind": "project", "title": "Project webpagina", "from": "2026-12-01T10:00:00+01:00",
     "to": "2027-01-05T10:00:00+01:00", "visible": true, "archived": false}
  ],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

`kind`: `studiewijzer` or `project`. Don't list what has `visible: false`.

### `/api/v1/studiewijzers/{id}`

```json
{
  "id": "8201", "kind": "studiewijzer", "title": "Geschiedenis H4", "from": "2026-12-05T10:00:00+01:00",
  "to": "2027-01-14T10:00:00+01:00", "visible": true, "archived": false,
  "sections": [
    {"id": "82012", "title": "Paragraaf 4.2", "from": "2026-12-20T10:00:00+01:00", "to": "2027-01-04T10:00:00+01:00",
     "visible": true, "color": 0, "order": 1, "body_markup": "Lees paragraaf 4.2 over de Gouden Eeuw.", "links": [],
     "truncated": false}
  ],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

The text here can be a short version; the part itself has all of it.

### `/api/v1/studiewijzers/{id}/sections/{section}`

```json
{
  "id": "82011", "title": "Paragraaf 4.1", "from": "2026-12-05T10:00:00+01:00", "to": "2026-12-20T10:00:00+01:00",
  "visible": true, "color": 3, "order": 2, "body_markup": "Lees paragraaf 4.1 en maak de opdrachten.",
  "links": [{"text": "Filmpje over de VOC", "url": "https://example.org/voc"}], "truncated": false,
  "attachments": [{"id": "8801", "name": "samenvatting.txt", "size": 56, "mime": "text/plain"}],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

### `/api/v1/activities`

```json
{
  "items": [
    {"id": "8402", "title": "Herkansingen periode 1", "description_markup": "Schrijf je in voor een herkansing.",
     "links": [], "truncated": false, "visible_from": "2026-11-15T10:00:00+01:00",
     "visible_to": "2027-01-04T10:00:00+01:00", "sign_up_from": "2026-11-25T10:00:00+01:00",
     "sign_up_to": "2026-12-05T10:00:00+01:00", "min_signups": 0, "max_signups": 30, "signups": 0, "open": false}
  ],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

### `/api/v1/activities/{id}`

```json
{
  "id": "8401", "title": "Schoolreis Berlijn", "description_markup": "Schrijf je in voor de reis.", "links": [],
  "truncated": false, "visible_from": "2026-11-15T10:00:00+01:00", "visible_to": "2027-02-13T10:00:00+01:00",
  "sign_up_from": "2026-12-10T10:00:00+01:00", "sign_up_to": "2026-12-25T10:00:00+01:00", "min_signups": 0,
  "max_signups": 60, "signups": 1, "open": true,
  "elements": [
    {"id": "8501", "title": "Bus 1", "description_markup": "Vertrek om 7 uur.", "links": [], "truncated": false,
     "start": "2026-12-10T10:00:00+01:00", "end": "2026-12-25T10:00:00+01:00", "min_participants": 1,
     "max_participants": 40, "places": 40, "subscribed": false, "required": false, "can_subscribe": true, "order": 1}
  ],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

Offer "Inschrijven" on a part with `can_subscribe` and not `subscribed`, "Uitschrijven" when `subscribed` and not
`required`, both behind a confirm dialog. The relay looks again at Magister before it changes anything.

### `/api/v1/absences`

```json
{
  "items": [
    {"id": "8601", "type": "late", "start": "2026-12-15T08:25:00+01:00", "end": "2026-12-15T08:30:00+01:00",
     "allowed": true, "description": "Te laat", "code": "T2", "lesson": 1, "appointment_id": null}
  ],
  "updated_at": "2026-12-15T10:00:00+01:00", "stale": false
}
```

`type`: `absent`, `late`, `sick`, `removed`, `exempt`, `books`, `homework` or `unknown`.

## Operator pages and calls

For the person who runs the relay, in a computer's browser. The page needs the relay key (`SYMMAGISTER_RELAY_KEY`, or the
one printed at the start). Forms carry a CSRF token. The same routes answer JSON to `curl -H "X-Relay-Key: …"`.

| Method | Path | Form fields / JSON | JSON answer |
|---|---|---|---|
| GET | `/` | | The page |
| POST | `/unlock` | `key` | (page only) sets the session cookie |
| POST | `/lock` | | Ends the session |
| POST | `/login/start` | `school?`, `username?` | `{login_id, url, expires_in}` |
| POST | `/login/complete` | `login_id`, `redirect` (the pasted address, or only the code) | the new `/session` |
| POST | `/account/forget` | | Deletes the tokens and every cached answer |
| POST | `/pair/new` | | `{code, expires_in}` |
| POST | `/devices/revoke` | `id` | `{revoked: true}` |
| POST | `/demo/news` | | Demo only: a new message, grade and room, with their events. `{made: true}` |

Login errors (400): `bad_school`, `bad_paste`, `bad_state`, `login_expired`, `login_refused`, `code_used`. Also
`403 bad_key` and `403 bad_csrf`; `409 demo` in demo mode, and `409 not_demo` outside it.

## The public relay's page

With `SYMMAGISTER_OPEN=1` the calls above are gone, `/pair` too. A computer gets one page instead, for the phone whose code
is typed there; the browser session is tied to that phone and ends when the login is done.

| Method | Path | Form fields | |
|---|---|---|---|
| POST | `/code` | `code` (from `/api/v1/link`) | Ties this browser to the phone |

`/`, `/login/start` and `/login/complete` work as above. A wrong or old code gives `403 link_invalid`.

## Not there

Handing in assignments, forwarding messages, drafts, attaching files to a message, and `/grades/needed` (the phone
computes it).
