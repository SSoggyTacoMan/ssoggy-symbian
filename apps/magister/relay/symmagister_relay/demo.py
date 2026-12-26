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

from .errors import not_found, upstream_changed
from .magister import load_profile, relative
from .normalize import AMSTERDAM, number
from .store import Store

PAIR_CODE = "246810"        # the demo's pairing code never changes and never runs out
PERSON = 31001
TENANT = "demo.magister.net"
API_BASE = f"https://{TENANT}/api/"
RIGHTS = {"Afspraken": ["Read"], "Aanmeldingen": ["Read"], "Cijfers": ["Read"],
          "Berichten": ["Read", "Update", "Create"], "Studiewijzers": ["Read"], "Activiteiten": ["Read"],
          "EloOpdracht": ["Read"], "Absenties": ["Read"]}
# who can be written to: id, roepnaam, achternaam, code
CONTACTS = [(601, "Marieke", "van Dijk", "VDK"), (602, "Sunil", "Patel", "PAT"), (603, "Joris", "Kuipers", "KUI"),
            (604, "Ruben", "Bakker", "BAK"), (605, "Feyza", "Yilmaz", "YIL"), (606, "Tim", "de Boer", "BOE")]
SENDER_ID = 600          # anybody who isn't in CONTACTS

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

INBOX, SENT, DELETED = 1, 2, 3
FOLDERS = {INBOX: "Postvak IN", SENT: "Verzonden items", DELETED: "Verwijderde items"}
FILES = {8101: "inpaklijst.txt", 8102: "plattegrond.png", 8801: "samenvatting.txt"}
SUMMARY = "Samenvatting hoofdstuk 4\r\n\r\n- de Gouden Eeuw\r\n- de VOC\r\n"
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
# Enough to page through and to scroll, and one message that is longer than the phone gets to see.
OLD_MESSAGES = [
    (8900 + n, DELETED, SUBJECTS[1 + n % 7][2], f"Oud bericht {61 - n}", 1000 + 24 * (60 - n), False, [],
     f"<p>Dit is oud bericht {61 - n}.</p>") for n in range(1, 60)
] + [
    (8960, DELETED, "Administratie", "Schoolgids (heel lang)", 1000, False, [],
     "".join(f"<p><b>{n}.</b> Wie te laat komt, meldt zich bij de balie. Wie ziek is, laat dat v\u00f3\u00f3r 8.15 uur weten. "
             "Fietsen staan in de stalling en niet ervoor. In de mediatheek is het stil.</p>" for n in range(1, 161))),
]


