"""Raw Magister JSON (Dutch keys) -> the small English JSON of docs/PROTOCOL.md.

Pure functions, no I/O. The raw key names were read from Discipulus' models and are not yet
checked against a live account (docs/VERIFY-LIVE.md), so every field is optional here: a
missing one gives an empty value, never an exception. Only a missing *list* means Magister
changed, and `items` says so.

Keys starting with "_" are for the relay itself; `public` drops them before anything is sent.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .errors import upstream_changed
from .sanitize import MAX_LINKS, one_line, safe_url, to_markup, to_text

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
BREAK = timedelta(minutes=15)       # a gap this long is a break; anything shorter is walking time

# InfoType of an appointment
HOMEWORK = 1
TESTS = {2: "Proefwerk", 3: "Tentamen", 4: "Schriftelijke overhoring", 5: "Mondelinge overhoring"}
LABELS = {HOMEWORK: "Huiswerk", **TESTS, 6: "Informatie", 7: "Notitie"}
LESSON_TYPES = {13}                 # Type: a class
CANCELLED, CHANGED = {4, 5}, {3, 9, 10}     # Status

GRADE_COLUMN, AVERAGE_COLUMN = 1, 2         # KolomSoort
MAX_FILES = 20
MAX_RECIPIENTS = 50

_WHEN = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2})(:\d{2})?(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?")


# -------------------------------------------------------------------- helpers
def public(value):
    """The answer without the relay's private "_…" keys."""
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if not k.startswith("_")}
    if isinstance(value, list):
        return [public(v) for v in value]
    return value


def items(raw: object) -> list[dict]:
    """The rows of a Magister list answer: `Items` on the old routes, `items` on the newer ones."""
    rows = None
    if isinstance(raw, dict):
        rows = raw.get("Items", raw.get("items"))
    if not isinstance(rows, list):
        raise upstream_changed()
    return [row for row in rows if isinstance(row, dict)]


def _get(raw: object, *names: str):
    """The first of these keys that has a value, whatever its casing (Magister uses both styles)."""
    if isinstance(raw, dict):
        for name in names:
            for key in (name, name[:1].lower() + name[1:]):
                if raw.get(key) is not None:
                    return raw[key]
    return None


def _rows(raw: object, name: str) -> list[dict]:
    value = _get(raw, name)
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _int(value: object) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def href(raw: object, name: str) -> str | None:
    """links.<name>.href of the newer routes."""
    link = _get(_get(raw, "Links"), name)
    value = link.get("href") if isinstance(link, dict) else None
    return value if isinstance(value, str) else None


def link_href(raw: object, rel: str) -> str | None:
    """Href of a {Rel, Href} link in the older Links list, or the newer links.<rel>.href."""
    links = _get(raw, "Links")
    if isinstance(links, list):
        for link in links:
            if not isinstance(link, dict):
                continue
            name = link.get("Rel", link.get("rel"))
            if isinstance(name, str) and name.lower() == rel.lower():
                value = link.get("Href", link.get("href"))
                if isinstance(value, str):
                    return value
    return href(raw, rel)


def when(value: object) -> datetime | None:
    """A Magister timestamp in Amsterdam time. Without an offset it already is; .NET's year 1 means "never"."""
    match = _WHEN.fullmatch(value.strip()) if isinstance(value, str) else None
    if not match:
        return None
    day, clock, seconds, zone = match.groups()
    try:
        moment = datetime.fromisoformat(f"{day}T{clock or '00:00'}{seconds or ':00'}")
    except ValueError:
        return None
    if moment.year < 1900:
        return None
    if zone is None:
        return moment.replace(tzinfo=AMSTERDAM)
    if zone == "Z":
        offset = timedelta(0)
    else:
        offset = timedelta(hours=int(zone[1:3]), minutes=int(zone[-2:])) * (-1 if zone[0] == "-" else 1)
    if abs(offset) >= timedelta(hours=24):
        return None
    try:
        return moment.replace(tzinfo=timezone(offset)).astimezone(AMSTERDAM)
    except OverflowError:       # .NET's last moment, 9999-12-31T23:59:59Z, means "never" too
        return None


def iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="seconds") if moment else None


def stamp(seconds: float) -> str:
    return iso(datetime.fromtimestamp(seconds, AMSTERDAM))


