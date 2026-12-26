"""What the phone's requests mean: cached, normalised answers over Magister (or the demo school).

Every list goes through `_cached`: fresh from SQLite when it can, one upstream fetch per key at
a time, and the old answer marked `stale` when Magister is slow, busy, down or wants a new
login. A fetch is its own task, so a phone that hangs up doesn't throw the result away.
"""

from __future__ import annotations

import asyncio
import html
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import normalize
from .config import Config
from .errors import RelayError, bad_request, no_account, not_allowed, not_found, unavailable, upstream_changed, upstream_timeout
from .events import EventLog, grade_changes, new_messages, schedule_changes
from .magister import load_profile, relative
from .redact import place
from .store import Store

log = logging.getLogger("symmagister.service")

# What the phone may offer: rights the school gave (Read), limited to what this relay serves.
CAPABILITIES = {"schedule": ("Afspraken",), "grades": ("Cijfers", "Aanmeldingen"), "messages": ("Berichten",),
                "assignments": ("EloOpdracht",), "studies": ("Studiewijzers",), "activities": ("Activiteiten",),
                "absences": ("Absenties",)}
RESOURCES = tuple(CAPABILITIES)
HOT = RESOURCES[:3]         # polled in the background and by a plain refresh: these have news
REPLY = 12.0                # seconds for a phone request; its own timeout is 15
BACKGROUND = 60.0
MAX_DAYS = 31
ASSIGNMENT_PAST = 14
ABSENCE_PAST = 14
CONTACTS = 25
MAX_TO, MAX_SUBJECT, MAX_TEXT = 20, 200, 4000
SENDS, SEND_WINDOW = 5, 600     # messages per phone per ten minutes
PAGE, MAX_PAGE = 25, 50
INBOX = "1"
MAX_FILE = 15 * 1024 * 1024
ACTIVE = 30 * 60            # poll Magister only while a phone was here this recently
REFRESH_EVERY = 30          # seconds between forced refreshes per phone
COLUMN_TTL = 14 * 86400     # weights rarely change


@dataclass
class Answer:
    payload: dict
    fetched_at: int
    stale: bool = False


class Deadline:
    def __init__(self, seconds: float):
        self.at = time.monotonic() + seconds

    def left(self) -> float:
        return max(0.0, self.at - time.monotonic())


