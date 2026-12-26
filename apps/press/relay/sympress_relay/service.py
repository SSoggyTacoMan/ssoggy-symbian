"""What the relay does, apart from HTTP: refreshing feeds, article text, pictures, upkeep."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urljoin, urlsplit

import lxml.html

from . import extract, feeds, images, presets
from .config import Config
from .events import Events
from .fetcher import FetchError, Fetcher
from .sanitize import MAX_URL
from .store import Store

log = logging.getLogger("sympress")

BACKOFF = (15 * 60, 3600, 6 * 3600, 24 * 3600)
MANUAL_INTERVAL = 60        # seconds between two fetches of one feed, however often you tap refresh
MAX_CONCURRENT = 4
ACTIVE_WINDOW = 15 * 60     # background refresh runs only this long after a phone's last request
PAGE_RETRY = 10 * 60        # try an article page again after a network error
IMAGE_RETRY = 6 * 3600
ICON_RETRY = 7 * 86400
MAX_ICON_BYTES = 200_000    # source; what the phone gets is a 48 px PNG
# These answers can change by themselves, so the page is tried again later. The others are final.
TEMPORARY = frozenset({"network", "timeout", "http"})
PAGE_ERRORS = {401: "refused", 402: "paywall", 403: "refused", 451: "refused", 404: "gone", 410: "gone"}
FEED_ACCEPT = {"Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"}


class Relay:
    def __init__(self, config: Config, store: Store, fetcher: Fetcher, account: str = ""):
        self.config, self.store, self.fetcher = config, store, fetcher
        self.account = account      # on the public relay, whose this is; else ""
        self.users = 0              # requests being answered from this account
        self.streams = 0            # podcasts being passed on
        self.retired = False        # the account is deleted
        if not store.get("secret"):
            store.set("secret", secrets.token_hex(32))
        self.secret = store.get("secret").encode()      # signs picture and audio addresses
        self.events = Events(store)
        self.presets = presets.load()
        self._slots = asyncio.Semaphore(MAX_CONCURRENT)
        self._running: dict[tuple, asyncio.Task] = {}
        self._tasks: set[asyncio.Task] = set()

    async def close(self) -> None:
        for task in [*self._tasks, *self._running.values()]:
            task.cancel()
        await asyncio.gather(*self._tasks, *self._running.values(), return_exceptions=True)
        if not self.account:    # accounts share the relay's fetcher
            await self.fetcher.close()

    def spawn(self, work: Awaitable) -> asyncio.Task:
        task = asyncio.ensure_future(work)
        self._tasks.add(task)
        task.add_done_callback(self._done)
        return task

    def _done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception():
            log.error("background work failed: %s", type(task.exception()).__name__)

    async def _once(self, key: tuple, work: Callable[[], Awaitable]):
        """Two requests for the same thing share one fetch; a phone that hangs up doesn't cancel it."""
        task = self._running.get(key)
        if task is None:
            task = self._running[key] = asyncio.ensure_future(work())
            task.add_done_callback(lambda done: self._finished(key, done))
        return await asyncio.shield(task)

    def _finished(self, key: tuple, task: asyncio.Task) -> None:
        self._running.pop(key, None)
        # Looked at here, or asyncio logs it with its message when nobody waits any more: that can quote an address.
        if not task.cancelled() and task.exception():
            log.error("a fetch failed: %s", type(task.exception()).__name__)

    def counts_changed(self, by: int | None = None) -> None:
        self.events.add("counts.changed", by=by, counts=self.store.counts())

    # ---- feeds
    async def add_feed(self, url: str) -> tuple[int, bool]:
        """Subscribe to a feed, or to the feed a web page points to. Returns (id, is it new)."""
        url = url.strip()
        if len(url) > MAX_URL:
            raise FetchError("bad_url", "Dit adres is te lang.")
        if url and "://" not in url:
            url = "https://" + url
        for step in range(2):
            old = self.store.feed_by_url(self.fetcher.check_url(url))
            if old:
                return old["id"], False
            async with self._slots:
                resp = await self.fetch_feed(url, FEED_ACCEPT)
            if resp.status != 200:
                raise FetchError("http", f"De site gaf een fout ({resp.status}).")
            try:
                parsed = await asyncio.to_thread(feeds.parse, resp.body, resp.url, resp.content_type, self.store.clock())
                break
            except feeds.NotAFeed:
                url = await asyncio.to_thread(feeds.discover, resp.body, resp.url) if step == 0 else None
                if not url:
                    raise FetchError("not_a_feed", "Op dit adres staat geen RSS- of Atom-feed.") from None
        old = self.store.feed_by_url(url)  # added by someone else while we were fetching
        if old:
            return old["id"], False
        if self.full():
            raise FetchError("too_many", "Je hebt het maximum aantal feeds bereikt.")
        feed_id = self.store.add_feed(url, parsed.title or urlsplit(url).hostname, parsed.site_url)
        self._fetched(feed_id, resp, parsed)
        self.spawn(self.find_icon(feed_id, parsed.image_url))
        return feed_id, True

    def fetch_feed(self, url: str, headers: dict) -> Awaitable:
        if self.account:        # other accounts may follow it too
            return self.fetcher.feed(url, self.config.max_feed_bytes, headers)
        return self.fetcher.get(url, self.config.max_feed_bytes, headers)

    def full(self) -> bool:
        return bool(self.account) and self.store.counts()["feeds"] >= self.config.max_feeds

    def add_known_feeds(self, wanted: Iterable[dict]) -> tuple[list[int], int]:
        """Subscribe to feeds from a bundle or OPML file without fetching them first."""
        added, skipped = [], 0
        for f in wanted:
            try:
                url = self.fetcher.check_url(f["url"])
            except FetchError:
                skipped += 1
                continue
            if self.store.feed_by_url(url) or self.full():
                skipped += 1
            else:
                added.append(self.store.add_feed(url, None, f.get("site"), f.get("category"), f.get("name") or f.get("title")))
        return added, skipped

    def start_refresh(self, ids: Iterable[int] | None = None, due_only: bool = False) -> int:
        """Refresh in the background. Returns how many feeds are fetched.

        "Refresh all" leaves feeds alone that keep failing until their pause is over; asking for a
        feed by id doesn't. The minimum interval holds for both.
        """
        now = self.store.now()
        wanted = set(ids) if ids is not None else None
        picked = [f["id"] for f in self.store.feeds()
                  if f["enabled"] and (wanted is None or f["id"] in wanted)
                  and (f["last_fetched_at"] is None or f["last_fetched_at"] <= now - MANUAL_INTERVAL)
                  and (f["next_fetch_after"] <= now or not (due_only or (wanted is None and f["error_count"])))]
        for feed_id in picked:
            self.spawn(self.refresh_feed(feed_id))
        return len(picked)

    async def refresh_feed(self, feed_id: int) -> int:
        """Fetch one feed now. Returns the number of new entries; an error is stored with the feed."""
        return await self._once(("feed", feed_id), lambda: self._refresh_feed(feed_id))

    async def _refresh_feed(self, feed_id: int) -> int:
        async with self._slots:
            feed = self.store.feed(feed_id)
            if feed is None:
                return 0
            headers = dict(FEED_ACCEPT)
            if feed["etag"]:
                headers["If-None-Match"] = feed["etag"]
            if feed["last_modified"]:
                headers["If-Modified-Since"] = feed["last_modified"]
            try:
                resp = await self.fetch_feed(feed["url"], headers)
                if resp.status not in (200, 304):
                    raise FetchError("http", f"De site gaf een fout ({resp.status}).")
                parsed = None
                if resp.status == 200:
                    parsed = await asyncio.to_thread(feeds.parse, resp.body, resp.url, resp.content_type, self.store.clock())
            except (FetchError, feeds.NotAFeed) as e:
                self._failed(feed, str(e))
                return 0
        if self.store.feed(feed_id) is None:  # deleted meanwhile
            return 0
        new = self._fetched(feed_id, resp, parsed)
        if feed["icon_hash"] is None and (feed["icon_checked_at"] or 0) < self.store.now() - ICON_RETRY:
            self.spawn(self.find_icon(feed_id, parsed.image_url if parsed else None))
        return len(new)

    def _failed(self, feed, message: str) -> None:
        now, errors = self.store.now(), feed["error_count"] + 1
        self.store.update_feed(feed["id"], last_fetched_at=now, last_error=message, error_count=errors,
                               next_fetch_after=now + BACKOFF[min(errors, len(BACKOFF)) - 1])
        log.warning("feed %d failed (%d in a row)", feed["id"], errors)
        self.events.add("feed.error", feed_id=feed["id"], message=message)

    def _fetched(self, feed_id: int, resp, parsed) -> list[int]:
        now, new = self.store.now(), []
        columns = {"last_fetched_at": now, "last_ok_at": now, "last_error": None, "error_count": 0,
                   "next_fetch_after": now + self.config.refresh_minutes * 60}
        if parsed is not None:
            new = self.store.upsert_entries(feed_id, parsed.entries)
            columns |= {"etag": resp.headers.get("ETag"), "last_modified": resp.headers.get("Last-Modified")}
            if parsed.title:
                columns["title"] = parsed.title
            if parsed.site_url:
                columns["site_url"] = parsed.site_url
        self.store.update_feed(feed_id, **columns)
        log.info("feed %d fetched, %d new", feed_id, len(new))
        if new:
            self.events.add("entries.new", feed_id=feed_id, count=len(new), ids=new)
            self.counts_changed()
        return new

    # ---- article text
    async def article(self, entry_id: int):
        """The entry with its text. Fetches the article page when the feed only had a summary."""
        entry = self.store.entry(entry_id)
        if entry is not None and self._page_wanted(entry):
            await self._once(("page", entry_id), lambda: self._read_page(entry))
            entry = self.store.entry(entry_id)
        return entry

    def _page_wanted(self, entry) -> bool:
        if entry["has_full"] or not entry["url"]:
            return False
        if entry["extracted_at"] is None:
            return True
        return entry["reason"] in TEMPORARY and entry["extracted_at"] < self.store.now() - PAGE_RETRY

    async def _read_page(self, entry) -> None:
        try:
            async with self._slots:
                resp = await self.fetcher.get(entry["url"], self.config.max_page_bytes, {"Accept": "text/html,*/*;q=0.5"}, robots=True)
            if extract.is_consent_page(entry["url"], resp.url):
                raise extract.NoArticle("consent")
            if resp.status != 200:
                raise extract.NoArticle(PAGE_ERRORS.get(resp.status, "http"))
            article = await asyncio.to_thread(extract.extract, resp.body, resp.url, entry["title"], entry["image_url"])
        except extract.NoArticle as e:
            reason = e.reason
        except FetchError as e:
            # Consent pages forbid robots, so a redirect to one is refused before it is fetched.
            reason = "consent" if e.code == "robots" and extract.is_consent_page(entry["url"], e.url) else e.code
        else:
            self.store.set_page_content(entry["id"], entry["content_key"], article.content, article.image_url)
            return
        self.store.set_partial(entry["id"], entry["content_key"], reason)

    # ---- pictures
    async def picture(self, entry_id: int, n: int, width: int):
        """Picture `n` of an entry (0 is the lead picture, 1.. the ones in the text), or None."""
        entry = self.store.entry(entry_id)
        if entry is None:
            return None
        inline = json.loads(entry["images"] or "[]")
        url = entry["image_url"] if n == 0 else inline[n - 1] if n <= len(inline) else None
        if not url:
            return None
        known = self.store.image_hash(url)
        if known is None or (known["hash"] is None and known["checked_at"] < self.store.now() - IMAGE_RETRY):
            await self._once(("image", url), lambda: self._fetch_picture(url))
            known = self.store.image_hash(url)
        if known is None or known["hash"] is None:
            return None
        row = self.store.image(known["hash"], width)
        if row is None:
            kept = self.store.image(known["hash"], images.ORIGINAL)
            if kept is None:
                return None
            self.store.put_image(known["hash"], width, await asyncio.to_thread(images.shrink, kept["bytes"], width))
            row = self.store.image(known["hash"], width)
        return row

    async def _fetch_picture(self, url: str) -> None:
        digest = None
        try:
            async with self._slots:
                resp = await self.fetcher.get(url, self.config.image_max_bytes, {"Accept": "image/jpeg,image/png,image/webp,image/gif"})
            if resp.status == 200 and "svg" not in resp.content_type:
                picture = await asyncio.to_thread(images.shrink, resp.body, images.ORIGINAL)
                digest = images.digest(resp.body)
                self.store.put_image(digest, images.ORIGINAL, picture)
        except (FetchError, images.BadImage):
            digest = None  # no picture is not an error: the reader just shows none
        self.store.set_image_hash(url, digest)

    async def find_icon(self, feed_id: int, feed_image: str | None = None) -> None:
        """The site's favicon: /favicon.ico, the one its home page names, or else the feed's own picture."""
        feed = self.store.feed(feed_id)
        if feed is None:
            return
        self.store.update_feed(feed_id, icon_checked_at=self.store.now())
        parts = urlsplit(feed["site_url"] or feed["url"])
        home = f"{parts.scheme}://{parts.netloc}/"
        digest = await self._fetch_icon(home + "favicon.ico")
        if digest is None:
            try:
                async with self._slots:
                    resp = await self.fetcher.get(home, self.config.max_page_bytes, robots=True)
                link = await asyncio.to_thread(_icon_link, resp.body, resp.url) if resp.status == 200 else None
            except FetchError:
                link = None
            digest = await self._fetch_icon(link) if link else None
        if digest is None and feed_image:
            digest = await self._fetch_icon(feed_image)
        if digest:
            self.store.update_feed(feed_id, icon_hash=digest)

    async def _fetch_icon(self, url: str) -> str | None:
        try:
            async with self._slots:
                resp = await self.fetcher.get(url, MAX_ICON_BYTES)
            if resp.status != 200:
                return None
            picture = await asyncio.to_thread(images.icon, resp.body)
        except (FetchError, images.BadImage):
            return None
        digest = images.digest(resp.body)
        self.store.put_image(digest, images.ICON, picture)
        return digest

    # ---- in the background
    def phone_active(self) -> bool:
        return any((d["last_seen_at"] or 0) > self.store.now() - ACTIVE_WINDOW for d in self.store.devices())

    def tick(self) -> None:
        """Once a minute: refresh what is due while a phone is in use, and clean up once a day."""
        now = self.store.now()
        if self.phone_active():
            self.start_refresh(due_only=True)
        if int(self.store.get("pruned_at", "0")) < now - 86400:
            self.store.prune(self.config.retention_days, self.config.retention_items)
            self.store.set("pruned_at", str(now))
        if int(self.store.get("vacuumed_at", "0")) < now - 7 * 86400:
            self.store.vacuum()
            self.store.set("vacuumed_at", str(now))

    async def run_ticks(self, seconds: float = 60) -> None:
        while True:
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001 - one bad round must not end the background work
                log.error("background round failed: %s", type(e).__name__)
            await asyncio.sleep(seconds)


def _icon_link(body: bytes, url: str) -> str | None:
    try:
        root = lxml.html.document_fromstring(body)
    except (lxml.etree.ParserError, ValueError):
        return None
    links = [link for link in root.iter("link") if "icon" in (link.get("rel") or "").lower() and link.get("href")
             and not link.get("href").lower().split("?")[0].endswith(".svg") and not link.get("href").startswith("data:")]
    # A touch icon is a clean, larger PNG; a plain icon link is next best.
    links.sort(key=lambda link: "apple-touch-icon" not in (link.get("rel") or "").lower())
    return urljoin(url, links[0].get("href").strip()) if links else None
