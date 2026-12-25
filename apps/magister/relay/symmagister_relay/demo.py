"""A made-up school, so the phone app can be built and tested with no Magister account.

`python -m symmagister_relay --demo` serves one pupil with a timetable around today, two school
years of grades and an inbox. DemoSchool answers with *raw Magister-shaped* JSON, so the demo
runs through the same normalisers, cache and events as a real account; the tests put the same
school behind HTTP (tests/fixtures/fake_magister.py). Everything here is invented.
"""

from __future__ import annotations

import json
import struct
import time
import zlib
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

from .errors import not_found
from .magister import load_profile, relative
from .normalize import AMSTERDAM, number
from .store import Store

PAIR_CODE = "246810"        # the demo's pairing code never changes and never runs out
PERSON = 31001
TENANT = "demo.magister.net"
API_BASE = f"https://{TENANT}/api/"
RIGHTS = {"Afspraken": ["Read"], "Aanmeldingen": ["Read"], "Cijfers": ["Read"], "Berichten": ["Read", "Update"],
          "Studiewijzers": ["Read"], "Activiteiten": ["Read"], "EloOpdracht": ["Read"]}

PERIODS = {1: ("08:30", "09:20"), 2: ("09:20", "10:10"), 3: ("10:30", "11:20"), 4: ("11:20", "12:10"),
           5: ("12:40", "13:30"), 6: ("13:30", "14:20"), 7: ("14:35", "15:25")}
# id: (short, name, teacher, room)
SUBJECTS = {
    1: ("ne", "Nederlands", "M. van Dijk", "B104"),
    2: ("en", "Engels", "S. Patel", "B112"),
    3: ("wisb", "Wiskunde B", "J. Kuipers", "C201"),
    4: ("na", "Natuurkunde", "R. Bakker", "L003"),
    5: ("gs", "Geschiedenis", "F. Yilmaz", "B009"),
    6: ("in", "Informatica", "T. de Boer", "C115"),
    7: ("lo", "Lichamelijke opvoeding", "K. Visser", "Gymzaal"),
}
# Monday to Friday: {period: subject}
TIMETABLE = [
    {1: 3, 2: 3, 3: 1, 4: 2, 5: 4},
    {2: 5, 3: 6, 4: 6, 5: 1, 6: 3},
    {1: 2, 2: 4, 3: 4, 4: 7, 5: 7, 7: 5},
    {1: 1, 2: 3, 3: 2, 5: 6, 6: 4},
    {2: 5, 3: 3, 4: 1, 5: 2},
]
NONE, HOMEWORK, TEST, ORAL, INFORMATION = 0, 1, 2, 5, 6
PLANNED, CHANGED, CANCELLED = 1, 3, 4
# (weekday, period): changes to that lesson, every week
SPECIAL = {
    (0, 3): {"InfoType": HOMEWORK, "Inhoud": "<p>Lees hoofdstuk 4 en maak <b>opdracht 1 t/m 6</b>.</p>"},
    (0, 5): {"Status": CANCELLED},
    (1, 2): {"InfoType": HOMEWORK, "Inhoud": "Leren: &sect; 3.2 De Gouden Eeuw", "Afgerond": True},
    (1, 6): {"InfoType": TEST, "Inhoud": "<p>Proefwerk H3: afgeleide functies</p><p>Rekenmachine toegestaan.</p>"},
    (2, 1): {"InfoType": ORAL, "Inhoud": "Presentatie van je boek, 5 minuten"},
    (2, 7): {"Status": CHANGED, "Lokatie": "Aula"},
    (3, 2): {"InfoType": HOMEWORK, "Inhoud": "<ul><li>Opgave 24</li><li>Opgave 25a</li><li>Opgave 27</li></ul>"},
    (3, 6): {"InfoType": INFORMATION, "Inhoud": "Neem je labjas mee."},
    (4, 4): {"Status": CHANGED, "Docenten": "P. Jansen"},
}
# subject: [(grade, weight, days ago, period, description, extra)]
GRADES = {
    1: [("6,8", 1, 12, 2, "Leesverslag", {}), ("7,4", 3, 45, 1, "Proefwerk grammatica", {}),
        ("5,9", 2, 78, 1, "Betoog", {})],
    2: [("8,1", 2, 5, 2, "Luistertoets", {}), ("7,7", 1, 33, 1, "Woordjes unit 3", {}),
        ("8,6", 3, 70, 1, "Proefwerk unit 1-2", {})],
    3: [("7,5", 3, 2, 2, "Proefwerk H2", {}), ("4,8", 1, 27, 2, "SO rekenregels", {"IsVoldoende": False}),
        ("6,3", 3, 61, 1, "Proefwerk H1", {})],
    4: [("5,4", 3, 9, 2, "Proefwerk krachten", {"IsVoldoende": False}), ("6,9", 1, 40, 1, "Practicum veerconstante", {}),
        ("7,2", 1, 66, 1, "SO eenheden", {"TeltMee": False})],
    5: [("7,0", 2, 16, 2, "Werkstuk VOC", {}), ("6,1", 3, 58, 1, "Proefwerk H1", {}),
        ("", 1, 1, 2, "Toets bronnen", {"Inhalen": True})],
    6: [("9,2", 2, 20, 2, "Project webpagina", {}), ("V", 0, 55, 1, "Logboek", {"TeltMee": False})],
}
OLD_GRADES = {1: "6,7", 2: "7,9", 3: "6,4", 4: "6,0", 5: "7,1", 6: "8,3"}

