# Phone ⇄ relay protocol (v1)

Plain HTTP/1.1 + JSON on the home network, made for Qt 4.7's `XMLHttpRequest`. The source of truth is
[`relay/symmagister_relay/web.py`](../relay/symmagister_relay/web.py) (routes) and
[`normalize.py`](../relay/symmagister_relay/normalize.py) (field by field). `tests/test_protocol_doc.py` fails when a route
is missing here, and checks the examples below against the demo's real output.

## Conventions

- **Auth:** `Authorization: Bearer <device_token>` on everything under `/api/v1` except `/health` and `/pair`. No or an
  unknown token → `401 unpaired`: the phone wipes its token and cache and shows Setup.
- **Errors:** `{"error": {"code", "message", "retry_after"?}}`. `message` is Dutch and can be shown as it is; decide on
  `code`. `retry_after` (seconds) is also in the `Retry-After` header.
- **Ids are strings.** A `qreal` is 32 bits on the N8's ARM and can't hold them.
- **Times** are ISO 8601 with Amsterdam's offset (`2026-12-17T08:30:00+01:00`); dates are `YYYY-MM-DD`.
- **JSON is ASCII-only** (`\uXXXX`). Characters above U+FFFF never occur: emoji arrive as `:four leaf clover:`.
- **HTML never leaves the relay raw.** `body_markup` can only contain `<b> <i> <u> <br> <a href>`, balanced, with
  `http(s)`/`mailto` links. Every other string is plain text: show it as `Text.PlainText`.
- **Old answers:** lists carry `updated_at` and `stale`. `stale: true` means Magister could not be asked just now (busy,
  down, or a new login is needed) and this is the last good answer: show "offline — bijgewerkt om HH:MM".
- **Timeouts:** the phone gives up after 15 s; the relay answers within 12 s, from its cache if it must. `/events` is held
  for 25 s; the phone's watchdog is 32 s.
- Unknown fields may be added. Ignore what you don't know.

### Error codes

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
| 413 | `too_big` | Attachment over 15 MB |
| 429 | `too_many_tries`, `slow_down`, `busy` | Wait `retry_after` seconds |
| 500 | `internal` | A bug in the relay; its log has it |
| 502 | `upstream_unavailable`, `upstream_refused`, `upstream_changed` | Magister is down / refuses / answers something new |
| 503 | `rate_limited` | Magister asked for a pause and nothing is cached |
| 504 | `upstream_timeout` | Magister was too slow; asking again soon usually works |

## Endpoints for the phone

| Method | Path | Returns / does |
|---|---|---|
| GET | `/api/v1/health` | `{ok, app, version, demo}`. No auth |
| POST | `/api/v1/pair` | `{code, name}` → `{device_token, relay_name}`. No auth. The code has 6 digits, works once, for 5 minutes. The token is shown only here |
| POST | `/api/v1/unpair` | Forget this phone → `{unpaired: true}` |
| GET | `/api/v1/session` | Who is signed in and which tabs to show |
| GET | `/api/v1/schedule?from=&to=&child=` | Days with items and breaks. Default: today and the next 6 days; 31 at most |
| GET | `/api/v1/grades?year=&child=` | One school year: subjects with averages, and all grades, newest first |
| GET | `/api/v1/messages?folder=&q=&skip=&limit=&since=` | Folders and one page of a folder, newest first |
| GET | `/api/v1/messages/{id}` | One message with its body. Does **not** mark it read |
| POST | `/api/v1/messages/{id}/read` | Mark it read in Magister → `{read: true}` |
| GET | `/api/v1/messages/{id}/attachments/{file}` | The file itself, with a safe name in `Content-Disposition` |
| GET | `/api/v1/events?since=&timeout=` | Long-poll for news; `204` when there is none |
| POST | `/api/v1/refresh` | `{resources?: ["schedule","grades","messages"]}`: ask Magister now. Once per 30 s per phone |

### `/api/v1/session`

```json
{
  "account": {"name": "Sam de Vries", "school": "demo", "state": "ok", "children": []},
  "capabilities": ["schedule", "grades", "messages"],
  "demo": true,
  "last_event_id": 0,
  "now": "2026-12-15T10:00:00+01:00"
}
```

- `account` is `null` until someone signs in on the relay page. `state` is `ok` or `needs_login`: show the banner
  "Opnieuw inloggen nodig op de relay" and keep working from what is cached.
- `capabilities` is what the school allows **and** this relay serves. Hide the other tabs.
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

Login errors (400): `bad_school`, `bad_paste`, `bad_state`, `login_expired`, `login_refused`, `code_used`. Also
`403 bad_key` and `403 bad_csrf`; `409 demo` in demo mode.

## Not in v1

`/assignments`, `/studiewijzers`, `/activities`, sending messages (plan phase D) and `/grades/needed` (the phone computes it).
