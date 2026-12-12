# CLAUDE.md — working on Symao3

Symao3 reads AO3 fics on a Nokia N8 (Symbian Belle, Qt 4.7, Qt Quick 1.1) through a small Python relay.
Read [README.md](README.md) first.

- Run relay tests with `cd relay && uv run --python 3.13 --with defusedxml --with aiohttp --with pytest pytest -q`.
- The relay never fetches from AO3: no scraping, no spoofed User-Agent or TLS fingerprint, no code that gets around its bot check. AO3's `robots.txt` blocks `/downloads/`, search and autocomplete. Content comes from EPUBs the user uploads.
- Treat uploaded EPUBs as hostile: keep `defusedxml`, the size limits in `epub.py`, and hex-only book ids in `library.py`.
- `workpage.py` selectors are unverified against live AO3 HTML (`VERIFY-LIVE`); do not rely on it until checked.
- Never commit `relay.env`, the relay key, or the `/etc/nginx/ao3relay` certificate and key.
- The relay key goes in `AO3RELAY_KEY`; never log it or put it in a URL.
- QML for the phone (when it exists) follows `apps/discord`: ES3 JS (no `let`/`const`/arrows), no animations or `Loader` in list delegates, 360x640 layout.
- Performance budget (N8, 680 MHz ARM11): heap cap 32 MB (`EPOCHEAPSIZE 0x40000 0x2000000` in `phone/Symao3.pro`). The reader renders one page at a time (no whole-book text in memory), images get `sourceSize` + `asynchronous: true`, and delegates stay shallow with no `Loader`/per-row timers. Relay side, uploads are hard-capped in `epub.py` (`MAX_UNPACKED` / `MAX_MEMBER` / `MAX_COVER`).