# -------------------------------------------------------------------- account
def person_name(raw: object) -> str:
    first = one_line(_get(raw, "Roepnaam") or _get(raw, "Voorletters"), 60)
    parts = (first, one_line(_get(raw, "Tussenvoegsel"), 30), one_line(_get(raw, "Achternaam"), 60))
    return " ".join(p for p in parts if p) or "Leerling"


def account(raw: object) -> dict:
    """{"person_id", "name", "permissions": {"Cijfers": ["Read"], …}}"""
    person = _get(raw, "Persoon")
    person_id = _int(_get(person, "Id"))
    if not person_id:
        raise upstream_changed()
    permissions: dict[str, list[str]] = {}
    for group in _rows(raw, "Groep"):
        for right in _rows(group, "Privileges"):
            access = _get(right, "AccessType")
            if isinstance(access, list):
                known = permissions.setdefault(str(_get(right, "Naam")), [])
                known.extend(str(a) for a in access if str(a) not in known)
    return {"person_id": person_id, "name": person_name(person), "permissions": permissions}


def children(raw: object) -> list[dict]:
    return [{"id": str(_int(_get(c, "Id"))), "name": person_name(c)} for c in items(raw)
            if _int(_get(c, "Id")) and _get(c, "ZichtbaarVoorOuder") is not False]


# -------------------------------------------------------------------- schedule
def _appointment(raw: dict) -> dict | None:
    start, end = when(_get(raw, "Start")), when(_get(raw, "Einde", "Eind"))
    if start is None:
        return None
    end = max(end or start, start)
    subjects = [one_line(_get(v, "Naam"), 60) for v in _rows(raw, "Vakken")]
    subject = ", ".join(s[:1].upper() + s[1:] for s in subjects if s)
    rooms = [one_line(_get(r, "Naam"), 40) for r in _rows(raw, "Lokalen")]
    info, status = _int(_get(raw, "InfoType")), _int(_get(raw, "Status"))
    first, last = _int(_get(raw, "LesuurVan")), _int(_get(raw, "LesuurTotMet"))
    if info in TESTS:
        kind = "test"
    elif info == HOMEWORK:
        kind = "homework"
    else:
        kind = "lesson" if subject or _int(_get(raw, "Type")) in LESSON_TYPES else "other"
    text = to_text(_get(raw, "Inhoud", "Opmerking"))
    return {
        "id": str(_int(_get(raw, "Id")) or 0),
        "kind": kind,
        "label": LABELS.get(info),
        "title": subject or one_line(_get(raw, "Omschrijving"), 120) or "Afspraak",
        "subject": subject,
        "location": one_line(_get(raw, "Lokatie"), 80) or ", ".join(r for r in rooms if r),
        "teachers": [t for t in (one_line(_get(d, "Naam"), 60) for d in _rows(raw, "Docenten")) if t],
        "start": iso(start),
        "end": iso(end),
        "all_day": bool(_get(raw, "DuurtHeleDag")),
        "period_label": _periods(first, last),
        "status": "cancelled" if status in CANCELLED else "changed" if status in CHANGED else "normal",
        "done": bool(_get(raw, "Afgerond")),
        "homework": text if kind == "homework" and text else None,
        "note": text if kind != "homework" and text else None,
        "_periods": [first, last or first],
    }


def _periods(first: int | None, last: int | None) -> str | None:
    if not first:
        return None
    return f"{first}-{last}" if last and last > first else str(first)


SAME = ("kind", "label", "title", "subject", "location", "teachers", "status", "done", "homework", "note")


def _merge(day: list[dict]) -> list[dict]:
    """A block hour is two equal lessons with no break between them: one row on the phone."""
    out: list[dict] = []
    for item in day:
        last = out[-1] if out else None
        if (last and not item["all_day"] and not last["all_day"] and item["kind"] != "other"
                and all(item[k] == last[k] for k in SAME)
                and timedelta(0) <= _at(item, "start") - _at(last, "end") < BREAK):
            first, end = last["_periods"][0], item["_periods"][1]
            last.update(end=item["end"], period_label=_periods(first, end), _periods=[first, end])
        else:
            out.append(dict(item))
    return out


def _at(item: dict, key: str) -> datetime:
    return datetime.fromisoformat(item[key])