INBOX, SENT = 1, 2
FOLDERS = {INBOX: "Postvak IN", SENT: "Verzonden items", 3: "Verwijderde items"}
FILES = {8101: "inpaklijst.txt", 8102: "plattegrond.png"}
PACKING = "Inpaklijst museumdag\r\n\r\n- lunchpakket\r\n- schoolpas\r\n- pen en papier\r\n"
# (id, folder, from, subject, hours ago, unread, attachments, body)
MESSAGES = [
    (9012, INBOX, "F. Yilmaz", "Museumdag donderdag", 3, True, [8101, 8102],
     "<p>Beste allemaal,</p><p>Donderdag gaan we naar het <b>stadsmuseum</b>. Verzamelen om <u>8.45 uur</u> bij de "
     "hoofdingang.</p><ul><li>neem je schoolpas mee</li><li>zorg voor een lunchpakket</li></ul>"
     '<p>Meer weten? Kijk op <a href="https://example.org/museum">de site van het museum</a>.</p>'
     "<script>alert('dit hoort de telefoon nooit te zien')</script><p>Groet,<br>F. Yilmaz</p>"),
    (9011, INBOX, "Roostermaker", "Roosterwijziging", 8, True, [],
     "<table><tr><th>Dag</th><th>Uur</th><th>Wijziging</th></tr><tr><td>maandag</td><td>5</td><td>natuurkunde vervalt"
     "</td></tr><tr><td>woensdag</td><td>7</td><td>geschiedenis in de aula</td></tr></table>"),
    (9010, INBOX, "J. Kuipers", "Uitleguur wiskunde B", 26, True, [],
     "<p>Wie moeite heeft met de kettingregel: dinsdag het 7e uur zit ik in C201. Succes! \U0001f340</p>"),
    (9009, INBOX, "Mediatheek", "Boek bijna te laat", 49, False, [],
     "<p>Het boek <i>De ontdekking van de hemel</i> moet over drie dagen terug.</p>"),
    (9008, INBOX, "M. van Dijk", "Leesverslag nagekeken", 75, False, [], "<p>De cijfers staan in Magister.</p>"),
    (9007, INBOX, "Conci\u00ebrge", "Gevonden voorwerpen", 98, False, [],
     "<div>Er liggen weer veel jassen en \u00e9\u00e9n linkerschoen bij de balie.</div>"),
    (9006, INBOX, "T. de Boer", "Project webpagina", 122, False, [],
     "<p>Lever je map in als zip. Bekijk ook deze voorbeelden:</p><ol><li>een portfolio</li><li>een quiz</li></ol>"),
    (9005, INBOX, "Leerlingenraad", "Schoolfeest: wie helpt er mee?", 170, False, [],
     "<p>We zoeken nog mensen voor de garderobe en de muziek.</p>"),
    (9004, INBOX, "S. Patel", "Listening test", 220, False, [], "<p>Bring your own headphones, please.</p>"),
    (9003, INBOX, "Mentor", "Voortgangsgesprek", 290, False, [],
     "<p>Je gesprek is in lokaal B009. Je ouders zijn ook welkom.</p>"),
    (9002, INBOX, "K. Visser", "Buitenles", 400, False, [], "<p>Bij droog weer zijn we buiten. Neem een jas mee.</p>"),
    (9001, INBOX, "Administratie", "Welkom in het nieuwe schooljaar", 900, False, [],
     "<p>Je vindt hier je rooster, cijfers en berichten.</p>"),
    (9102, SENT, "Sam de Vries", "Vraag over opgave 27", 30, False, [], "<p>Moet 27c ook?</p>"),
    (9101, SENT, "Sam de Vries", "Afspraak mentor", 300, False, [], "<p>Dinsdag kan ik na het zesde uur.</p>"),
]


