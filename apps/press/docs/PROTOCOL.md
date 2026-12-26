# Sympress phone protocol, version 1

Plain HTTP with JSON on the home network, or HTTPS to the public relay. All paths below start with `/api/v1`. A test compares this
page with the relay's routes, so every route must be listed here.

## Conventions

- The phone sends `Authorization: Bearer <device_token>` on every request, except `GET /health`, `POST /pair` and `POST /register`.
- Picture and audio addresses carry `s=<signature>` instead: QML's `Image` and `Audio` can't send headers. The
  signature is an HMAC over that one entry or icon, so it opens nothing else and the token never appears in an address.
  A signature stays valid after a phone is disconnected. On the public relay they also carry `a=<account>`, and stop
  working when the account is removed.
- Times are ISO 8601 in UTC (`2026-12-16T07:42:00Z`). The phone shows them in its own time zone. Ids are whole numbers.
- Errors are `{"error": {"code": "...", "message": "..."}}`. `message` is Dutch and can be shown as it is.
- JSON answers are `Cache-Control: no-store`; the phone keeps its own cache.
- Paths in `image_url`, `images`, `icon_url` and `audio.url` start with `/api/v1`: put the relay's address in front.

| Status | `code` | When |
|---|---|---|
| 400 | `bad_request`, `bad_url`, `bad_opml` | the request itself is wrong |
| 400 | `not_a_feed`, `blocked`, `network`, `timeout`, `http`, `too_big`, `redirects` | the feed that was asked for can't be used |
| 400 | `too_many` | public relay: the account has its maximum number of feeds |
| 401 | `unauthorized` | no valid token: the phone goes back to pairing (or registers again) |
| 403 | `code_invalid`, `code_expired` | pairing |
| 429 | `locked` | five wrong pairing codes: make a new code on the relay |
| 403 | `full` | public relay: no room for another account |
| 429 | `too_many`, `busy` | public relay: too many new accounts from one address today, or too many podcasts at once |
| 404 | `not_found`, `no_image`, `no_audio` | |
| 500 | `server` | the relay itself failed |
| 502 | `http` | the podcast's server answered with an error |

## The public relay

With `SYMPRESS_OPEN=1` anyone may use the relay. `/register` takes the place of `/pair`, there is no relay page, and every
account is a separate database: feeds, articles, pictures, read marks, events and signed addresses are never shared. A daily
sweep removes accounts nobody used after a day, and idle ones after `SYMPRESS_IDLE_DAYS` (90 unless set).

Limits of an account: `SYMPRESS_MAX_FEEDS` feeds, pictures up to `SYMPRESS_ACCOUNT_PICTURE_MB` (older ones are dropped and
fetched again when asked), two podcast streams at once, four hours each. `/register` answers `full` when there are
`SYMPRESS_MAX_ACCOUNTS` accounts that were all used, or the relay's disk is nearly full.

## Pairing

| Request | Answer |
|---|---|
| `GET /health` | `{ok, version, demo, open}` |
| `POST /pair` `{code, name}` | `{device_token, relay_name}`. The code has 6 digits, works once and for 5 minutes. In demo mode it is always `123456`. |
| `POST /register` `{name}` | `{device_token, relay_name}`. Public relay only (`open`): a new private account, without a code. It starts with the Dutch bundle. |
| `POST /unpair` `{}` | `{ok}`; the token stops working. On the public relay the account and all its data are removed. |
| `GET /session` | `{relay_name, demo, counts, last_event_id, presets: [{id, name, count, missing}]}`. `missing` is how many feeds of the bundle are not installed yet. |

`counts` is `{unread, starred, feeds}` everywhere.

## Feeds

| Request | Answer |
|---|---|
| `GET /feeds` | a list of feeds (below) |
| `POST /feeds` `{url}` | `{added, feed}`. Fetches it first, so allow 45 s. `https://` may be left out. A web page that names a feed gives that feed. `added` is false when it was there already. |
| `PATCH /feeds/{id}` or `POST /feeds/{id}` `{custom_title?, enabled?}` | the feed. The phone uses POST: Qt 4.7's `XMLHttpRequest` has no PATCH. An empty `custom_title` brings the feed's own title back. |
| `DELETE /feeds/{id}` | `{ok, counts}`. Starred entries are kept, under the name of the old feed. |
| `POST /feeds/refresh` `{ids?}` | `{started}`: how many feeds are being fetched. Results come in through `/events`. A feed is fetched at most once a minute, and without `ids` feeds that keep failing wait for their pause (15 min, 1 h, 6 h, 24 h). |
| `POST /presets/{name}/install` `{}` | `{added, skipped, ids}`; fetching starts by itself |
| `GET /opml` | the subscription list as an OPML file |
| `POST /opml` (the file as body) | `{added, skipped}` |
| `GET /icons/{hash}?s=` | PNG, at most 48x48 |

