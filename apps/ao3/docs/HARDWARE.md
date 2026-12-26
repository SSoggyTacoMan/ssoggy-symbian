# Hardware test protocol (N8)

One table; the owner fills the **N8 result** column. Agents never mark a row pass. Status words are
exact: *compile-checked* (CI `.sis` build via `ao3-build-sis.yml`), *rendered* (desktop UI harness,
Qt 6 — `tools/uiharness/run.py`), **not verified on N8**.

As of 2026-12-12 **no row has been run on an N8**: the phone app is rendered in the harness and its
JS is node-tested, the relay is pytest-covered, but nothing has run on hardware. Test rig: the
`Symao3.sis` from the `ao3 / Build .sis` workflow artifact, self-signed, test UID 0xE5A03001.
Relay side: run `ao3relay` on a1 or the computer (see [relay/deploy/README.md](../relay/deploy/README.md));
the phone needs the relay's URL and key in Settings.

| # | Test | Steps | Expected | N8 result | Date | Firmware |
|---|---|---|---|---|---|---|
| H1 | Install + launch | Install the .sis, open Symao3 | Library page loads; Settings hint shown when unconfigured | untested | | |
| H2 | Settings + test connection | Enter relay URL + key, "Test connection" | Toast "Relay OK — N books"; wrong key says "the key is wrong" | untested | | |
| H3 | TLS to the relay | Point at the nginx port (9448, self-signed cert); Test connection; open Settings again | Connects; Settings shows the kept SHA-1 fingerprint, and it matches `openssl x509 -in relay.crt -noout -fingerprint -sha1` | untested | | stock / Reborn |
| H4 | Library list | With 2+ books uploaded via the browser /upload page | Rows show title, author, chapter/page counts, progress label; filter box narrows; sort toggles title/recent | untested | | |
| H5 | Global in-book search | Type a word that exists inside a book, not in titles | "In all books (N)" section appears; tap a hit → reader opens at that page | untested | | |
| H6 | Delete a book | Long-press a library row, confirm | Book gone from list and relay (DELETE), progress forgotten | untested | | |
| H7 | Book page | Tap a book | TOC with page counts; cover image shows if the EPUB had one (data: URI support on Belle is an open question — worst case no cover); "Continue" appears after reading | untested | | |
| H8 | Reader: paging | Open a multi-page chapter; Next / Prev; tap left/right screen edge | Pages turn; edge tap turns; label shows "Ch · p x/y · ~N min left" | untested | | |
| H9 | Reader: progress resume | Read to ch 2 page 3, leave, reopen the book | "Continue — Ch 2/… · p 3"; Continue opens exactly there | untested | | |
| H10 | Reader: in-book search | Search a word in the book | Results list with snippets; tap → that page | untested | | |
| H11 | Font size | A- / A+ in the reader | Text resizes; persists across restarts (LocalStorage) | untested | | |
| H12 | Theme | Settings → Light | Light background, dark text, light status bar; persists | untested | | |
| H13 | Offline re-reading | Read pages, kill the relay (or airplane mode), reopen the book | Cached book info + pages open instantly; library shows last good list with a note | untested | | |
| H14 | Big EPUB | Upload a ~5 MB EPUB with a cover and 100+ chapters | Imports within a few seconds; paging smooth; note peak heap vs the N8's ~64 MB | untested | | |
| H15 | Rate limit | Upload twice quickly from the /upload page | Second upload gets 429 with a clear message | untested | | |
| H16 | Memory over a long session | Read 30+ pages, search repeatedly | No crash, no leak visible in Taskman; note heap | untested | | |