def _utc(moment: datetime) -> str:
    """As .NET writes it: UTC with seven decimals."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ".0000000Z"


def _png(width: int = 240, height: int = 160) -> bytes:
    """A small floor plan: rooms along a corridor."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            wall = x % 60 < 2 or y in (0, 1, 60, 61, 98, 99, height - 1)
            rows += b"\x20\x30\x50" if wall and not (61 < y < 98 and x > 2) else b"\xf0\xf0\xe8"

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


class DemoSchool:
    """respond(method, path, params, body) -> (status, JSON-able answer). Paths are relative to /api/."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.rights = {name: list(access) for name, access in RIGHTS.items()}
        self.children: list[tuple[int, str]] = []       # a parent account when not empty
        self.special = {key: dict(value) for key, value in SPECIAL.items()}
        self.grades = {subject: list(rows) for subject, rows in GRADES.items()}
        self.messages = [list(m) for m in MESSAGES]
        self.started = datetime.fromtimestamp(clock(), AMSTERDAM)
        self.files = {8101: ("text/plain", PACKING.encode()), 8102: ("image/png", _png())}

    def _today(self) -> date:
        return datetime.fromtimestamp(self.clock(), AMSTERDAM).date()

    def respond(self, method: str, path: str, params: dict, body: dict | None = None) -> tuple[int, object]:
        parts = path.strip("/").split("/")
        match (method, *parts):
            case "GET", "account":
                return 200, self._account()
            case "GET", "personen", _, "kinderen":
                return 200, {"Items": [{"Id": i, "Roepnaam": n, "Achternaam": "de Vries", "ZichtbaarVoorOuder": True}
                                       for i, n in self.children]}
            case "GET", "personen", person, "afspraken" if self._knows(person):
                return 200, self._schedule(date.fromisoformat(params["van"]), date.fromisoformat(params["tot"]))
            case "GET", "leerlingen", person, "aanmeldingen" if self._knows(person):
                return 200, {"items": self._years()}
            case "GET", "personen", person, "aanmeldingen", year, "cijfers", "cijferoverzichtvooraanmelding" \
                    if self._knows(person):
                return 200, {"Items": self._grades(int(year))}
            case "GET", "personen", person, "aanmeldingen", year, "cijfers", "extracijferkolominfo", column \
                    if self._knows(person):
                return self._column(int(year), int(column))
            case "GET", "berichten", "mappen", "alle":
                return 200, {"items": [self._folder(f) for f in FOLDERS]}
            case "GET", "berichten", "mappen", folder, "berichten":
                return 200, {"items": self._messages(int(folder), params)}
            case "GET", "berichten", "berichten", message:
                return self._message(int(message))
            case "GET", "berichten", "berichten", message, "bijlagen":
                return self._files(int(message))
            case "PATCH", "berichten", "berichten":
                return self._patch(body or {})
        return 404, {"Message": "Niet gevonden"}

    def _knows(self, person: str) -> bool:
        return int(person) in ([i for i, _ in self.children] or [PERSON])

    def _account(self) -> dict:
        rights = {**self.rights, **({"Kinderen": ["Read"]} if self.children else {})}
        return {"UuId": "00000000-0000-4000-8000-000000031001",
                "Persoon": {"Id": PERSON, "Roepnaam": "Sam", "Tussenvoegsel": "de", "Achternaam": "Vries",
                            "Voorletters": "S."},
                "Groep": [{"Naam": "Ouder" if self.children else "Leerling",
                           "Privileges": [{"Naam": n, "AccessType": a} for n, a in rights.items()]}]}

    # ---------------------------------------------------------------- schedule
    def _schedule(self, start: date, end: date) -> dict:
        rows = []
        for n in range((end - start).days + 1):
            day = start + timedelta(days=n)
            if day.weekday() < 5:
                rows += [self._lesson(day, period, subject) for period, subject in TIMETABLE[day.weekday()].items()]
        return {"Items": rows, "TotalCount": len(rows), "Links": []}

    def _lesson(self, day: date, period: int, subject: int) -> dict:
        short, name, teacher, room = SUBJECTS[subject]
        start, end = (datetime.fromisoformat(f"{day}T{t}").replace(tzinfo=AMSTERDAM) for t in PERIODS[period])
        lesson_id = day.toordinal() * 10 + period
        extra = dict(self.special.get((day.weekday(), period), {}))
        teacher = extra.pop("Docenten", teacher)
        return {
            "Id": lesson_id, "Start": _utc(start), "Einde": _utc(end), "LesuurVan": period, "LesuurTotMet": period,
            "DuurtHeleDag": False, "Omschrijving": f"{short} - {teacher.split()[-1][:3].lower()} - 5v2",
            "Lokatie": room, "Status": PLANNED, "Type": 13, "InfoType": NONE, "Inhoud": None, "Opmerking": None,
            "Afgerond": False, "HeeftBijlagen": False,
            "Vakken": [{"Id": subject, "Naam": name.lower() if subject != 3 else "wiskunde B"}],
            "Docenten": [{"Id": 500 + subject, "Naam": teacher, "Docentcode": teacher.split()[-1][:3].upper()}],
            "Lokalen": [{"Naam": room}],
            "Links": [{"Rel": "Self", "Href": f"/api/personen/{PERSON}/afspraken/{lesson_id}"}], **extra}

    # ---------------------------------------------------------------- grades
    def _year_start(self) -> int:
        today = self._today()
        return today.year if today.month >= 8 else today.year - 1

    def _years(self) -> list[dict]:
        first = self._year_start()
        return [{"id": 7000 + y, "begin": f"{y}-08-01", "einde": f"{y + 1}-07-31", "isHoofdAanmelding": True,
                 "groep": {"id": y, "code": group, "omschrijving": group},
                 "studie": {"id": 1, "code": study, "omschrijving": "Vwo"},
                 "lesperiode": {"code": f"{y % 100:02d}{(y + 1) % 100:02d}"}}
                for y, group, study in ((first, "5v2", "V5"), (first - 1, "4v1", "V4"))]

    def _rows(self, year: int) -> list[tuple[int, int, tuple]]:
        """(column id, subject, grade) for a school year."""
        if year == 7000 + self._year_start():
            grades = self.grades
        elif year == 7000 + self._year_start() - 1:
            grades = {s: [(g, 1, 400 + s, 4, "Eindcijfer", {})] for s, g in OLD_GRADES.items()}
        else:
            return []
        return [(year * 1000 + subject * 100 + len(rows) - n, subject, row)
                for subject, rows in grades.items() for n, row in enumerate(rows)]

    def _grades(self, year: int) -> list[dict]:
        out = [self._grade(column, subject, row) for column, subject, row in self._rows(year)]
        for subject in {s for _, s, _ in self._rows(year)}:
            rows = [r for _, s, r in self._rows(year) if s == subject and number(r[0]) and r[5].get("TeltMee", True)]
            weights = sum(r[1] for r in rows)
            if weights:
                mean = sum(number(r[0]) * r[1] for r in rows) / weights
                out.append(self._grade(year * 1000 + subject * 100 + 99, subject,
                                       (f"{mean:.1f}".replace(".", ","), 0, min(r[2] for r in rows), 4, "Gemiddelde", {}), 2))
        return out

    def _grade(self, column: int, subject: int, row: tuple, sort: int = 1) -> dict:
        value, _, days, period, description, extra = row
        short, name, teacher, _ = SUBJECTS[subject]
        return {"CijferId": column * 10 + 1, "CijferStr": value, "IsVoldoende": True, "IngevoerdDoor": teacher,
                "DatumIngevoerd": _utc(self.started - timedelta(days=days)), "Inhalen": False, "Vrijstelling": False,
                "TeltMee": True, "Docent": teacher, "VakOntheffing": False, "VakVrijstelling": False,
                "CijferPeriode": {"Id": period, "Naam": f"P{period}", "VolgNummer": period},
                "Vak": {"Id": subject, "Afkorting": short, "Omschrijving": name, "Volgnr": subject},
                "CijferKolom": {"Id": column, "KolomNaam": f"T{column % 100}", "KolomNummer": str(column % 100),
                                "KolomVolgNummer": str(column % 100), "KolomKop": f"T{column % 100}",
                                "KolomOmschrijving": None if sort == 1 else description, "KolomSoort": sort,
                                "IsHerkansingKolom": False, "IsPTAKolom": False},
                **extra}

    def _column(self, year: int, column: int) -> tuple[int, object]:
        row = next((r for c, _, r in self._rows(year) if c == column), None)
        if row is None:
            return 404, {"Message": "Niet gevonden"}
        return 200, {"KolomOmschrijving": f"T{column % 100}", "WerkInformatieOmschrijving": row[4], "Weging": row[1],
                     "InvoerDatum": None, "WerkinformatieDatumIngevoerd": _utc(self.started - timedelta(days=row[2] + 4))}

    # ---------------------------------------------------------------- messages
    def _folder(self, folder: int) -> dict:
        return {"id": folder, "naam": FOLDERS[folder], "bovenliggendeId": 0,
                "aantalOngelezen": sum(1 for m in self.messages if m[1] == folder and m[5]),
                "links": {"berichten": {"href": f"/api/berichten/mappen/{folder}/berichten"}}}

    def _summary(self, message: list) -> dict:
        number_, folder, sender, subject, hours, unread, files, _ = message
        links = {"self": {"href": f"/api/berichten/berichten/{number_}"},
                 "map": {"href": f"/api/berichten/mappen/{folder}"}}
        if files:
            links["bijlagen"] = {"href": f"/api/berichten/berichten/{number_}/bijlagen"}
        return {"id": number_, "onderwerp": subject, "mapId": folder, "afzender": {"id": 1, "naam": sender},
                "heeftPrioriteit": False, "heeftBijlagen": bool(files), "isGelezen": not unread,
                "verzondenOp": _utc(self.started - timedelta(hours=hours)), "links": links}

    def _messages(self, folder: int, params: dict) -> list[dict]:
        query = params.get("trefwoorden", "").lower()
        rows = sorted((m for m in self.messages if m[1] == folder), key=lambda m: m[4])
        rows = [m for m in rows if query in (m[3] + m[2] + m[7]).lower()]
        skip = int(params.get("skip", 0))
        return [self._summary(m) for m in rows[skip:skip + int(params.get("top", 15))]]

    def _find(self, number_: int) -> list | None:
        return next((m for m in self.messages if m[0] == number_), None)

    def _message(self, number_: int) -> tuple[int, object]:
        message = self._find(number_)
        if message is None:
            return 404, {"Message": "Niet gevonden"}
        to = "Sam de Vries" if message[1] == INBOX else "J. Kuipers"
        return 200, {**self._summary(message), "inhoud": message[7], "kopieOntvangers": [],
                     "ontvangers": [{"id": 1, "weergavenaam": to, "type": "persoon"}]}

    def _files(self, number_: int) -> tuple[int, object]:
        message = self._find(number_)
        if message is None:
            return 404, {"Message": "Niet gevonden"}
        return 200, {"items": [{"id": i, "naam": FILES[i], "contentType": self.files[i][0],
                                "grootte": len(self.files[i][1]),
                                "links": {"download": {"href": f"/api/berichten/bijlagen/{i}/download"}}}
                               for i in message[6]]}

    def _patch(self, body: dict) -> tuple[int, object]:
        for change in body.get("berichten", []):
            message = self._find(change["berichtId"])
            if message is None:
                return 404, {"Message": "Niet gevonden"}
            for step in change["operations"]:
                if step["path"] == "/IsGelezen":
                    message[5] = not step["value"]
        return 204, None


class DemoUpstream:
    """DemoSchool with the methods of magister.Magister."""

    def __init__(self, school: DemoSchool):
        self.school = school

    async def close(self) -> None:
        """Nothing is open."""

    async def spare(self) -> None:
        """The demo has no rate limit."""

    async def get(self, lane: str, path: str, params: dict | None = None):
        status, answer = self.school.respond("GET", path, params or {})
        if status == 404:
            raise not_found("Dit staat niet (meer) in Magister.")
        return json.loads(json.dumps(answer))

    async def follow(self, lane: str, link: str | None, params: dict | None = None):
        return await self.get(lane, relative(link, API_BASE), params)

    async def patch(self, lane: str, path: str, body: dict) -> None:
        if self.school.respond("PATCH", path, {}, body)[0] == 404:
            raise not_found("Dit staat niet (meer) in Magister.")

    @asynccontextmanager
    async def download(self, lane: str, link: str | None):
        data = self.school.files[int(relative(link, API_BASE).split("/")[2])][1]

        async def chunks():
            yield data
        yield len(data), chunks()


async def sign_in(store: Store, upstream: DemoUpstream) -> None:
    """The demo's pupil is always signed in."""
    profile = await load_profile(lambda path, params: upstream.get("account", path, params))
    store.save_account(tenant=TENANT, api_base=API_BASE, person_id=profile["person_id"], person_name=profile["name"],
                       children=profile["children"], permissions=profile["permissions"], access_token="demo",
                       refresh_token="demo", expires_at=int(store.clock()) + 10 * 365 * 86400)