```json
{ "id": 1, "title": "NOS Nieuws", "url": "https://feeds.nos.nl/nosnieuwsalgemeen", "site_url": "https://nos.nl/",
  "category": "nieuws", "enabled": true, "unread": 12, "icon_url": "/api/v1/icons/ab12…?s=…",
  "last_ok_at": "2026-12-16T08:15:02Z", "last_error": null, "error_count": 0 }
```

## Entries

| Request | Answer |
|---|---|
| `GET /entries?view=&feed=&limit=&cursor=` | `{entries, next_cursor, counts}`, newest first. `view` is `unread` (default), `today` (since midnight in Amsterdam, read ones too), `starred` or `feed` (needs `feed=<id>`). `feed` also narrows the other views. `limit` is at most 100. |
| `GET /entries/{id}` | the entry with its text (below). It does not mark it read. |
| `POST /entries/{id}/read` `{read}` | `{ok, changed, counts}` |
| `POST /entries/{id}/star` `{starred}` | `{ok, changed, counts}` |
| `POST /entries/read` | bulk, same answer: `{ids: [...], read}` for the phone's offline queue (at most 500), or `{view: "unread"\|"today"\|"feed", feed?, before?, read}`. `before` is the time of the newest entry the phone showed, so later ones stay unread. |
| `GET /entries/{id}/image?w=360\|720\|1024&n=&s=` | JPEG. `n=0` (default) is the lead picture, 1 to 6 are the ones in the text. 404 when it can't be fetched: show nothing. |
| `GET /entries/{id}/audio?s=` | the podcast episode, passed on from its server; `Range` works |
| `GET /search?q=&limit=` | `{entries}`: words in title, summary and text, each may be a beginning |

A row in a list:

```json
{ "id": 4821, "feed_id": 1, "feed_title": "NOS Nieuws", "title": "Kamer debatteert vandaag over onderwijsbegroting",
  "published_at": "2026-12-16T07:42:00Z", "summary": "De Tweede Kamer spreekt vandaag…", "unread": true, "starred": false,
  "has_full": true, "image_url": "/api/v1/entries/4821/image?w=360&s=…",
  "audio": { "url": "/api/v1/entries/4821/audio?s=…", "type": "audio/mpeg", "bytes": 98992329 } }
```

`image_url` and `audio` can be null. `GET /entries/{id}`:

```json
{ "id": 4821, "feed_id": 1, "title": "…", "feed": "NOS Nieuws", "url": "https://nos.nl/artikel/…", "published_at": "…",
  "author": "NOS", "summary": "…", "markup": "Eerste alinea.\n\n[[img:1]]\n\n<b>Kop</b>\n\n• punt", "source": "page",
  "partial": false, "reason": null, "pending": false, "truncated": false, "word_count": 412, "read": false, "starred": false,
  "image_url": "…", "images": ["…&n=1&w=360&s=…"], "enclosure": null }
```

- `source` is `feed` or `page`. `partial` means it is only a summary. `reason` says why the page gave nothing: `consent`
  (cookie wall), `paywall`, `robots` (robots.txt forbids it), `refused`, `gone`, `short` (no article text found), or
  `network`, `timeout`, `http`, `too_big`, `redirects`, `bad_url`, `blocked`. `network`, `timeout` and `http` are tried
  again after 10 minutes.
- `pending: true`: the page takes longer than 12 s. This is the summary; ask again in a while.
- `enclosure` is the same object as `audio` in a row.

### Markup

Blocks with an empty line (`\n\n`) between them. The relay writes every tag itself, so nothing from the site gets through.

| Block | Looks like |
|---|---|
| paragraph | text with `<b> <i> <u> <br> <a href="http(s)://…">` and `&amp; &lt; &gt; &quot;` |
| heading | one block that is all `<b>…</b>` |
| list item | starts with `• ` or `1. ` |
| quote | starts with `&gt; ` |
| picture | exactly `[[img:N]]`: address `images[N-1]` |

At most 30,000 characters of text (`truncated: true` when cut) and 6 pictures.

## Events

`GET /events?since=<id>&timeout=25` waits up to 25 seconds and answers `{events, last_id}`, or `204` when nothing happened.
Start with `last_event_id` from `/session`, then use `last_id`. `reset: true` means the relay has a new database: load everything again.

| Event | Fields |
|---|---|
| `entries.new` | `feed_id, count, ids` |
| `counts.changed` | `counts`; not sent to the phone that caused it |
| `feed.error` | `feed_id, message` |

## The relay's own page

Not under `/api/v1`, and meant for a browser on the same network: `GET /` (pairing code, phones, feeds),
`POST /admin/code`, `POST /admin/revoke`, `GET /admin/opml`, `POST /admin/opml`. With `SYMPRESS_RELAY_KEY` set it asks for
that key as a password.