def _breaks(day: list[dict]) -> list[dict]:
    """The gaps of 15 minutes or more between a day's items (overlapping ones count as one)."""
    out, until = [], None
    for item in day:
        if item["all_day"]:
            continue
        start, end = _at(item, "start"), _at(item, "end")
        if until and start - until >= BREAK:
            out.append({"start": iso(until), "end": iso(start)})
        until = max(until, end) if until else end
    return out


def _dates(item: dict) -> list[str]:
    """The days an item is on: its first, or all of them for a school trip."""
    start, end = _at(item, "start"), _at(item, "end")
    if not item["all_day"] and end - start < timedelta(days=1):
        return [start.date().isoformat()]
    item["all_day"] = True
    last = max(start, end - timedelta(seconds=1)).date()        # until midnight is until the day before
    return [(start.date() + timedelta(days=n)).isoformat() for n in range(min((last - start.date()).days, 30) + 1)]


def schedule(raw: object) -> dict[str, dict]:
    """{"2026-12-17": {"items": […], "breaks": […]}} for every day that has something."""
    days: dict[str, list[dict]] = {}
    for item in filter(None, map(_appointment, items(raw))):
        for day in _dates(item):
            days.setdefault(day, []).append(item)
    out = {}
    for day, rows in sorted(days.items()):
        rows = _merge(sorted(rows, key=lambda i: (not i["all_day"], _at(i, "start"), _at(i, "end"), i["id"])))
        out[day] = {"items": rows, "breaks": _breaks(rows)}
    return out


def now_and_next(days: list[dict], now: datetime) -> tuple[str | None, str | None]:
    """Ids of the lesson going on and the first one still to come (cancelled ones don't count)."""
    current = upcoming = None
    for day in days:
        for item in day["items"]:
            if item["all_day"] or item["status"] == "cancelled":
                continue
            if _at(item, "start") <= now < _at(item, "end"):
                current = current or item["id"]
            elif _at(item, "start") > now:
                return current, item["id"]
    return current, upcoming


# -------------------------------------------------------------------- grades
def years(raw: object) -> list[dict]:
    """School years, newest first. `_until` is the reference date the grade list wants."""
    out = []
    for row in items(raw):
        year_id, begin, end = _int(_get(row, "Id")), when(_get(row, "Begin")), when(_get(row, "Einde"))
        if not year_id or not begin or not end:
            continue
        label = f"{begin.year}/{end.year}"
        group = one_line(_get(_get(row, "Groep"), "Code", "Omschrijving")
                         or _get(_get(row, "Studie"), "Code", "Omschrijving"), 20)
        out.append({"id": str(year_id), "label": f"{label} \u00b7 {group}" if group else label,
                    "_from": begin.date().isoformat(), "_until": end.date().isoformat(),
                    "_main": _get(row, "IsHoofdAanmelding") is not False})
    return sorted(out, key=lambda y: (y["_from"], y["_main"]), reverse=True)


def current_year(rows: list[dict], today: date) -> dict | None:
    """The main enrolment around today, else the newest one."""
    day = today.isoformat()
    running = [y for y in rows if y["_from"] <= day <= y["_until"]]
    return max(running, key=lambda y: y["_main"], default=None) or (rows[0] if rows else None)


def number(value: object) -> float | None:
    """"7,5" -> 7.5; "V", "6V", "" and anything off the 0-100 scale -> None."""
    text = str(value).strip().replace(",", ".") if value is not None else ""
    if not re.fullmatch(r"\d{1,3}(\.\d{1,4})?", text, re.ASCII) or float(text) > 100:
        return None
    return float(text)


def _weight(value: object) -> float | None:
    try:
        weight = float(value)
    except (TypeError, ValueError):
        return None
    return weight if 0 <= weight < 10_000 else None