class Relay:
    def __init__(self, config: Config, store: Store, upstream, events: EventLog):
        self.config = config
        self.store = store
        self.upstream = upstream
        self.events = events
        self._flights: dict[str, asyncio.Task] = {}
        self._fills: dict[str, asyncio.Task] = {}
        self._epoch = 0                             # goes up when another account signs in or out
        self._refreshed: dict[int, float] = {}      # phone -> when it last forced a refresh
        self._writes: dict[str, asyncio.Task] = {}  # changes on their way to Magister
        self._sent_at: dict[int, list[float]] = {}  # phone -> when it last sent messages

    async def close(self) -> None:
        tasks = [*self._flights.values(), *self._fills.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._writes:            # a change that is on its way gets to finish
            await asyncio.wait(set(self._writes.values()), timeout=15)
        await self.upstream.close()

    def account_changed(self) -> None:
        """Somebody signed in or out. Answers still on their way belong to before: nothing may keep them."""
        self._epoch += 1
        self._flights, self._fills = {}, {}
        self.events.publish("account.changed")

    # ---------------------------------------------------------------- who and what
    def now(self) -> datetime:
        return datetime.fromtimestamp(self.store.clock(), normalize.AMSTERDAM)

    def today(self) -> date:
        return self.now().date()

    def _account(self) -> dict:
        account = self.store.account()
        if account is None:
            raise no_account()
        return account

    def _allowed(self, account: dict, *rights: str, access: str = "Read") -> bool:
        return all(access in account["permissions"].get(right, []) for right in rights)

    def _require(self, capability: str) -> dict:
        account = self._account()
        if not self._allowed(account, *CAPABILITIES[capability]):
            raise not_allowed()
        return account

    def _person(self, account: dict, child: str | None) -> str:
        """Whose schedule and grades: the pupil, or one of a parent's children (the first by default)."""
        ids = [c["id"] for c in account["children"]] or [str(account["person_id"])]
        if child is None:
            return ids[0]
        if child not in ids:
            raise not_found("Dit kind hoort niet bij dit account.")
        return child

    def capabilities(self) -> list[str]:
        account = self.store.account()
        if not account:
            return []
        out = [name for name, rights in CAPABILITIES.items() if self._allowed(account, *rights)]
        if "messages" in out and self._allowed(account, "Berichten", access="Create"):
            out.append("compose")
        return out

    def session(self) -> dict:
        account = self.store.account()
        return {
            "account": account and {
                "name": account["person_name"], "school": account["tenant"].split(".", 1)[0],
                "state": account["state"], "children": account["children"]},
            "capabilities": self.capabilities(),
            "demo": self.config.demo,
            "open": self.config.open,
            "last_event_id": self.store.event_bounds()[1],
            "now": normalize.iso(self.now()),
        }

    # ---------------------------------------------------------------- cache
    async def _cached(self, key: str, ttl: str, fetch: Callable, deadline: Deadline, *, force: bool = False,
                      today_only: bool = False, changed: Callable[[dict, dict], None] | None = None) -> Answer:
        hit = self.store.cache_get(key)
        if hit and not force:
            age = self.store.now() - hit[1]
            same_day = not today_only or normalize.stamp(hit[1]).startswith(self.today().isoformat())
            if 0 <= age < self.config.ttl[ttl] and same_day:
                return Answer(*hit)
        task = self._flights.get(key)
        if task is None:
            task = self._flights[key] = asyncio.get_running_loop().create_task(self._fetch(key, fetch, changed))
            task.add_done_callback(lambda t: self._landed(key, t))
        try:
            payload = await asyncio.wait_for(asyncio.shield(task), deadline.left())
            return Answer(payload, self.store.now())
        except asyncio.TimeoutError:
            error = upstream_timeout()
        except RelayError as e:
            error = e
        if hit and error.stale_ok:
            return Answer(hit[0], hit[1], stale=True)
        raise error

    async def _fetch(self, key: str, fetch: Callable, changed: Callable | None) -> dict:
        epoch = self._epoch
        try:
            payload = await fetch()
        except RelayError:
            raise
        except Exception as e:          # an answer in a shape nobody foresaw: the phone keeps what it had
            log.error("an answer from Magister couldn't be read: %s", place(e))
            raise upstream_changed() from None
        # Not always false (Sonar thinks so): signing in or out changes _epoch while we wait.
        if epoch != self._epoch:  # NOSONAR
            raise unavailable()
        old = self.store.cache_get(key)
        self.store.cache_put(key, payload)
        if old and changed:
            changed(old[0], payload)
        return payload

    def _landed(self, key: str, task: asyncio.Task) -> None:
        if self._flights.get(key) is task:
            del self._flights[key]
        if not task.cancelled():
            task.exception()            # seen, even when every waiting phone has gone

    @staticmethod
    def _envelope(answers: list[Answer]) -> dict:
        return {"updated_at": normalize.stamp(min(a.fetched_at for a in answers)),
                "stale": any(a.stale for a in answers)}

    # ---------------------------------------------------------------- schedule
    async def schedule(self, start: date | None = None, end: date | None = None, child: str | None = None, *,
                       force: bool = False, limit: float = REPLY) -> dict:
        start = start or self.today()
        end = end or start + timedelta(days=6)
        if not 0 <= (end - start).days < MAX_DAYS:
            raise bad_request(f"Vraag 1 tot {MAX_DAYS} dagen tegelijk op.")
        person = self._person(self._require("schedule"), child)
        deadline = Deadline(limit)
        weeks: dict[date, Answer] = {}
        problem = None
        monday = start - timedelta(days=start.weekday())
        while monday <= end:            # whole weeks, so overlapping requests share their cache
            try:
                weeks[monday] = await self._week(person, monday, deadline, force)
            except RelayError as e:
                if not e.stale_ok:
                    raise
                problem = e
            monday += timedelta(days=7)
        if not weeks:
            raise problem
        days = []
        for n in range((end - start).days + 1):
            day = start + timedelta(days=n)
            week = weeks.get(day - timedelta(days=day.weekday()))
            known = week.payload["days"].get(day.isoformat()) if week else None
            days.append({"date": day.isoformat(), "is_today": day == self.today(), "known": week is not None,
                         **(known or {"items": [], "breaks": []})})
        current, upcoming = normalize.now_and_next(days, self.now())
        envelope = self._envelope(list(weeks.values()))
        envelope["stale"] = envelope["stale"] or problem is not None
        return normalize.public({"days": days, "now": normalize.iso(self.now()), "now_id": current,
                                 "next_id": upcoming, **envelope})

    async def _week(self, person: str, monday: date, deadline: Deadline, force: bool) -> Answer:
        sunday = monday + timedelta(days=6)

        async def fetch() -> dict:
            raw = await self.upstream.get("schedule", f"personen/{person}/afspraken",
                                          {"van": monday.isoformat(), "tot": sunday.isoformat()})
            days = normalize.schedule(raw)
            return {"days": {d: v for d, v in days.items() if monday.isoformat() <= d <= sunday.isoformat()}}

        def changed(old: dict, new: dict) -> None:
            for change in schedule_changes(old["days"], new["days"], self.today().isoformat()):
                self.events.publish("schedule.changed", person=person, **change)

        return await self._cached(f"schedule:{person}:{monday}", "schedule", fetch, deadline, force=force,
                                  today_only=True, changed=changed)

    # ---------------------------------------------------------------- grades
    async def grades(self, year: str | None = None, child: str | None = None, *, force: bool = False,
                     limit: float = REPLY) -> dict:
        person = self._person(self._require("grades"), child)
        deadline = Deadline(limit)
        known = await self._cached(f"years:{person}", "years", lambda: self._years(person), deadline)
        rows = known.payload["years"]
        chosen = normalize.current_year(rows, self.today()) if year is None else next(
            (y for y in rows if y["id"] == year), None)
        if chosen is None and year is not None:
            raise not_found("Dit schooljaar staat niet in Magister.")
        if chosen is None:              # a new pupil: no enrolment yet
            return {"years": [], "selected_year": None, "subjects": [], "grades": [], "weights_pending": False,
                    **self._envelope([known])}

        def changed(old: dict, new: dict) -> None:
            fresh, other = grade_changes(old, new)
            for etype, grades in (("grade.new", fresh), ("grade.changed", other)):
                for grade in grades:
                    self.events.publish(etype, person=person, year=chosen["id"], **grade)

        kept = await self._cached(f"grades:{person}:{chosen['id']}", "grades",
                                  lambda: self._grade_list(person, chosen), deadline, force=force, changed=changed)
        key = f"columns:{person}:{chosen['id']}"
        columns = (self.store.cache_get(key) or ({}, 0))[0]
        pending = self._fill_columns(key, person, chosen["id"], kept.payload, columns)
        return normalize.public({"years": rows, "selected_year": chosen["id"],
                                 **normalize.grades(kept.payload, columns), "weights_pending": pending,
                                 **self._envelope([kept])})

    async def _years(self, person: str) -> dict:
        # Without a range Magister gives only the current year. January 1st next year includes it for sure.
        raw = await self.upstream.get("grades", f"leerlingen/{person}/aanmeldingen",
                                      {"begin": "2013-01-01", "einde": f"{self.today().year + 1}-01-01"})
        return {"years": normalize.years(raw)}

    async def _grade_list(self, person: str, year: dict) -> dict:
        return normalize.grade_list(await self.upstream.get(
            "grades", f"personen/{person}/aanmeldingen/{year['id']}/cijfers/cijferoverzichtvooraanmelding",
            {"actievePerioden": "false", "alleenBerekendeKolommen": "false", "alleenPTAKolommen": "false",
             "peildatum": year["_until"]}))

    def _fill_columns(self, key: str, person: str, year: str, kept: dict, columns: dict) -> bool:
        """The overview has no weights, and asking takes one call per grade. So they come in the
        background, newest first, and a `grade.changed` event tells the phone when they are there."""
        old = self.store.now() - COLUMN_TTL
        missing = [str(g["_column"]) for g in kept["grades"] if g["_column"] and g["weight"] is None
                   and columns.get(str(g["_column"]), {"at": -1})["at"] < old]
        if missing and key not in self._fills:
            task = asyncio.get_running_loop().create_task(self._fetch_columns(key, person, year,
                                                                              list(dict.fromkeys(missing))))
            self._fills[key] = task
            task.add_done_callback(lambda t: self._filled(key, t))
        return bool(missing)

    async def _fetch_columns(self, key: str, person: str, year: str, missing: list[str]) -> None:
        epoch, found = self._epoch, False
        for column_id in missing:
            await self.upstream.spare()
            try:
                info = normalize.column(await self.upstream.get(
                    "columns", f"personen/{person}/aanmeldingen/{year}/cijfers/extracijferkolominfo/{column_id}"))
                found = True
            except RelayError as e:
                if e.stale_ok:          # Magister is busy or down: the next /grades starts again from here
                    break
                info = {"weight": None, "description": "", "test_date": None}
            if epoch != self._epoch:
                return
            columns = (self.store.cache_get(key) or ({}, 0))[0]
            self.store.cache_put(key, {**columns, column_id: {**info, "at": self.store.now()}})
        if found and epoch == self._epoch:
            self.events.publish("grade.changed", person=person, year=year, reason="weights")

    def _filled(self, key: str, task: asyncio.Task) -> None:
        if self._fills.get(key) is task:
            del self._fills[key]
        if not task.cancelled() and task.exception():
            log.error("fetching grade weights failed: %s", place(task.exception()))

    # ---------------------------------------------------------------- messages
    async def messages(self, folder: str | None = None, query: str = "", skip: int = 0, count: int = PAGE,
                       since: str | None = None, *, force: bool = False, limit: float = REPLY) -> dict:
        person = self._require("messages")["person_id"]
        deadline = Deadline(limit)

        async def fetch_folders() -> dict:
            return {"folders": normalize.folders(await self.upstream.get("messages", "berichten/mappen/alle"))}

        known = await self._cached(f"folders:{person}", "messages", fetch_folders, deadline, force=force)
        folders = known.payload["folders"]
        chosen = self._folder(folders, folder)

        async def fetch() -> dict:
            params = {"top": str(count), "skip": str(skip)}
            if query:
                params["trefwoorden"] = query
            return {"items": normalize.messages(await self.upstream.follow("messages", chosen["_href"], params))}

        def changed(old: dict, new: dict) -> None:
            for message in new_messages(old["items"], new["items"]):
                self.events.publish("message.new", **message)

        inbox = chosen["id"] == INBOX and not query and skip == 0 and count == PAGE
        listed = await self._cached(f"messages:{person}:{chosen['id']}:{skip}:{count}:{query}", "messages", fetch,
                                    deadline, force=force, changed=changed if inbox else None)
        rows = listed.payload["items"]
        more = len(rows) >= count
        if since is not None:
            newer = next((n for n, m in enumerate(rows) if m["id"] == since), None)
            rows, more = (rows, more) if newer is None else (rows[:newer], False)
        self._add_previews(person, rows)
        return normalize.public({"folders": folders, "folder": chosen["id"], "items": rows, "more": more,
                                 **self._envelope([known, listed])})

    @staticmethod
    def _folder(folders: list[dict], wanted: str | None) -> dict:
        """The folder that was asked for; the inbox, or else the first one, when none was."""
        chosen = next((f for f in folders if f["id"] == (wanted or INBOX)), None)
        if chosen is None and wanted is None and folders:
            chosen = folders[0]
        if chosen is None:
            raise not_found("Deze map staat niet in Magister.")
        return chosen

    def _add_previews(self, person: int, rows: list[dict]) -> None:
        """The list may come without bodies; a message that was opened has one."""
        for row in rows:
            if not row["preview"]:
                opened = self.store.cache_get(f"message:{person}:{row['id']}")
                row["preview"] = normalize.preview(opened[0]["body_markup"]) if opened else ""

    async def _message(self, message_id: str) -> Answer:
        person = self._require("messages")["person_id"]
        row = next((m for _, _, m in self._cached_rows(person, message_id)), None)

        async def fetch() -> dict:
            if row and row["_self"]:
                raw = await self.upstream.follow("messages", row["_self"])
            else:
                raw = await self.upstream.get("messages", f"berichten/berichten/{message_id}")
            message = normalize.message(raw)
            if message["_files"]:
                message["attachments"] = normalize.attachments(
                    await self.upstream.follow("messages", message["_files"]))
            return message

        return await self._cached(f"message:{person}:{message_id}", "message", fetch, Deadline(REPLY))

    async def message(self, message_id: str) -> dict:
        answer = await self._message(message_id)
        return normalize.public({**answer.payload, **self._envelope([answer])})

    def _cached_rows(self, person: int, message_id: str):
        """(cache key, its answer, the row) for every cached list this message is in."""
        for key in self.store.cache_keys(f"messages:{person}:"):
            payload = self.store.cache_get(key)[0]
            for row in payload["items"]:
                if row["id"] == message_id:
                    yield key, payload, row

    async def mark_read(self, message_id: str) -> dict:
        account = self._require("messages")
        if not self._allowed(account, "Berichten", access="Update"):
            raise not_allowed()

        async def write() -> dict:
            await self.upstream.patch("messages", "berichten/berichten", {"berichten": [{
                "berichtId": int(message_id),
                "operations": [{"op": "replace", "path": "/IsGelezen", "value": True}]}]})
            self._mark_cached(account["person_id"], message_id)
            return {"read": True}
        return await self._write(f"read:{message_id}", write)

    async def _write(self, key: str, make: Callable) -> dict:
        """A change at Magister is its own task: a phone that hangs up doesn't cut it in half, and the same change
        asked for twice at once is made once."""
        task = self._writes.get(key)
        if task is None:
            task = self._writes[key] = asyncio.get_running_loop().create_task(make())
            task.add_done_callback(lambda t: (self._writes.pop(key, None), t.cancelled() or t.exception()))
        return await asyncio.shield(task)

    # ---------------------------------------------------------------- writing messages
    def _require_compose(self) -> dict:
        account = self._require("messages")
        if not self._allowed(account, "Berichten", access="Create"):
            raise not_allowed()
        return account

    async def contacts(self, query: str) -> dict:
        self._require_compose()
        raw = await self.upstream.get("contacts", "contacten/personen",
                                      {"q": query, "top": str(CONTACTS), "type": "alle"})
        return {"items": normalize.contacts(raw)}

    async def send_message(self, device_id: int, nonce: str, text: str, to: list[str], subject: str = "",
                           reply_to: str | None = None) -> dict:
        """Send once. The phone's `nonce` names this message: asking again with it never sends a second one."""
        self._require_compose()
        key = f"sent:{device_id}:{nonce}"
        if key not in self._writes and self._was_sent(key):
            return {"sent": True}
        body = await self._letter(text, to, subject, reply_to)
        return await self._write(key, lambda: self._deliver(device_id, key, body))

    def _was_sent(self, key: str) -> bool:
        state = (self.store.kv_get(key) or "").split(" ")[0]
        if state == "unsure":
            raise send_unsure()
        return state == "sent"

    async def _letter(self, text: str, to: list[str], subject: str, reply_to: str | None) -> dict:
        """What Magister wants to get, checked."""
        text, subject = text.replace("\r", "").strip(), " ".join(subject.split())
        if not text or len(text) > MAX_TEXT or len(subject) > MAX_SUBJECT:
            raise bad_request(f"Een bericht heeft 1 tot {MAX_TEXT} tekens en een onderwerp tot {MAX_SUBJECT}.")
        body = {"kopieOntvangers": [], "blindeKopieOntvangers": [], "heeftPrioriteit": False, "bijlagen": [],
                "inhoud": html.escape(text, quote=False).replace("\n", "<br>"), "verzendOptie": "standaard"}
        if reply_to:
            original = (await self._message(reply_to)).payload
            old = original["subject"]
            subject = subject or (old if old.lower().startswith("re:") else f"RE: {old}")[:MAX_SUBJECT]
            if not to and original["_from_id"]:
                to = [str(original["_from_id"])]
            body.update(verzendOptie="beantwoord", gerelateerdBerichtId=int(reply_to))
        to = list(dict.fromkeys(to))
        if not subject or not 0 < len(to) <= MAX_TO:
            raise bad_request(f"Kies 1 tot {MAX_TO} ontvangers en vul een onderwerp in.")
        body.update(onderwerp=subject, ontvangers=[{"id": int(i), "type": "persoon"} for i in to])
        return body

    async def _deliver(self, device_id: int, key: str, body: dict) -> dict:
        if self._was_sent(key):         # by the same request asked twice, while this one was still being checked
            return {"sent": True}
        now = time.monotonic()
        recent = [t for t in self._sent_at.get(device_id, []) if now - t < SEND_WINDOW]
        if len(recent) >= SENDS:
            raise RelayError(429, "slow_down", "Je hebt net veel berichten gestuurd. Wacht even.",
                             retry_after=int(SEND_WINDOW - (now - recent[0])) + 1)
        self._sent_at[device_id] = recent + [now]
        self.store.kv_set(key, f"unsure {self.store.now()}")        # written first, in case we die halfway
        try:
            await self.upstream.post("messages", "berichten/berichten", body)
        except RelayError as e:
            if e.maybe_done:
                raise send_unsure()
            self.store.kv_delete(key)
            raise
        self.store.kv_set(key, f"sent {self.store.now()}")
        account = self.store.account()
        if account:                                                 # "Verzonden" has something new
            self.store.cache_drop(f"messages:{account['person_id']}:")
        return {"sent": True}

    def _mark_cached(self, person: int, message_id: str) -> None:
        """Keep the cached lists right without asking Magister for them again."""
        was_unread = set()
        for key, payload, row in list(self._cached_rows(person, message_id)):
            if row["unread"]:
                row["unread"] = False
                was_unread.add(key.split(":")[2])
                self._rewrite(key, payload)
        folders = self.store.cache_get(f"folders:{person}")
        if folders and was_unread:
            for folder in folders[0]["folders"]:
                if folder["id"] in was_unread:
                    folder["unread"] = max(0, folder["unread"] - 1)
            self._rewrite(f"folders:{person}", folders[0])
        opened = self.store.cache_get(f"message:{person}:{message_id}")
        if opened:
            self._rewrite(f"message:{person}:{message_id}", {**opened[0], "unread": False})

    def _rewrite(self, key: str, payload: dict) -> None:
        """Correct a cached answer; it stays as old as it was. One that made room for others meanwhile stays away."""
        kept = self.store.cache_get(key)
        if kept:
            self.store.cache_put(key, payload, kept[1])

    async def attachment(self, message_id: str, attachment_id: str):
        """(attachment, an open download). The size cap is checked again while streaming."""
        message = (await self._message(message_id)).payload
        return self._download(message["attachments"], attachment_id)

    def _download(self, attachments: list[dict], attachment_id: str):
        found = next((a for a in attachments if a["id"] == attachment_id), None)
        if found is None:
            raise not_found("Deze bijlage staat hier niet bij.")
        if found["size"] > MAX_FILE:
            raise too_big()
        return found, self.upstream.download("files", found["_href"])

    # ---------------------------------------------------------------- assignments
    async def assignments(self, start: date | None = None, end: date | None = None, child: str | None = None, *,
                          force: bool = False, limit: float = REPLY) -> dict:
        start = start or self.today() - timedelta(days=ASSIGNMENT_PAST)
        end = end or start + timedelta(days=MAX_DAYS - 1)
        if not 0 <= (end - start).days < MAX_DAYS:
            raise bad_request(f"Vraag 1 tot {MAX_DAYS} dagen tegelijk op.")
        person = self._person(self._require("assignments"), child)
        deadline = Deadline(limit)

        async def fetch() -> dict:
            raw = await self.upstream.get("assignments", f"personen/{person}/opdrachten",
                                          {"startdatum": start.isoformat(), "einddatum": end.isoformat()})
            return {"items": normalize.assignments(raw)}

        answer = await self._cached(f"assignments:{person}:{start}:{end}", "assignments", fetch, deadline, force=force)
        return normalize.public({"items": answer.payload["items"], **self._envelope([answer])})

    # ---------------------------------------------------------------- study guides and projects
    async def _study_list(self, person: str, deadline: Deadline, *, force: bool = False) -> Answer:
        day = self.today().isoformat()

        async def fetch() -> dict:
            guides = await self.upstream.get("studies", f"leerlingen/{person}/studiewijzers", {"peildatum": day})
            projects = await self.upstream.get("studies", f"leerlingen/{person}/projecten", {"peildatum": day})
            return {"items": normalize.study_items(guides, "studiewijzer")
                             + normalize.study_items(projects, "project")}

        return await self._cached(f"studies:{person}:{day}", "studies", fetch, deadline, force=force)

    async def study_guides(self, child: str | None = None, *, force: bool = False, limit: float = REPLY) -> dict:
        person = self._person(self._require("studies"), child)
        deadline = Deadline(limit)
        answer = await self._study_list(person, deadline, force=force)
        items = sorted(answer.payload["items"], key=lambda s: ((s["to"] or ""), s["title"], s["id"]))
        return normalize.public({"items": items, **self._envelope([answer])})

    async def study_guide(self, guide_id: str, child: str | None = None, *, limit: float = REPLY) -> dict:
        person = self._person(self._require("studies"), child)
        deadline = Deadline(limit)
        known = await self._study_list(person, deadline)
        item = next((s for s in known.payload["items"] if s["id"] == guide_id), None)
        if item is None:
            raise not_found("Deze studiewijzer staat niet in je lijst.")

        async def fetch() -> dict:
            raw = await self.upstream.follow("studies", item["_href"])
            return normalize.study_detail(raw, item)

        answer = await self._cached(f"study:{person}:{item['kind']}:{guide_id}", "study", fetch, deadline)
        return normalize.public({**answer.payload, **self._envelope([known, answer])})

    async def _section(self, guide_id: str, section_id: str, child: str | None) -> Answer:
        person = self._person(self._require("studies"), child)
        deadline = Deadline(REPLY)
        known = await self._study_list(person, deadline)
        item = next((s for s in known.payload["items"] if s["id"] == guide_id), None)
        if item is None:
            raise not_found("Deze studiewijzer staat niet in je lijst.")

        async def fetch_guide() -> dict:
            return normalize.study_detail(await self.upstream.follow("studies", item["_href"]), item)

        guide = await self._cached(f"study:{person}:{item['kind']}:{guide_id}", "study", fetch_guide, deadline)
        section = next((s for s in guide.payload["sections"] if s["id"] == section_id), None)
        if section is None:
            raise not_found("Dit onderdeel staat niet in deze studiewijzer.")

        async def fetch() -> dict:
            raw = await self.upstream.follow("studies", section["_href"], {"gebruikMappenStructuur": "true"})
            return normalize.section_detail(raw, section)

        return await self._cached(f"section:{person}:{item['kind']}:{guide_id}:{section_id}", "study", fetch, deadline)

    async def study_section(self, guide_id: str, section_id: str, child: str | None = None) -> dict:
        answer = await self._section(guide_id, section_id, child)
        return normalize.public({**answer.payload, **self._envelope([answer])})

    async def study_attachment(self, guide_id: str, section_id: str, attachment_id: str, child: str | None = None):
        answer = await self._section(guide_id, section_id, child)
        return self._download(answer.payload["attachments"], attachment_id)

    # ---------------------------------------------------------------- activities
    async def _activity_list(self, person: str, deadline: Deadline, *, force: bool = False) -> Answer:
        async def fetch() -> dict:
            raw = await self.upstream.get("activities", f"personen/{person}/activiteiten")
            return {"items": normalize.activities(raw, self.now())}

        return await self._cached(f"activities:{person}", "activities", fetch, deadline, force=force)

    async def activities(self, child: str | None = None, *, force: bool = False, limit: float = REPLY) -> dict:
        person = self._person(self._require("activities"), child)
        deadline = Deadline(limit)
        answer = await self._activity_list(person, deadline, force=force)
        return normalize.public({"items": answer.payload["items"], **self._envelope([answer])})

    async def _activity_detail(self, person: str, activity_id: str, deadline: Deadline, *,
                               force: bool = False) -> tuple[dict, Answer]:
        known = await self._activity_list(person, deadline, force=force)
        item = next((a for a in known.payload["items"] if a["id"] == activity_id), None)
        if item is None:
            raise not_found("Deze activiteit staat niet in je lijst.")
        if not item["_self"]:
            raise not_found("Deze activiteit heeft geen onderdelen.")

        async def fetch() -> dict:
            raw = await self.upstream.follow("activities", item["_self"] + "/onderdelen")
            return {**item, "elements": normalize.activity_elements(raw)}

        answer = await self._cached(f"activity:{person}:{activity_id}", "activity", fetch, deadline, force=force)
        return answer.payload, answer

    async def activity(self, activity_id: str, child: str | None = None, *, limit: float = REPLY) -> dict:
        person = self._person(self._require("activities"), child)
        deadline = Deadline(limit)
        payload, answer = await self._activity_detail(person, activity_id, deadline)
        return normalize.public({**payload, **self._envelope([answer])})

    async def activity_signup(self, activity_id: str, element_id: str, subscribe: bool, child: str | None = None,
                              *, limit: float = REPLY) -> dict:
        account = self._require("activities")
        person = self._person(account, child)
        payload, _ = await self._activity_detail(person, activity_id, Deadline(limit), force=True)
        element = next((e for e in payload["elements"] if e["id"] == element_id), None)
        if element is None:
            raise not_found("Dit onderdeel hoort niet bij deze activiteit.")
        if element["subscribed"] == subscribe:
            return {"subscribed": subscribe}
        if subscribe and not element["can_subscribe"]:
            raise RelayError(409, "signup_closed", "Inschrijven voor dit onderdeel kan nu niet.")
        if not subscribe and element["required"]:
            raise RelayError(409, "signup_required", "Voor dit onderdeel ben je verplicht ingeschreven.")

        async def write() -> dict:
            link = relative(element["_subscribe"], account["api_base"])
            try:
                if subscribe:
                    await self.upstream.post("activities", link, {
                        "persoonId": int(person), "activiteitId": int(activity_id), "onderdeelId": int(element_id)})
                else:
                    await self.upstream.delete("activities", link)
            finally:                # also after a failure: it may have happened all the same
                self.store.cache_drop(f"activity:{person}:{activity_id}")
                self.store.cache_drop(f"activities:{person}")
            return {"subscribed": subscribe}
        return await self._write(f"signup:{person}:{element_id}:{subscribe}", write)

    # ---------------------------------------------------------------- absences
    async def absences(self, start: date | None = None, end: date | None = None, child: str | None = None, *,
                       force: bool = False, limit: float = REPLY) -> dict:
        start = start or self.today() - timedelta(days=ABSENCE_PAST)
        end = end or self.today()
        if not 0 <= (end - start).days < MAX_DAYS:
            raise bad_request(f"Vraag 1 tot {MAX_DAYS} dagen tegelijk op.")
        person = self._person(self._require("absences"), child)
        deadline = Deadline(limit)

        async def fetch() -> dict:
            raw = await self.upstream.get("absences", f"personen/{person}/absenties",
                                          {"van": start.isoformat(), "tot": end.isoformat()})
            return {"items": normalize.absences(raw)}

        answer = await self._cached(f"absences:{person}:{start}:{end}", "absences", fetch, deadline, force=force)
        return normalize.public({"items": answer.payload["items"], **self._envelope([answer])})

    # ---------------------------------------------------------------- keeping up to date
    async def refresh(self, device_id: int, resources: list[str]) -> dict:
        """The phone's "Alles verversen"."""
        self._account()
        last = self._refreshed.get(device_id)
        if last is not None and time.monotonic() - last < REFRESH_EVERY:
            raise RelayError(429, "slow_down", "Net al ververst. Wacht even.", retry_after=REFRESH_EVERY)
        self._refreshed[device_id] = time.monotonic()
        return await self._update(resources, REPLY)

    async def _update(self, resources: list[str], limit: float) -> dict:
        """Fetch the hot lists now; finding news in them publishes the events."""
        wanted = [r for r in resources if r in self.capabilities()]
        results = await asyncio.gather(*(self._hot(r, limit) for r in wanted), return_exceptions=True)
        failed = {}
        for resource, result in zip(wanted, results, strict=True):
            if isinstance(result, RelayError):
                failed[resource] = result.as_dict()["error"]
            elif isinstance(result, BaseException):
                raise result
            elif result:
                failed[resource] = {"code": "stale", "message": "Magister gaf geen nieuw antwoord."}
        return {"refreshed": [r for r in wanted if r not in failed], "failed": failed}

    async def _hot(self, resource: str, limit: float) -> bool:
        """True when only an old answer could be had."""
        if resource == "messages":
            return (await self.messages(force=True, limit=limit))["stale"]
        fetch = {"schedule": self.schedule, "grades": self.grades, "assignments": self.assignments,
                 "studies": self.study_guides, "activities": self.activities, "absences": self.absences}[resource]
        stale, deadline = False, Deadline(limit)        # one for all children: the phone waits no longer for two
        for child in [c["id"] for c in self._account()["children"]] or [None]:
            stale = (await fetch(child=child, force=True, limit=deadline.left()))["stale"] or stale
        return stale

    async def poll_once(self) -> bool:
        """One background round. False when nobody is looking or nobody is signed in."""
        self.store.sweep()
        account = self.store.account()
        if account is None or account["state"] == "needs_login" or not self.store.seen_since(ACTIVE):
            return False
        person = account["person_id"]
        try:
            profile = await self._cached(
                f"account:{person}", "account",
                lambda: load_profile(lambda path, params: self.upstream.get("account", path, params)), Deadline(BACKGROUND))
            if not profile.stale and profile.payload["person_id"] == person:
                self.store.save_profile(profile.payload["name"], profile.payload["children"],
                                        profile.payload["permissions"])
        except RelayError as e:
            log.info("background: account not refreshed (%s)", e.code)
        await self.look_for_news()
        return True

    async def look_for_news(self) -> None:
        for resource, error in (await self._update(list(HOT), BACKGROUND))["failed"].items():
            log.info("background: %s not refreshed (%s)", resource, error["code"])

    async def poll(self) -> None:
        while True:
            await asyncio.sleep(self.config.poll_seconds)
            try:
                await self.poll_once()
            except Exception as e:
                log.error("background refresh failed: %s", place(e))


def send_unsure() -> RelayError:
    return RelayError(409, "send_unsure", "Niet zeker of je bericht verstuurd is. Kijk in Verzonden items voordat je "
                                          "het opnieuw stuurt.")


def too_big() -> RelayError:
    return RelayError(413, "too_big", f"Deze bijlage is groter dan {MAX_FILE // (1024 * 1024)} MB.")