# Phase D demo data: assignments, study guides, activities and absences. Offsets are in days
# around the demo's clock; every field is synthetic.
ASSIGNMENT_SPECS = [
    {"id": 7101, "title": "Werkstuk VOC", "subject": "Geschiedenis", "due": 5, "submitted": None, "graded": None,
     "description": "<p>Schrijf een werkstuk van 1000 woorden over de VOC.</p>",
     "feedback": "", "teachers": ["F. Yilmaz"], "status": 2, "version": 1, "can_submit": True,
     "resubmit": False, "closed": False},
    {"id": 7102, "title": "Practicum veerconstante", "subject": "Natuurkunde", "due": 2, "submitted": 1, "graded": None,
     "description": "<p>Lever je verslag van het practicum in.</p>", "feedback": "",
     "teachers": ["R. Bakker"], "status": 1, "version": 1, "can_submit": False, "resubmit": False, "closed": False},
    {"id": 7103, "title": "Leesverslag De ontdekking", "subject": "Nederlands", "due": -2, "submitted": -4, "graded": -1,
     "description": "<p>Leesverslag over het boek.</p>", "feedback": "<p>Goed geschreven, let op je spelling.</p>",
     "teachers": ["M. van Dijk"], "status": 3, "version": 2, "can_submit": False, "resubmit": False, "closed": False},
    {"id": 7104, "title": "Project webpagina", "subject": "Informatica", "due": -12, "submitted": -13, "graded": -10,
     "description": "<p>Bouw een webpagina met HTML en CSS.</p>", "feedback": "<p>Netjes gedaan.</p>",
     "teachers": ["T. de Boer"], "status": 5, "version": 1, "can_submit": False, "resubmit": False, "closed": True},
]
STUDY_SPECS = [
    {"id": 8201, "kind": "studiewijzer", "title": "Geschiedenis H4", "from": -10, "to": 30, "visible": True,
     "archived": False,
     "sections": [
         {"id": 82011, "title": "Paragraaf 4.1", "from": -10, "to": 5, "description": "<p>Lees paragraaf 4.1 en maak de opdrachten.</p>", "order": 2, "color": 3},
         {"id": 82012, "title": "Paragraaf 4.2", "from": 5, "to": 20, "description": "<p>Lees paragraaf 4.2 over de Gouden Eeuw.</p>", "order": 1, "color": 0},
     ]},
    {"id": 8202, "kind": "studiewijzer", "title": "Wiskunde B periode 2", "from": -20, "to": 44, "visible": True,
     "archived": False,
     "sections": [
         {"id": 82021, "title": "Week 51: afgeleiden", "from": -1, "to": 4, "order": 1, "color": 1,
          "description": "<p>Planning:</p><table><tr><td>di</td><td>27a-c</td></tr><tr><td>vr</td><td>28, 29</td></tr></table>"
                         '<p>Uitleg: <a href="https://example.org/afgeleide">kettingregel</a></p>'},
     ]},
    {"id": 8301, "kind": "project", "title": "Project webpagina", "from": -14, "to": 21, "visible": True,
     "archived": False,
     "sections": [
         {"id": 83011, "title": "Ontwerp", "from": -14, "to": 0, "description": "<p>Maak een ontwerp voor je webpagina.</p>", "order": 1, "color": 2},
         {"id": 83012, "title": "Inleveren", "from": 0, "to": 21, "description": "<p>Lever je map in als zip.</p>", "order": 2, "color": 1},
     ]},
]
ACTIVITY_SPECS = [
    {"id": 8401, "title": "Schoolreis Berlijn", "details": "<h1>Culturele excursie</h1><p>Schrijf je in voor de reis.</p>",
     "visible": (-30, 60), "signup": (-5, 10), "min": 0, "max": 60,
     "elements": [
         {"id": 8501, "title": "Bus 1", "details": "Vertrek om 7 uur.", "start": -5, "end": 10, "min": 1, "max": 40,
          "places": 40, "subscribed": False, "required": False, "open": True, "order": 1},
         {"id": 8502, "title": "Bus 2", "details": "Vertrek om 7.15 uur.", "start": -5, "end": 10, "min": 1, "max": 40,
          "places": 40, "subscribed": True, "required": False, "open": True, "order": 2},
     ]},
    {"id": 8402, "title": "Herkansingen periode 1", "details": "<p>Schrijf je in voor een herkansing.</p>",
     "visible": (-30, 20), "signup": (-20, -10), "min": 0, "max": 30,
     "elements": [
         {"id": 8503, "title": "Wiskunde B", "details": "Herkansing proefwerk H1.", "start": -20, "end": -10,
          "min": 1, "max": 30, "places": 30, "subscribed": False, "required": False, "open": True, "order": 1},
     ]},
]
ABSENCE_SPECS = [
    {"id": 8601, "day": 0, "start": (8, 25), "end": (8, 30), "lesson": 1, "allowed": True,
     "description": "Te laat", "kind": 2, "code": "T2"},
    {"id": 8602, "day": -3, "start": (8, 30), "end": (14, 20), "lesson": 0, "allowed": True,
     "description": "Ziek", "kind": 3, "code": "Z"},
    {"id": 8603, "day": -5, "start": (9, 20), "end": (10, 10), "lesson": 2, "allowed": False,
     "description": "Afwezig", "kind": 1, "code": "A"},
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
        self.messages = [list(m) for m in MESSAGES + OLD_MESSAGES]
        self.started = datetime.fromtimestamp(clock(), AMSTERDAM)
        self.files = {8101: ("text/plain", PACKING.encode()), 8102: ("image/png", _png()),
                      8801: ("text/plain", SUMMARY.encode())}
        self.activity_state = {(a["id"], e["id"]): bool(e["subscribed"])
                               for a in ACTIVITY_SPECS for e in a["elements"]}

    def make_news(self) -> None:
        """A new message, a new grade and another room for the next lesson, for trying out the phone's banner."""
        now = datetime.fromtimestamp(self.clock(), AMSTERDAM)
        ago = (self.started - now).total_seconds()          # both lists count back from the start
        number_ = 1 + max(m[0] for m in self.messages)
        self.messages.append([number_, INBOX, "Mentor", f"Nieuws van {now:%H:%M}", ago / 3600, True, [],
                              "<p>Dit bericht komt van de knop op de relaypagina.</p>"])
        subject = 1 + number_ % len(self.grades)
        self.grades[subject].insert(0, ("8,4", 1, ago / 86400, 2, "Verrassings-SO", {}))
        for n in range(8):
            day = now.date() + timedelta(days=n)
            for period in TIMETABLE[day.weekday()] if day.weekday() < 5 else ():
                change = self.special.setdefault((day.weekday(), period), {})
                if f"{day} {PERIODS[period][0]}" > f"{now:%Y-%m-%d %H:%M}" and change.get("Status") != CANCELLED:
                    change.update(Status=CHANGED, Lokatie="Mediatheek" if change.get("Lokatie") == "Aula" else "Aula")
                    return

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
            case "GET", "personen", person, "opdrachten" if self._knows(person):
                return 200, self._assignments(params)
            case "GET", "leerlingen", person, "studiewijzers" if self._knows(person):
                return 200, self._studies("studiewijzer")
            case "GET", "leerlingen", person, "projecten" if self._knows(person):
                return 200, self._studies("project")
            case "GET", "leerlingen", person, "studiewijzers", guide if self._knows(person):
                return self._study_detail(int(guide), "studiewijzer")
            case "GET", "leerlingen", person, "projecten", project if self._knows(person):
                return self._study_detail(int(project), "project")
            case "GET", "personen", person, "activiteiten" if self._knows(person):
                return 200, {"Items": [self._activity(a) for a in ACTIVITY_SPECS]}
            case "GET", "personen", person, "activiteiten", activity, "onderdelen" if self._knows(person):
                return self._activity_elements(int(activity))
            case "POST", "inschrijvingen", activity, element, "aanmelden":
                return self._activity_signup(int(activity), int(element), True)
            case "DELETE", "inschrijvingen", activity, element, "aanmelden":
                return self._activity_signup(int(activity), int(element), False)
            case "GET", "personen", person, "absenties" if self._knows(person):
                return 200, self._absences(params)
            case "GET", "leerlingen", person, "studiewijzers" | "projecten" as route, guide, section \
                    if self._knows(person):
                return self._section_detail(int(guide), int(section),
                                            "studiewijzer" if route == "studiewijzers" else "project")
            case "GET", "contacten", "personen":
                return 200, {"items": [
                    {"id": i, "roepnaam": first, "achternaam": last, "code": code, "klas": None, "type": "persoon"}
                    for i, first, last, code in CONTACTS if params["q"].lower() in f"{first} {last} {code}".lower()]}
            case "POST", "berichten", "berichten":
                return self._send(body or {})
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
        sender_id = next((i for i, _, last, _ in CONTACTS if sender.endswith(last)), SENDER_ID)
        return {"id": number_, "onderwerp": subject, "mapId": folder, "afzender": {"id": sender_id, "naam": sender},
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
        to = "J. Kuipers" if message[1] == SENT else "Sam de Vries"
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

    def _send(self, body: dict) -> tuple[int, object]:
        known = {i for i, *_ in CONTACTS} | {SENDER_ID}
        if not body.get("ontvangers") or any(r.get("id") not in known for r in body["ontvangers"]):
            return 400, {"Message": "Onbekende ontvanger"}
        number_ = 1 + max(m[0] for m in self.messages)
        hours = (self.started.timestamp() - self.clock()) / 3600          # listed newest first
        self.messages.append([number_, SENT, "Sam de Vries", body["onderwerp"], hours, False, [], body["inhoud"]])
        return 201, None

    def _patch(self, body: dict) -> tuple[int, object]:
        for change in body.get("berichten", []):
            message = self._find(change["berichtId"])
            if message is None:
                return 404, {"Message": "Niet gevonden"}
            for step in change["operations"]:
                if step["path"] == "/IsGelezen":
                    message[5] = not step["value"]
        return 204, None


    # ---------------------------------------------------------------- phase D demo data
    def _assignments(self, params: dict) -> dict:
        start = date.fromisoformat(params["startdatum"]) if params.get("startdatum") else self._today()
        end = date.fromisoformat(params["einddatum"]) if params.get("einddatum") else start + timedelta(days=13)
        rows = []
        for spec in ASSIGNMENT_SPECS:
            due = self.started + timedelta(days=spec["due"])
            if not start <= due.date() <= end:
                continue
            rows.append({
                "Id": spec["id"], "Links": [{"Rel": "Self", "Href": f"/api/personen/{PERSON}/opdrachten/{spec['id']}"}],
                "Titel": spec["title"], "Vak": spec["subject"], "InleverenVoor": _utc(due),
                "IngeleverdOp": _utc(self.started + timedelta(days=spec["submitted"])) if spec["submitted"] is not None else None,
                "BeoordeeldOp": _utc(self.started + timedelta(days=spec["graded"])) if spec["graded"] is not None else None,
                "StatusLaatsteOpdrachtVersie": spec["status"], "LaatsteOpdrachtVersienummer": spec["version"],
                "Docenten": [{"Naam": t} for t in spec["teachers"]],
                "Omschrijving": spec["description"], "Beoordeling": spec["feedback"],
                "OpnieuwInleveren": spec["resubmit"], "Afgesloten": spec["closed"], "MagInleveren": spec["can_submit"],
            })
        return {"Items": rows, "TotalCount": len(rows)}

    def _studies(self, kind: str) -> dict:
        route = "studiewijzers" if kind == "studiewijzer" else "projecten"
        rows = []
        for spec in STUDY_SPECS:
            if spec["kind"] != kind:
                continue
            rows.append({
                "Id": spec["id"], "Van": _utc(self.started + timedelta(days=spec["from"])),
                "TotEnMet": _utc(self.started + timedelta(days=spec["to"])), "Titel": spec["title"],
                "IsZichtbaar": spec["visible"], "InLeerlingArchief": spec["archived"],
                "Links": [{"Rel": "Self", "Href": f"/api/leerlingen/{PERSON}/{route}/{spec['id']}"}],
            })
        return {"Items": rows, "TotalCount": len(rows)}

    def _study_detail(self, guide_id: int, kind: str) -> tuple[int, object]:
        spec = next((g for g in STUDY_SPECS if g["id"] == guide_id and g["kind"] == kind), None)
        if spec is None:
            return 404, {"Message": "Niet gevonden"}
        route = "studiewijzers" if kind == "studiewijzer" else "projecten"
        rows = [{**sec,
                 "Id": sec["id"], "Van": _utc(self.started + timedelta(days=sec["from"])),
                 "TotEnMet": _utc(self.started + timedelta(days=sec["to"])), "Titel": sec["title"],
                 "Omschrijving": sec["description"], "IsZichtbaar": True, "Kleur": sec["color"],
                 "Volgnummer": sec["order"],
                 "Links": [{"Rel": "Self", "Href": f"/api/leerlingen/{PERSON}/{route}/{spec['id']}/{sec['id']}"}]}
                for sec in spec["sections"]]
        return 200, {"Id": spec["id"], "IsZichtbaar": spec["visible"], "Onderdelen": {"Items": rows, "TotalCount": len(rows)}}

    def _section_detail(self, guide_id: int, section_id: int, kind: str) -> tuple[int, object]:
        spec = next((g for g in STUDY_SPECS if g["id"] == guide_id and g["kind"] == kind), None)
        section = next((s for s in spec["sections"] if s["id"] == section_id), None) if spec else None
        if section is None:
            return 404, {"Message": "Niet gevonden"}
        files = []
        if section_id == 82011:
            files = [{"Id": 8801, "Naam": FILES[8801], "ContentType": "text/plain", "BronSoort": 1,
                      "Grootte": len(self.files[8801][1]),
                      "Links": [{"Rel": "Contents", "Href": f"/api/leerlingen/{PERSON}/bronnen/8801/download"}]},
                     {"Id": 8802, "Naam": "Filmpje over de VOC", "BronSoort": 3,
                      "Links": [{"Rel": "Contents", "Href": "https://example.org/voc"}]}]
        return 200, {"Omschrijving": section["description"] + "<p>Vragen? Kom naar het steunuur.</p>",
                     "Bronnen": files}

    def _activity(self, spec: dict) -> dict:
        subscribed = sum(1 for el in spec["elements"] if self.activity_state.get((spec["id"], el["id"])))
        return {"Id": spec["id"], "Titel": spec["title"], "Details": spec["details"],
                "ZichtbaarVanaf": _utc(self.started + timedelta(days=spec["visible"][0])),
                "ZichtbaarTotEnMet": _utc(self.started + timedelta(days=spec["visible"][1])),
                "Status": 0, "StartInschrijfdatum": _utc(self.started + timedelta(days=spec["signup"][0])),
                "EindeInschrijfdatum": _utc(self.started + timedelta(days=spec["signup"][1])),
                "MinimumAantalInschrijvingenPerActiviteit": spec["min"],
                "MaximumAantalInschrijvingenPerActiviteit": spec["max"], "Toegangstype": 1,
                "AantalInschrijvingen": subscribed,
                "Links": [{"Rel": "Self", "Href": f"/api/personen/{PERSON}/activiteiten/{spec['id']}"}]}

    def _activity_elements(self, activity_id: int) -> tuple[int, object]:
        spec = next((a for a in ACTIVITY_SPECS if a["id"] == activity_id), None)
        if spec is None:
            return 404, {"Message": "Niet gevonden"}
        rows = []
        for el in spec["elements"]:
            subscribed = self.activity_state.get((spec["id"], el["id"]), False)
            rows.append({
                "Id": el["id"], "StartInschrijfdatum": _utc(self.started + timedelta(days=el["start"])),
                "EindeInschrijfdatum": _utc(self.started + timedelta(days=el["end"])), "Titel": el["title"],
                "Volgnummer": el["order"], "Details": el["details"], "ActiviteitId": spec["id"],
                "MaxAantalDeelnemers": el["max"], "MinAantalDeelnemers": el["min"], "Kleurstelling": 0,
                "IsIngeschreven": subscribed, "IsVerplichtIngeschreven": el["required"],
                "AantalPlaatsenBeschikbaar": max(0, el["places"] - (1 if subscribed else 0)),
                "IsOpInTeSchrijven": el["open"],
                "Links": [{"Rel": "Subscriptions",
                           "Href": f"/api/inschrijvingen/{spec['id']}/{el['id']}/aanmelden"},
                          {"Rel": "Self", "Href": f"/api/inschrijvingen/{spec['id']}/{el['id']}"}],
            })
        return 200, {"Items": rows, "TotalCount": len(rows)}

    def _activity_signup(self, activity_id: int, element_id: int, subscribe: bool) -> tuple[int, object]:
        spec = next((a for a in ACTIVITY_SPECS if a["id"] == activity_id), None)
        element = next((e for e in spec["elements"] if e["id"] == element_id), None) if spec else None
        if spec is None or element is None:
            return 404, {"Message": "Niet gevonden"}
        self.activity_state[(activity_id, element_id)] = subscribe
        return 204, None

    def _absences(self, params: dict) -> dict:
        start = date.fromisoformat(params["van"]) if params.get("van") else self._today() - timedelta(days=14)
        end = date.fromisoformat(params["tot"]) if params.get("tot") else self._today()
        rows = []
        for spec in ABSENCE_SPECS:
            day = (self.started + timedelta(days=spec["day"])).date()
            if not start <= day <= end:
                continue
            s0 = self.started.replace(hour=spec["start"][0], minute=spec["start"][1], second=0, microsecond=0) + timedelta(days=spec["day"])
            s1 = self.started.replace(hour=spec["end"][0], minute=spec["end"][1], second=0, microsecond=0) + timedelta(days=spec["day"])
            rows.append({
                "Id": spec["id"], "Start": _utc(s0), "Eind": _utc(s1), "Lesuur": spec["lesson"],
                "Geoorloofd": spec["allowed"], "AfspraakId": 0, "Omschrijving": spec["description"],
                "Verantwoordingtype": spec["kind"], "Code": spec["code"],
            })
        return {"Items": rows, "TotalCount": len(rows)}


class DemoUpstream:
    """DemoSchool with the methods of magister.Magister."""

    def __init__(self, school: DemoSchool):
        self.school = school

    async def close(self) -> None:
        """Nothing is open."""

    async def spare(self) -> None:
        """The demo has no rate limit."""

    # These stand in for magister.Magister, so they are coroutines though nothing is awaited (hence NOSONAR).
    async def get(self, lane: str, path: str, params: dict | None = None):  # NOSONAR
        status, answer = self.school.respond("GET", path, params or {})
        if status == 404:
            raise not_found("Dit staat niet (meer) in Magister.")
        return json.loads(json.dumps(answer))

    async def follow(self, lane: str, link: str | None, params: dict | None = None):
        return await self.get(lane, relative(link, API_BASE), params)

    async def patch(self, lane: str, path: str, body: dict) -> None:  # NOSONAR
        if self.school.respond("PATCH", path, {}, body)[0] == 404:
            raise not_found("Dit staat niet (meer) in Magister.")

    async def post(self, lane: str, path: str, body: dict) -> None:  # NOSONAR
        self._write("POST", path, body)

    async def delete(self, lane: str, path: str) -> None:  # NOSONAR
        self._write("DELETE", path, None)

    def _write(self, method: str, path: str, body: dict | None) -> None:
        status = self.school.respond(method, path, {}, body)[0]
        if status == 404:
            raise not_found("Dit staat niet (meer) in Magister.")
        if status >= 400:
            raise upstream_changed()

    @asynccontextmanager
    async def download(self, lane: str, link: str | None):
        data = self.school.files[int(relative(link, API_BASE).split("/")[-2])][1]       # …/<id>/download

        async def chunks():
            yield data
        yield len(data), chunks()


async def sign_in(store: Store, upstream: DemoUpstream) -> None:
    """The demo's pupil is always signed in."""
    profile = await load_profile(lambda path, params: upstream.get("account", path, params))
    store.save_account(tenant=TENANT, api_base=API_BASE, person_id=profile["person_id"], person_name=profile["name"],
                       children=profile["children"], permissions=profile["permissions"], access_token="demo",
                       refresh_token="demo", expires_at=int(store.clock()) + 10 * 365 * 86400)