def grade_list(raw: object) -> dict:
    """The part of a year's grade overview the relay keeps: {"subjects": […], "grades": […]}."""
    subjects: dict[str, dict] = {}
    grades = []
    for row in items(raw):
        course, column = _get(row, "Vak"), _get(row, "CijferKolom")
        subject_id = str(_int(_get(course, "Id")) or 0)
        subject = subjects.setdefault(subject_id, {
            "id": subject_id, "name": one_line(_get(course, "Omschrijving", "Naam", "Afkorting"), 60) or "Onbekend vak",
            "teacher": None, "average_magister": None, "_order": _int(_get(course, "Volgnr")) or 0, "_at": ""})
        value = one_line(_get(row, "CijferStr"), 12)
        entered = when(_get(row, "DatumIngevoerd"))
        sort = _int(_get(column, "KolomSoort"))
        if sort == AVERAGE_COLUMN:
            # Magister's own average; the subject's most recently entered one is the current one.
            if value and (iso(entered) or "") >= subject["_at"]:
                subject.update(average_magister=value, _at=iso(entered) or "")
            continue
        if sort != GRADE_COLUMN or not (value or _get(row, "Inhalen")):
            continue
        teacher = one_line(_get(row, "Docent", "Docentcode"), 60)
        if teacher:
            subject["teacher"] = teacher
        column_id = _int(_get(column, "Id")) or 0
        exempt = bool(_get(row, "Vrijstelling") or _get(row, "VakVrijstelling") or _get(row, "VakOntheffing"))
        value_number = number(value)
        grades.append({
            "id": str(_int(_get(row, "CijferId", "Id")) or f"k{column_id}"),
            "subject_id": subject_id,
            "subject": subject["name"],
            "value": value.replace(",", ".") if value_number is not None else (value or None),
            "number": value_number,
            "sufficient": _get(row, "IsVoldoende") is not False,
            "weight": _weight(_get(row, "Weging")),
            "date": entered.date().isoformat() if entered else None,
            "test_date": None,
            "description": one_line(_get(column, "KolomOmschrijving", "KolomKop", "KolomNaam"), 120),
            "counts": _get(row, "TeltMee") is not False and not exempt,
            "exempt": exempt,
            "to_catch_up": bool(_get(row, "Inhalen")),
            "retake": bool(_get(column, "IsHerkansingKolom")),
            "period": one_line(_get(_get(row, "CijferPeriode"), "Naam", "Omschrijving"), 40) or None,
            "_column": column_id,
            "_at": iso(entered) or "",
        })
    return {"subjects": sorted(subjects.values(), key=lambda s: (s["_order"], s["name"])),
            "grades": sorted(grades, key=lambda g: (g["_at"], g["id"]), reverse=True)}


def column(raw: object) -> dict:
    """Weight, description and test date of one grade column (extracijferkolominfo)."""
    if not isinstance(raw, dict):
        raise upstream_changed()
    tested = when(_get(raw, "InvoerDatum")) or when(_get(raw, "WerkinformatieDatumIngevoerd"))
    return {"weight": _weight(_get(raw, "Weging")),
            "description": one_line(_get(raw, "WerkInformatieOmschrijving") or _get(raw, "KolomOmschrijving"), 120),
            "test_date": tested.date().isoformat() if tested else None}


def grades(kept: dict, columns: dict[str, dict]) -> dict:
    """The phone's answer: column details filled in, then each subject's averages.

    `average` is weighted and only given when every counting number has a weight;
    `average_unweighted` is the plain mean. Non-counting grades and letters are in neither.
    """
    rows = []
    for grade in kept["grades"]:
        grade = dict(grade)
        info = columns.get(str(grade["_column"]))
        if info:
            grade["weight"] = info["weight"] if info["weight"] is not None else grade["weight"]
            grade["description"] = info["description"] or grade["description"]
            grade["test_date"] = info["test_date"]
        rows.append(grade)
    subjects = []
    for subject in kept["subjects"]:
        own = [g for g in rows if g["subject_id"] == subject["id"]]
        subjects.append({**subject, **_averages(own), "grades": [g["id"] for g in own]})
    return {"subjects": [s for s in subjects if s["grades"] or s["average_magister"]], "grades": rows}


def _averages(rows: list[dict]) -> dict:
    counting = [g for g in rows if g["counts"] and g["number"] is not None]
    weighed = [g for g in counting if g["weight"] is not None]
    points = sum(g["number"] * g["weight"] for g in weighed)
    weights = sum(g["weight"] for g in weighed)
    complete = len(weighed) == len(counting)
    return {
        "average": round(points / weights, 2) if complete and weights else None,
        "average_unweighted": round(sum(g["number"] for g in counting) / len(counting), 2) if counting else None,
        "points": round(points, 4) if complete else None,
        "weight_sum": round(weights, 4) if complete else None,
        "weights_complete": complete,
    }


