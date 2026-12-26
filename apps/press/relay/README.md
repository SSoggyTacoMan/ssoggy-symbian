# Sympress relay

Fetches the feeds, reads article pages, shrinks pictures and keeps what you have read or starred. The phone talks to it
over the home network ([../docs/PROTOCOL.md](../docs/PROTOCOL.md)). Python 3.12 or newer.

## Run it

```sh
cd apps/press/relay
uv sync --python 3.13 --frozen --no-install-project
.venv/bin/python -m sympress_relay            # http://<this computer>:8790/
.venv/bin/python -m sympress_relay --demo     # made-up feeds, no network, code 123456
```

The first start in a terminal prints a pairing code (a service doesn't: its output is kept in the journal). Later you make one on the relay's page, `http://<this computer>:8790/`: a code works once
and for 5 minutes. On that page you also see the feeds, disconnect phones, and import or export an OPML file.

Everyone on your network can open that page. Set `SYMPRESS_RELAY_KEY` to ask for a password first (any user name). Without
a key, open it by IP address or a local name (`nas`, `nas.local`): other names are refused, so a web page elsewhere can't
read it through your browser. **Never
forward the port on your router**: the connection is plain HTTP. Use a VPN, or the TLS proxy in [deploy/](deploy/README.md).

## Settings

| Variable | Default | What |
|---|---|---|
| `SYMPRESS_HOST`, `SYMPRESS_PORT` | `0.0.0.0`, `8790` | where it listens |
| `SYMPRESS_DATA_DIR` | `~/.local/share/sympress` | the database (`sympress.db`, readable by you only) |
| `SYMPRESS_RELAY_KEY` | none | password for the relay's page |
| `SYMPRESS_RELAY_NAME` | `Sympress-relay` | name shown on the phone |
| `SYMPRESS_RETENTION_DAYS`, `SYMPRESS_RETENTION_ITEMS` | `60`, `300` | how long, and how many per feed, unstarred entries are kept |
| `SYMPRESS_REFRESH_MINUTES` | `15` | background refresh, only while a phone was used in the last 15 minutes |
| `SYMPRESS_MAX_FEED_BYTES`, `SYMPRESS_MAX_PAGE_BYTES`, `SYMPRESS_IMAGE_MAX_BYTES` | 2, 4 and 5 million | download limits |
| `SYMPRESS_OPEN` | `0` | public relay: phones make their own private account, without a code; no relay page |
| `SYMPRESS_MAX_ACCOUNTS`, `SYMPRESS_MAX_FEEDS` | `200`, `40` | public relay: room for this many accounts, and feeds in each |
| `SYMPRESS_REGISTER_PER_DAY`, `SYMPRESS_IDLE_DAYS` | `10`, `90` | public relay: new accounts per address a day, and when an idle one is removed |
| `SYMPRESS_ACCOUNT_PICTURE_MB`, `SYMPRESS_MIN_FREE_MB` | `25`, `1024` | public relay: pictures kept per account (oldest go first), and the free disk under which nobody new signs up |
| `SYMPRESS_DEMO`, `SYMPRESS_DEMO_EVENT_SECONDS` | `0`, `60` | demo mode, and how often it adds an article |
| `SYMPRESS_ALLOW_PRIVATE` | `0` | allow feeds on your own network (tests need it) |
| `SENTRY_DSN` and the other `SENTRY_*` | none | error reports, off by default. They hold no addresses, titles or text. |

## How it behaves

- It asks a site for a page only when you open an article whose feed has no full text, follows `robots.txt`, and never gets
  around a paywall or cookie wall. Then you get the feed's summary, with the reason.
- Feeds are fetched with `ETag`/`Last-Modified`, at most once a minute each, and less often when they keep failing.
- It refuses addresses on private networks, also after a redirect or through DNS.
- Logs hold feed numbers and counts. No addresses, titles, tokens or codes, and no access log. An unexpected error
  is logged as its type and where it happened, never its message.
- On the public relay accounts that follow the same feed share one download: a feed that answers well is asked for at
  most once a minute, unless it says `private` or `no-store`. A full
  relay first removes accounts nobody ever used (10 minutes old or more), and a podcast stream ends after 4 hours.

## Tests

```sh
uv sync --python 3.13 --frozen --extra dev --no-install-project
.venv/bin/python -m pytest -q          # no internet needed
.venv/bin/ruff check sympress_relay tests
```

## Dependencies

All allow use in an MIT project: aiohttp (Apache-2.0), feedparser (BSD-2-Clause), trafilatura (Apache-2.0), readability-lxml
(Apache-2.0), lxml (BSD-3-Clause), Pillow (MIT-CMU), defusedxml (PSF), sentry-sdk (MIT). Two of their own dependencies are weak
copyleft: `chardet` (LGPL, through readability-lxml) and `certifi` (MPL-2.0). They are installed by pip and not part of this repo.
