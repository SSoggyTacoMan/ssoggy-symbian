# Symao3

Read fanfiction from [Archive of Our Own](https://archiveofourown.org) on a Nokia N8 (Symbian Belle). **Status: relay only; there is no phone app yet.**

## What exists

```
you, in a browser: AO3 "Download > EPUB"  --upload-->  ao3relay (Python, on a1 or your computer)
                                                          |  renders each chapter into ~5 KB chunks
phone (planned, Qt Quick 1.1)  <--plain JSON over TLS 1.0-1.2, key-protected--  ao3relay
```

- **Why EPUB upload, not scraping.** AO3 has no API, its `robots.txt` forbids `/downloads/`, search and autocomplete for bots,
  and a plain-User-Agent fetch got HTTP 429 ("our systems think you may be a robot"). So the relay never contacts AO3: you
  download an EPUB yourself with AO3's own button and upload it. Findings: [relay/spike/M0-FINDINGS.md](relay/spike/M0-FINDINGS.md).
- **Relay** ([relay/](relay)): EPUB import, text rendering for the phone, a small JSON API
  (`/v1/upload`, `/v1/library`, `/v1/book/<id>`, `/v1/book/<id>/ch/<n>?page=<k>`), key auth, upload and zip-bomb limits.
- **Deploy** ([relay/deploy/](relay/deploy/README.md)): systemd unit and nginx block for a1, plus an automatic deploy
  from GitHub Actions once set up.

## Not done / not verified

- No phone app (QML reader) yet.
- `ao3relay/workpage.py` (parses an AO3 work *page*) is checked only against a hand-written fixture; it is not used by the API.
- Nothing has run on an N8, and the relay has not been deployed to a1.

## Run the relay locally

```sh
cd relay
export AO3RELAY_KEY=$(openssl rand -hex 16)
uv run --python 3.13 --with defusedxml --with aiohttp python -m ao3relay   # 127.0.0.1:8803
curl -H "X-Relay-Key: $AO3RELAY_KEY" --data-binary @fic.epub http://127.0.0.1:8803/v1/upload
```

Tests: `cd relay && uv run --python 3.13 --with defusedxml --with aiohttp --with pytest pytest -q`
