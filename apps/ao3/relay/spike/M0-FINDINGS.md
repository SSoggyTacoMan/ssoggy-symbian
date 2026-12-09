# M0 findings (2026-12-09)

- `GET /tags/Original%20Work/works` with an honest UA (`Symao3-relay-spike/0.1`), stdlib urllib, home IP:
  **HTTP 429**, no `Retry-After`, body: "The bot servers are currently overloaded ... our systems think you may be a robot."
- `robots.txt` (static, via Cloudflare) fetches fine with the same UA.
- So AO3 classifies unidentified HTTP clients as bots at the page level. Only one request was sent; no retries.
- Not tried, on purpose: spoofing a browser User-Agent or TLS fingerprint. That is bot-detection evasion and
  goes against the "obey AO3's rules" decision.

Open: how a personal relay can read AO3 without evading that check. See options in the session summary.
Fixture: `../tests/fixtures/tag_works.error.html` (the 429 page).

The probe script (`m0_fetch.py`) was removed: the relay never fetches from AO3, so there is nothing left to run.
The findings above and the fixture stay as the record.
