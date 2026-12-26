# Live checks

Checked on **25 December 2026** from the Mac, with the relay's own User-Agent (`SympressRelay/1.0 (+personal reader)`), no
cookies and no JavaScript. Feeds change; run the check again when a feed keeps failing.

## Preset feeds

In the bundle ([relay/presets/nl-news.json](../relay/presets/nl-news.json)). "Text" is what the reader can show.

| Feed | Address | Items | Text |
|---|---|---|---|
| NOS Nieuws | `https://feeds.nos.nl/nosnieuwsalgemeen` | 20 | **full, in the feed itself** (about 2,300 characters) |
| NOS Sport | `https://feeds.nos.nl/nossportalgemeen` | 20 | full, in the feed |
| NOS Tech | `https://feeds.nos.nl/nosnieuwstech` | 20 | full, in the feed |
| NOS Economie | `https://feeds.nos.nl/nosnieuwseconomie` | 20 | full, in the feed |
| NU.nl | `https://www.nu.nl/rss/Algemeen` | 30 | summary (cookie wall) |
| Tweakers | `https://tweakers.net/feeds/nieuws.xml` | 40 | summary (cookie wall), no pictures |
| RTL Nieuws | `https://www.rtl.nl/rss.xml` | 751 | summary (cookie wall). The relay keeps the newest 100. |
| AD | `https://www.ad.nl/home/rss.xml` | 30 | summary (cookie wall) |
| De Telegraaf | `https://www.telegraaf.nl/rss/` | 50 | summary (article pages answer 403) |
| NRC | `https://www.nrc.nl/rss/` | 160 | summary (paywall flag on the page) |
| Security.NL | `https://www.security.nl/rss/headlines.xml` | 50 | **full, from the page** |

Alive, but not in the bundle:

| Feed | Address | Why not |
|---|---|---|
| NOS Binnenland, Buitenland | `https://feeds.nos.nl/nosnieuwsbinnenland`, `…/nosnieuwsbuitenland` | 7 of their 20 items are in NOS Nieuws too |
| NU.nl Tech, Economie, Sport | `https://www.nu.nl/rss/Tech` and so on | overlap with NU.nl |
| Het Parool, de Volkskrant, Trouw | `https://www.parool.nl/voorpagina/rss.xml` (same path on the others) | titles only: no summary, and a cookie wall |
| FD | `https://fd.nl/?rss` | page shows a teaser without a paywall flag, so it would look like a whole article |
| Omroep Brabant | `https://www.omroepbrabant.nl/rss` | regional; full text in the feed |
| RTV Utrecht | `https://www.rtvutrecht.nl/rss/index.xml` | regional; full text from the page |
| Met het Oog op Morgen (podcast) | `https://podcast.npo.nl/feed/met-het-oog-op-morgen.xml` | podcast; 100 episodes, about 95 MB each |

Dead or unusable: `feeds.nos.nl/nosnieuwssport` (404), `feeds.tweakers.net` (no such host), `feeds.feedburner.com/tweakers/nieuws`
(stopped in April 2025), `nhnieuws.nl/rss` (a web page), `omropfryslan.nl/rss` (404), `podcast.npo.nl/feed/de-dag.xml` (7 MB,
over the 2 MB cap). `rtlnieuws.nl/rss.xml` redirects to `rtl.nl`.

## Answers to the plan's questions

1. **Which presets work, and with full text?** The tables above.
2. **Which sites extract cleanly?** trafilatura found the text on every page that was served to us: NOS, RTV Utrecht, Omroep
   Brabant and Security.NL (which also gets some reader comments along). readability found about the same length, or
   far too much (all comments of one Security.NL page), so it stays the fallback. The DPG sites (NU.nl, Tweakers, RTL, AD, Parool, Volkskrant, Trouw) redirect every page to
   `myprivacy.dpgmedia.nl`. The relay does **not** click through or fake consent: it shows the summary, says why, and
   offers the original. NRC marks its pages `isAccessibleForFree: false`; the relay respects that although the text is in the HTML.
3. **Icons:** `/favicon.ico` works for NOS, NU.nl, Tweakers, AD, NRC and Security.NL (1 to 33 KB, ICO or PNG). De Telegraaf only has the
   picture named in its feed. RTL has none we can reach, so the phone shows a letter.
4. **Pictures:** JPEG and WebP (NOS), 1024 to 1280 px wide. No AVIF seen. After shrinking to 360 px: 5 to 21 KB.
5. **Special headers?** None needed for the feeds.
6. **Dates:** all have a time zone.
7. **Podcasts:** none in the bundle. The NPO feed above works, with `Range` requests passed through the relay.
8. **Speed:** trafilatura takes 20 to 40 ms per page. Opening an article took 0.1 to 0.9 s including the download.

ETag or Last-Modified: NU.nl, Tweakers, RTL, AD and Omroep Brabant. NOS, Telegraaf and NRC send neither, so they are downloaded whole.

## Chosen values

| Setting | Value | Reason |
|---|---|---|
| Feed text counts as the whole article from | 600 characters | summaries here are 120 to 280 characters, full texts over 900 |
| Page text counts as an article from | 200 characters | consent and script-only pages give 0; the shortest real article we opened had 81 words |
| Paywall sign | `"isAccessibleForFree": false` | the only one that was present in a usable way (NRC) |
| Entries kept per fetch | 100 | RTL lists 751 |

## Relay against the live feeds (Gate B)

Same day: the bundle was installed in one go (11 feeds, 480 entries, no errors), two articles of each feed were opened with their
pictures, a podcast was added and the first 64 KB of an episode fetched through the relay, and search answered. Result per feed as in the first table.