# -------------------------------------------------------------------- messages
def folders(raw: object) -> list[dict]:
    return [{"id": str(_int(_get(f, "Id"))), "name": one_line(_get(f, "Naam"), 60) or "Map",
             "unread": max(0, _int(_get(f, "AantalOngelezen")) or 0), "_href": href(f, "Berichten")}
            for f in items(raw) if _int(_get(f, "Id"))]


def _summary(raw: dict) -> dict:
    return {
        "_from_id": _int(_get(_get(raw, "Afzender"), "Id")),
        "id": str(_int(_get(raw, "Id")) or 0),
        "subject": one_line(_get(raw, "Onderwerp"), 200) or "(geen onderwerp)",
        "from": one_line(_get(_get(raw, "Afzender"), "Naam"), 80),
        "date": iso(when(_get(raw, "VerzondenOp")) or when(_get(raw, "LaatsteWijzigingDatumTijd"))),
        "unread": _get(raw, "IsGelezen") is False,
        "priority": bool(_get(raw, "HeeftPrioriteit")),
        "has_attachments": bool(_get(raw, "HeeftBijlagen")),
    }


def messages(raw: object) -> list[dict]:
    return [{**_summary(m), "preview": preview(_get(m, "Inhoud")), "_self": href(m, "Self")}
            for m in items(raw) if _int(_get(m, "Id"))]


def preview(html: object) -> str:
    return one_line(to_text(html, 200), 120)


def _people(raw: object, name: str) -> list[str]:
    names = [one_line(_get(p, "Weergavenaam", "Naam"), 80) for p in _rows(raw, name)]
    return [n for n in names if n][:MAX_RECIPIENTS]


def message(raw: object) -> dict:
    if not isinstance(raw, dict) or not _int(_get(raw, "Id")):
        raise upstream_changed()
    body = to_markup(_get(raw, "Inhoud"))
    return {**_summary(raw), "to": _people(raw, "Ontvangers"), "cc": _people(raw, "KopieOntvangers"),
            "body_markup": body["markup"], "links": body["links"], "truncated": body["truncated"],
            "attachments": [], "_files": href(raw, "Bijlagen")}


def _file(row: dict, link: str | None) -> dict:
    mime = str(_get(row, "ContentType") or "").split(";")[0].strip().lower()
    return {"id": str(_int(_get(row, "Id")) or 0),
            "name": file_name(_get(row, "Naam")),
            "size": max(0, _int(_get(row, "Grootte")) or 0),
            "mime": mime if re.fullmatch(r"[a-z0-9.+-]{1,60}/[a-z0-9.+-]{1,100}", mime) else "application/octet-stream",
            "_href": link}


def attachments(raw: object) -> list[dict]:
    return [_file(row, href(row, "Download")) for row in items(raw)[:MAX_FILES]]


# -------------------------------------------------------------------- contacts
def contacts(raw: object) -> list[dict]:
    out = []
    for row in items(raw)[:MAX_RECIPIENTS]:
        contact_id = _int(_get(row, "Id"))
        parts = (one_line(_get(row, "Roepnaam") or _get(row, "Voorletters"), 60),
                 one_line(_get(row, "Tussenvoegsel"), 30), one_line(_get(row, "Achternaam"), 60))
        name = " ".join(p for p in parts if p)
        if contact_id and name:
            out.append({"id": str(contact_id), "name": name, "info": one_line(_get(row, "Klas") or _get(row, "Code"), 20)})
    return out


def file_name(value: object) -> str:
    """A name that is safe in a header and on Symbian's FAT drives: no path, no reserved characters."""
    name = one_line(value, 1000).replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[<>:"|?*;%]', "_", name).strip(" .")
    if len(name) > 100:
        stem, dot, ext = name.rpartition(".")
        name = f"{stem[:100 - len(ext) - 1]}.{ext}" if dot and len(ext) <= 10 else name[:100]
    return name or "bijlage"


# -------------------------------------------------------------------- assignments (opdrachten)
def assignment(row: dict) -> dict | None:
    assignment_id = _int(_get(row, "Id"))
    if not assignment_id:
        return None
    due = when(_get(row, "InleverenVoor"))
    submitted = when(_get(row, "IngeleverdOp"))
    graded = when(_get(row, "BeoordeeldOp"))
    if _get(row, "Afgesloten") is True:
        status = "closed"
    elif graded is not None:
        status = "graded"
    elif submitted is not None:
        status = "submitted"
    else:                   # late or not depends on the clock, so the phone compares `due`
        status = "open"
    return {
        "id": str(assignment_id),
        "title": one_line(_get(row, "Titel"), 200) or "(geen titel)",
        "subject": one_line(_get(row, "Vak"), 60),
        "due": iso(due),
        "submitted_at": iso(submitted),
        "graded_at": iso(graded),
        "description": to_text(_get(row, "Omschrijving"), 4000),
        "feedback": to_text(_get(row, "Beoordeling"), 2000),
        "teachers": [n for n in (one_line(_get(t, "Naam", "Docentcode"), 60) for t in _rows(row, "Docenten")) if n],
        "status": status,
        "can_submit": _get(row, "MagInleveren") is True,
        "resubmit": _get(row, "OpnieuwInleveren") is True,
        "closed": _get(row, "Afgesloten") is True,
        "version": max(0, _int(_get(row, "LaatsteOpdrachtVersienummer")) or 0),
    }


def assignments(raw: object) -> list[dict]:
    rows = [a for a in (assignment(row) for row in items(raw)) if a is not None]
    return sorted(rows, key=lambda a: (a["due"] is None, a["due"] or "", a["id"]))


# -------------------------------------------------------------------- study guides and projects
def study_item(row: dict, kind: str) -> dict | None:
    guide_id = _int(_get(row, "Id"))
    if guide_id is None:
        return None
    return {
        "id": str(guide_id),
        "kind": kind,
        "title": one_line(_get(row, "Titel", "titel"), 200) or "Studiewijzer",
        "from": iso(when(_get(row, "Van"))),
        "to": iso(when(_get(row, "TotEnMet"))),
        "visible": _get(row, "IsZichtbaar") is not False,
        "archived": bool(_get(row, "InLeerlingArchief")),
        "_href": link_href(row, "Self"),
    }


def study_items(raw: object, kind: str) -> list[dict]:
    return [s for s in (study_item(row, kind) for row in items(raw)) if s is not None]


def study_detail(raw: object, item: dict) -> dict:
    if not isinstance(raw, dict):
        raise upstream_changed()
    sections = []
    for row in _rows(_get(raw, "Onderdelen"), "Items"):
        body = to_markup(_get(row, "Omschrijving"), limit=6000)
        section_id = _int(_get(row, "Id"))
        sections.append({
            "id": str(section_id or 0),
            "title": one_line(_get(row, "Titel", "titel"), 200) or "Onderdeel",
            "from": iso(when(_get(row, "Van"))),
            "to": iso(when(_get(row, "TotEnMet"))),
            "visible": _get(row, "IsZichtbaar") is not False,
            "color": max(0, _int(_get(row, "Kleur")) or 0),
            "order": _int(_get(row, "Volgnummer")) or 0,
            "body_markup": body["markup"],
            "links": body["links"],
            "truncated": body["truncated"],
            "_href": link_href(row, "Self"),
        })
    sections.sort(key=lambda s: (s["order"], s["id"]))
    return {
        "id": item["id"],
        "kind": item["kind"],
        "title": item["title"],
        "from": item["from"],
        "to": item["to"],
        "visible": _get(raw, "IsZichtbaar") is not False and item["visible"],
        "archived": item["archived"],
        "sections": sections,
    }


def section_detail(raw: object, section: dict) -> dict:
    """One part of a study guide in full: its whole text, the files to download and the links to open."""
    if not isinstance(raw, dict):
        raise upstream_changed()
    body = to_markup(_get(raw, "Omschrijving"))
    files, links = [], list(body["links"])
    for row in _rows(raw, "Bronnen")[:MAX_FILES]:
        kind = _int(_get(row, "BronSoort"))
        if kind == 3:                                   # a web link
            url = safe_url(link_href(row, "Contents"))
            if url:
                links.append({"text": one_line(_get(row, "Naam"), 200) or url, "url": url})
        elif kind != 0:                                 # 0 is a folder, which would need a listing of its own
            found = [link_href(row, rel) for rel in ("download", "Contents", "Self")]
            files.append(_file(row, max(filter(None, found), key=len, default=None)))
    return {**section, "body_markup": body["markup"], "links": links[:MAX_LINKS], "truncated": body["truncated"],
            "attachments": files}


# -------------------------------------------------------------------- activities
def activity(row: dict, now: datetime | None = None) -> dict | None:
    activity_id = _int(_get(row, "Id"))
    if not activity_id:
        return None
    body = to_markup(_get(row, "Details"), limit=6000)
    start = when(_get(row, "StartInschrijfdatum"))
    end = when(_get(row, "EindeInschrijfdatum"))
    open_now = bool(now is not None and start is not None and end is not None and start <= now <= end)
    return {
        "id": str(activity_id),
        "title": one_line(_get(row, "Titel"), 200) or "Activiteit",
        "description_markup": body["markup"],
        "links": body["links"],
        "truncated": body["truncated"],
        "visible_from": iso(when(_get(row, "ZichtbaarVanaf"))),
        "visible_to": iso(when(_get(row, "ZichtbaarTotEnMet"))),
        "sign_up_from": iso(start),
        "sign_up_to": iso(end),
        "min_signups": max(0, _int(_get(row, "MinimumAantalInschrijvingenPerActiviteit")) or 0),
        "max_signups": max(0, _int(_get(row, "MaximumAantalInschrijvingenPerActiviteit")) or 0),
        "signups": max(0, _int(_get(row, "AantalInschrijvingen")) or 0),
        "open": open_now,
        "_self": link_href(row, "Self"),
    }


def activities(raw: object, now: datetime | None = None) -> list[dict]:
    out = [a for a in (activity(row, now) for row in items(raw)) if a is not None]
    return sorted(out, key=lambda a: (a["sign_up_from"] or "", a["id"]))


def activity_elements(raw: object) -> list[dict]:
    out = []
    for row in items(raw):
        element_id = _int(_get(row, "Id"))
        if not element_id:
            continue
        body = to_markup(_get(row, "Details"), limit=4000)
        out.append({
            "id": str(element_id),
            "title": one_line(_get(row, "Titel"), 200) or "Onderdeel",
            "description_markup": body["markup"],
            "links": body["links"],
            "truncated": body["truncated"],
            "start": iso(when(_get(row, "StartInschrijfdatum"))),
            "end": iso(when(_get(row, "EindeInschrijfdatum"))),
            "min_participants": max(0, _int(_get(row, "MinAantalDeelnemers")) or 0),
            "max_participants": max(0, _int(_get(row, "MaxAantalDeelnemers")) or 0),
            "places": max(0, _int(_get(row, "AantalPlaatsenBeschikbaar")) or 0),
            "subscribed": _get(row, "IsIngeschreven") is True,
            "required": _get(row, "IsVerplichtIngeschreven") is True,
            "can_subscribe": _get(row, "IsOpInTeSchrijven") is True,
            "order": _int(_get(row, "Volgnummer")) or 0,
            "_subscribe": link_href(row, "Subscriptions"),
        })
    return sorted(out, key=lambda e: (e["order"], e["id"]))


# -------------------------------------------------------------------- absences
ABSENCE_TYPES = {0: "unknown", 1: "absent", 2: "late", 3: "sick", 4: "removed",
                 6: "exempt", 7: "books", 8: "homework"}


def absence(row: dict) -> dict | None:
    absence_id = _int(_get(row, "Id"))
    if not absence_id:
        return None
    kind = _int(_get(row, "Verantwoordingtype"))
    start = when(_get(row, "Start"))
    end = when(_get(row, "Eind"))
    lesson = _int(_get(row, "Lesuur"))
    appointment_id = _int(_get(row, "AfspraakId"))
    return {
        "id": str(absence_id),
        "type": ABSENCE_TYPES.get(kind, "unknown") if kind is not None else "unknown",
        "start": iso(start),
        "end": iso(end),
        "allowed": _get(row, "Geoorloofd") is not False,
        "description": one_line(_get(row, "Omschrijving"), 200),
        "code": one_line(_get(row, "Code"), 20),
        "lesson": lesson if lesson and lesson > 0 else None,
        "appointment_id": str(appointment_id) if appointment_id else None,
    }


def absences(raw: object) -> list[dict]:
    rows = [a for a in (absence(row) for row in items(raw)) if a is not None]
    return sorted(rows, key=lambda a: (a["start"] or "", a["id"]), reverse=True)
