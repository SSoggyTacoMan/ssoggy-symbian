"""Raw Magister rows -> phone JSON. Plan §6.8 item 5."""

from datetime import date, datetime, timezone

import pytest

from symmagister_relay import normalize as n
from symmagister_relay.errors import RelayError


def lesson(start, end, **kw):
    return {"Id": kw.pop("Id", 1), "Start": start, "Einde": end, "LesuurVan": 1, "LesuurTotMet": 1, "Status": 1, "Type": 13,
            "InfoType": 0, "Lokatie": "A1", "Vakken": [{"Id": 1, "Naam": "wiskunde B"}],
            "Docenten": [{"Id": 1, "Naam": "Mevr. Jansen"}], **kw}


def day(*rows, on="2026-12-17"):
    return n.schedule({"Items": list(rows)})[on]


# ---------------------------------------------------------------- times
@pytest.mark.parametrize("raw, iso", [
    ("2026-12-17T07:30:00.0000000Z", "2026-12-17T08:30:00+01:00"),
    ("2026-07-01T06:30:00Z", "2026-07-01T08:30:00+02:00"),
    ("2026-12-17T08:30:00", "2026-12-17T08:30:00+01:00"),           # no zone: Dutch time already
    ("2026-12-17T09:30:00+02:00", "2026-12-17T08:30:00+01:00"),
    ("2026-12-17T02:30:00-0500", "2026-12-17T08:30:00+01:00"),
    ("2026-12-17", "2026-12-17T00:00:00+01:00"),
])
def test_when(raw, iso):
    assert n.iso(n.when(raw)) == iso


@pytest.mark.parametrize("raw", [None, "", 5, "morgen", "0001-01-01T00:00:00", "2026-13-01T00:00:00Z",
                                 "2026-12-17T08:30:00+99:00"])
def test_when_there_is_no_time(raw):
    assert n.when(raw) is None


# ---------------------------------------------------------------- schedule
def test_lesson_fields():
    item = day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", Id=123456, InfoType=2,
                      Inhoud="<p>Proefwerk H3</p>Rekenmachine toegestaan"))["items"][0]
    assert n.public(item) == {
        "id": "123456", "kind": "test", "label": "Proefwerk", "title": "Wiskunde B", "subject": "Wiskunde B",
        "location": "A1", "teachers": ["Mevr. Jansen"], "start": "2026-12-17T08:30:00+01:00",
        "end": "2026-12-17T09:20:00+01:00", "all_day": False, "period_label": "1", "status": "normal", "done": False,
        "homework": None, "note": "Proefwerk H3\n\nRekenmachine toegestaan"}


@pytest.mark.parametrize("info, kind", [(0, "lesson"), (1, "homework"), (2, "test"), (3, "test"), (4, "test"),
                                        (5, "test"), (6, "lesson"), (99, "lesson"), (None, "lesson")])
def test_kinds(info, kind):
    assert day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", InfoType=info))["items"][0]["kind"] == kind


@pytest.mark.parametrize("status, word", [(1, "normal"), (2, "normal"), (3, "changed"), (4, "cancelled"),
                                          (5, "cancelled"), (7, "normal"), (9, "changed"), (10, "changed"), (None, "normal")])
def test_status(status, word):
    assert day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", Status=status))["items"][0]["status"] == word


def test_homework_goes_to_its_own_field():
    item = day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", InfoType=1, Inhoud="Maak 1 &amp; 2", Afgerond=True))["items"][0]
    assert (item["homework"], item["note"], item["done"]) == ("Maak 1 & 2", None, True)


def test_an_appointment_without_a_subject():
    item = day({"Id": 5, "Start": "2026-12-17T12:00:00Z", "Einde": "2026-12-17T13:00:00Z", "Type": 1,
                "Omschrijving": "Tandarts", "Lokalen": [{"Naam": "Balie"}]})["items"][0]
    assert (item["kind"], item["title"], item["subject"], item["location"], item["period_label"]) == (
        "other", "Tandarts", "", "Balie", None)


def test_block_hours_merge():
    rows = day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", Id=1),
               lesson("2026-12-17T08:20:00Z", "2026-12-17T09:10:00Z", Id=2, LesuurVan=2, LesuurTotMet=2),
               lesson("2026-12-17T09:15:00Z", "2026-12-17T10:05:00Z", Id=3, LesuurVan=3, LesuurTotMet=3))
    assert len(rows["items"]) == 1 and rows["breaks"] == []
    assert (rows["items"][0]["id"], rows["items"][0]["period_label"], rows["items"][0]["end"]) == (
        "1", "1-3", "2026-12-17T11:05:00+01:00")


@pytest.mark.parametrize("change", [{"Status": 4}, {"Lokatie": "B2"}, {"InfoType": 1}, {"Docenten": []},
                                    {"Vakken": [{"Naam": "Engels"}]}, {"Inhoud": "neem je boek mee"}])
def test_different_lessons_do_not_merge(change):
    rows = day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z"),
               lesson("2026-12-17T08:20:00Z", "2026-12-17T09:10:00Z", Id=2, **change))
    assert len(rows["items"]) == 2


def test_breaks():
    rows = day(lesson("2026-12-17T09:30:00Z", "2026-12-17T10:20:00Z", Id=3),         # not in order
               lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", Id=1),
               lesson("2026-12-17T08:20:00Z", "2026-12-17T09:15:00Z", Id=2, Lokatie="B2"),
               lesson("2026-12-17T10:34:00Z", "2026-12-17T11:00:00Z", Id=4, Lokatie="B2"))   # 14 minutes: no break
    assert [i["id"] for i in rows["items"]] == ["1", "2", "3", "4"]
    assert rows["breaks"] == [{"start": "2026-12-17T10:15:00+01:00", "end": "2026-12-17T10:30:00+01:00"}]


def test_a_break_never_overlaps_a_long_item():
    rows = day(lesson("2026-12-17T07:30:00Z", "2026-12-17T11:00:00Z", Id=1, Lokatie="Aula"),
               lesson("2026-12-17T08:00:00Z", "2026-12-17T08:30:00Z", Id=2),
               lesson("2026-12-17T11:20:00Z", "2026-12-17T12:00:00Z", Id=3))
    assert rows["breaks"] == [{"start": "2026-12-17T12:00:00+01:00", "end": "2026-12-17T12:20:00+01:00"}]


def test_a_school_trip_is_on_every_day():
    trip = {"Id": 9, "Start": "2026-12-15T23:00:00Z", "Einde": "2026-12-18T23:00:00Z", "DuurtHeleDag": True,
            "Omschrijving": "Studiereis"}
    days = n.schedule({"Items": [trip, lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z")]})
    assert list(days) == ["2026-12-16", "2026-12-17", "2026-12-18"]
    assert [i["title"] for i in days["2026-12-17"]["items"]] == ["Studiereis", "Wiskunde B"]
    assert days["2026-12-17"]["breaks"] == [] and all(d["items"][0]["all_day"] for d in days.values())


def test_a_party_past_midnight_is_on_one_day():
    days = n.schedule({"Items": [lesson("2026-12-17T19:00:00Z", "2026-12-18T00:00:00Z")]})
    assert list(days) == ["2026-12-17"] and not days["2026-12-17"]["items"][0]["all_day"]


def test_rows_without_a_start_and_odd_values_are_survivable():
    rows = {"Items": [{"Id": 1}, "x", None, lesson("2026-12-17T07:30:00Z", None, Vakken=None, Docenten="x", Lokatie=None,
                                                 LesuurVan="3", LesuurTotMet=None, InfoType="2", Id="77")]}
    item = n.schedule(rows)["2026-12-17"]["items"][0]
    assert (item["id"], item["kind"], item["period_label"], item["start"]) == ("77", "test", "3", item["end"])


@pytest.mark.parametrize("raw", [None, [], {}, {"Items": None}, "x", {"Message": "nee"}])
def test_a_missing_list_means_magister_changed(raw):
    with pytest.raises(RelayError) as e:
        n.schedule(raw)
    assert e.value.code == "upstream_changed" and e.value.stale_ok


def test_now_and_next():
    days = [{"items": day(lesson("2026-12-17T07:30:00Z", "2026-12-17T08:20:00Z", Id=1),
                          lesson("2026-12-17T08:20:00Z", "2026-12-17T09:10:00Z", Id=2, Status=4),
                          lesson("2026-12-17T09:30:00Z", "2026-12-17T10:20:00Z", Id=3))["items"]}]

    def at(hour, minute):
        return n.now_and_next(days, datetime(2026, 12, 17, hour, minute, tzinfo=timezone.utc))
    assert at(7, 0) == (None, "1")
    assert at(7, 30) == ("1", "3")
    assert at(8, 20) == (None, "3")         # the 2nd hour is cancelled
    assert at(10, 0) == ("3", None)
    assert at(10, 20) == (None, None)


# ---------------------------------------------------------------- account
def test_account_and_rights():
    raw = {"Persoon": {"Id": 5, "Roepnaam": "Noor", "Tussenvoegsel": "van der", "Achternaam": "Berg"},
           "Groep": [{"Privileges": [{"Naam": "Cijfers", "AccessType": ["Read"]}]},
                     {"Privileges": [{"Naam": "Cijfers", "AccessType": ["Read", "Update"]}, {"Naam": "X", "AccessType": None}]}]}
    assert n.account(raw) == {"person_id": 5, "name": "Noor van der Berg", "permissions": {"Cijfers": ["Read", "Update"]}}
    with pytest.raises(RelayError):
        n.account({"Persoon": {}})


def test_hidden_children_stay_hidden():
    raw = {"Items": [{"Id": 1, "Roepnaam": "A"}, {"Id": 2, "Roepnaam": "B", "ZichtbaarVoorOuder": False}, {"Roepnaam": "C"}]}
    assert n.children(raw) == [{"id": "1", "name": "A"}]


# ---------------------------------------------------------------- grades
@pytest.mark.parametrize("raw, value", [("7,5", 7.5), ("10,0", 10.0), ("7.5", 7.5), (" 6 ", 6.0), ("85", 85.0),
                                        ("V", None), ("6V", None), ("", None), (None, None), ("1,2,3", None), ("101", None),
                                        ("-1", None), ("1e5", None), ("\u0667", None)])
def test_number(raw, value):
    assert n.number(raw) == value


def grade(number, value, **kw):
    return {"CijferId": number, "CijferStr": value, "Vak": {"Id": 1, "Omschrijving": "Wiskunde B", "Volgnr": 2},
            "CijferKolom": {"Id": 100 + number, "KolomSoort": 1, "KolomKop": "T1"}, "TeltMee": True,
            "DatumIngevoerd": f"2026-12-{number:02d}T10:00:00Z", **kw}


def test_grade_fields():
    kept = n.grade_list({"Items": [grade(5, "7,5", Weging=3, Docent="J. Kuipers", CijferPeriode={"Naam": "P2"})]})
    out = n.public(n.grades(kept, {}))
    assert out["grades"] == [{
        "id": "5", "subject_id": "1", "subject": "Wiskunde B", "value": "7.5", "number": 7.5, "sufficient": True,
        "weight": 3.0, "date": "2026-12-05", "test_date": None, "description": "T1", "counts": True, "exempt": False,
        "to_catch_up": False, "retake": False, "period": "P2"}]
    assert out["subjects"] == [{
        "id": "1", "name": "Wiskunde B", "teacher": "J. Kuipers", "average_magister": None, "average": 7.5,
        "average_unweighted": 7.5, "points": 22.5, "weight_sum": 3.0, "weights_complete": True, "grades": ["5"]}]


def _subject(rows, columns=None):
    return n.grades(n.grade_list({"Items": rows}), columns or {})["subjects"][0]


def test_averages():
    s = _subject([grade(1, "8,0", Weging=1), grade(2, "5,0", Weging=3), grade(3, "V", Weging=2),
                  grade(4, "1,0", Weging=5, TeltMee=False), grade(5, "1,0", Weging=5, Vrijstelling=True)])
    assert (s["average"], s["average_unweighted"], s["points"], s["weight_sum"]) == (5.75, 6.5, 23.0, 4.0)
    assert len(s["grades"]) == 5


def test_no_weighted_average_until_every_weight_is_known():
    rows = [grade(1, "8,0", Weging=1), grade(2, "5,0")]
    s = _subject(rows)
    assert (s["average"], s["average_unweighted"], s["points"], s["weights_complete"]) == (None, 6.5, None, False)
    s = _subject(rows, {"102": {"weight": 3, "description": "Proefwerk H1", "test_date": "2026-12-01"}})
    assert s["average"] == 5.75 and s["weights_complete"]


def test_no_average_without_counting_numbers():
    s = _subject([grade(1, "V", Weging=1), grade(2, "8,0", Weging=2, TeltMee=False)])
    assert (s["average"], s["average_unweighted"], s["weight_sum"]) == (None, None, 0)
    assert _subject([grade(1, "8,0", Weging=0)])["average"] is None


def test_magisters_own_average_is_kept_apart():
    average = {"Id": 7, "KolomSoort": 2}
    s = _subject([grade(3, "6,2", CijferKolom=average), grade(9, "6,4", CijferKolom=average), grade(5, "7,0", Weging=1)])
    assert s["average_magister"] == "6,4" and s["grades"] == ["5"]


def test_empty_columns_are_left_out_but_a_missed_test_is_not():
    kept = n.grade_list({"Items": [grade(1, ""), grade(2, None), grade(3, "", Inhalen=True)]})
    assert [(g["id"], g["value"], g["to_catch_up"]) for g in kept["grades"]] == [("3", None, True)]


def test_years():
    raw = {"items": [
        {"id": 1, "begin": "2025-08-01", "einde": "2026-07-31", "groep": {"code": "4v1"}},
        {"id": 2, "begin": "2026-08-01", "einde": "2027-07-31", "groep": {"omschrijving": "5v2"}, "isHoofdAanmelding": True},
        {"id": 3, "begin": "2026-08-01", "einde": "2027-07-31", "isHoofdAanmelding": False}, {"id": 4}]}
    rows = n.years(raw)
    assert [(y["id"], y["label"]) for y in rows] == [("2", "2026/2027 \u00b7 5v2"), ("3", "2026/2027"), ("1", "2025/2026 \u00b7 4v1")]
    assert n.current_year(rows, date(2026, 12, 17))["id"] == "2"
    assert n.current_year(rows, date(2026, 3, 1))["id"] == "1"
    assert n.current_year(rows, date(2030, 1, 1))["id"] == "2"      # none running: the newest
    assert n.current_year([], date(2026, 1, 1)) is None


# ---------------------------------------------------------------- messages
def test_message_summary():
    raw = {"items": [{"id": 4411, "onderwerp": "Uitje &amp; museum", "afzender": {"naam": "Dhr. de Vries"}, "isGelezen": False,
                      "heeftBijlagen": True, "verzondenOp": "2026-12-15T13:02:00Z",
                      "links": {"self": {"href": "/api/berichten/berichten/4411"}}}]}
    row = n.messages(raw)[0]
    assert row["_self"] == "/api/berichten/berichten/4411"
    assert n.public(row) == {"id": "4411", "subject": "Uitje & museum", "from": "Dhr. de Vries",
                             "date": "2026-12-15T14:02:00+01:00", "unread": True, "priority": False,
                             "has_attachments": True, "preview": ""}


def test_attachments_are_counted_and_named_safely():
    raw = {"items": [{"id": i, "naam": "a.pdf", "contentType": "application/pdf", "grootte": 5} for i in range(1, 40)]}
    assert len(n.attachments(raw)) == n.MAX_FILES
    row = n.attachments({"items": [{"id": 1, "naam": "x", "contentType": "text/html\r\nX-Evil: 1", "grootte": -4}]})[0]
    assert (row["mime"], row["size"]) == ("application/octet-stream", 0)


@pytest.mark.parametrize("raw, name", [
    ("verslag.docx", "verslag.docx"), ("../../etc/passwd", "passwd"), ("C:\\temp\\a.txt", "a.txt"),
    ("a\r\nSet-Cookie: x=1.pdf", "a Set-Cookie_ x=1.pdf"), ('"<x>|?*.pdf', "__x____.pdf"), ("", "bijlage"), ("..", "bijlage"),
    (None, "bijlage"), ("caf\u00e9.pdf", "caf\u00e9.pdf"), ("a" * 300 + ".pdf", "a" * 96 + ".pdf")])
def test_file_names(raw, name):
    assert n.file_name(raw) == name


# ---------------------------------------------------------------- assignments, studiewijzers, activities, absences
def test_assignments_statuses_text_and_order():
    raw = {"Items": [
        {"Id": 3, "Titel": "Verslag", "Vak": "Natuurkunde", "InleverenVoor": "2026-12-17T22:59:00Z",
         "IngeleverdOp": "2026-12-16T09:00:00Z", "StatusLaatsteOpdrachtVersie": 1, "LaatsteOpdrachtVersienummer": 2,
         "Docenten": [{"Naam": "R. Bakker"}], "Omschrijving": "<p>Lever <b>in</b>.</p>", "MagInleveren": False},
        {"Id": 1, "Titel": "Open opdracht", "Vak": "Geschiedenis", "InleverenVoor": "2026-12-20T22:59:00Z",
         "StatusLaatsteOpdrachtVersie": 2, "MagInleveren": True, "Omschrijving": "Tekst"},
        {"Id": 2, "Titel": "Beoordeeld", "InleverenVoor": "2026-12-10T22:59:00Z", "BeoordeeldOp": "2026-12-12T10:00:00Z",
         "Beoordeling": "<p>Goed</p>"},
        {"Id": 4, "Titel": "Dicht", "InleverenVoor": "2026-12-01T22:59:00Z", "Afgesloten": True},
        {"Id": 5, "Titel": "Te laat", "InleverenVoor": "2026-12-02T22:59:00Z",
         "StatusLaatsteOpdrachtVersie": 4, "MagInleveren": False},
        {"Id": 0, "Titel": "zonder id"},
    ]}
    rows = n.assignments(raw)
    assert [r["id"] for r in rows] == ["4", "5", "2", "3", "1"]
    by_id = {r["id"]: r for r in rows}
    assert by_id["1"]["status"] == "open" and by_id["1"]["can_submit"] is True
    assert by_id["2"]["status"] == "graded" and by_id["2"]["feedback"] == "Goed"
    assert by_id["3"]["status"] == "submitted" and by_id["3"]["description"] == "Lever in."
    assert by_id["3"]["due"] == "2026-12-17T23:59:00+01:00"
    assert by_id["3"]["submitted_at"] == "2026-12-16T10:00:00+01:00"
    assert by_id["3"]["teachers"] == ["R. Bakker"] and by_id["3"]["version"] == 2
    assert by_id["4"]["status"] == "closed" and by_id["4"]["closed"] is True
    assert by_id["5"]["status"] == "open"
    with pytest.raises(RelayError) as exc:
        n.assignments({"geen": "Items"})
    assert exc.value.code == "upstream_changed"


def test_study_guides_use_links_list_and_sanitize_sections():
    raw = {"Items": [{"Id": 12, "Titel": "Wiskunde <b>H4</b>", "Van": "2026-12-01T00:00:00Z",
                      "TotEnMet": "2027-01-01T00:00:00Z", "IsZichtbaar": True, "InLeerlingArchief": False,
                      "Links": [{"Rel": "Self", "Href": "/api/leerlingen/1/studiewijzers/12"}]}]}
    item = n.study_items(raw, "studiewijzer")[0]
    assert item["_href"] == "/api/leerlingen/1/studiewijzers/12"
    assert n.public(item) == {"id": "12", "kind": "studiewijzer", "title": "Wiskunde <b>H4</b>",
                              "from": "2026-12-01T01:00:00+01:00", "to": "2027-01-01T01:00:00+01:00",
                              "visible": True, "archived": False}
    detail = n.study_detail({"IsZichtbaar": True, "Onderdelen": {"Items": [
        {"Id": 2, "Titel": "Twee", "Volgnummer": 2, "Omschrijving": '<p>Lees <a href="https://x.test/">dit</a></p>'},
        {"Id": 1, "Titel": "Een", "Volgnummer": 1, "Kleur": 3,
         "Omschrijving": "<p>Maak opdracht 1</p><script>alert(1)</script>"}]}}, item)
    assert [s["title"] for s in detail["sections"]] == ["Een", "Twee"]
    assert detail["sections"][0]["body_markup"] == "Maak opdracht 1" and detail["sections"][0]["color"] == 3
    assert detail["sections"][1]["links"] == [{"text": "dit", "url": "https://x.test/"}]


def test_activities_and_elements():
    raw = {"Items": [
        {"Id": 20, "Titel": "Reis", "Details": "<p>Doe mee</p>", "ZichtbaarVanaf": "2026-11-01T00:00:00Z",
         "ZichtbaarTotEnMet": "2027-01-01T00:00:00Z", "MinimumAantalInschrijvingenPerActiviteit": 0,
         "MaximumAantalInschrijvingenPerActiviteit": 50, "Status": 0, "StartInschrijfdatum": "2026-12-01T00:00:00Z",
         "EindeInschrijfdatum": "2026-12-31T00:00:00Z", "Toegangstype": 1, "AantalInschrijvingen": 1,
         "Links": [{"Rel": "Self", "Href": "/api/personen/1/activiteiten/20"}]}]}
    now = n.when("2026-12-15T10:00:00+01:00")
    item = n.activities(raw, now)[0]
    assert item["open"] is True and item["max_signups"] == 50 and item["signups"] == 1
    assert item["_self"] == "/api/personen/1/activiteiten/20"
    assert n.activities(raw, n.when("2027-01-15T10:00:00+01:00"))[0]["open"] is False
    elements = n.activity_elements({"Items": [
        {"Id": 51, "Titel": "Bus 2", "Volgnummer": 2, "Details": "Tweede bus", "StartInschrijfdatum": "2026-12-01T00:00:00Z",
         "EindeInschrijfdatum": "2026-12-31T00:00:00Z", "MinAantalDeelnemers": 1, "MaxAantalDeelnemers": 40,
         "AantalPlaatsenBeschikbaar": 39, "IsIngeschreven": True, "IsVerplichtIngeschreven": False,
         "IsOpInTeSchrijven": True, "Links": [{"Rel": "Subscriptions", "Href": "/api/inschrijvingen/20/51/aanmelden"}]},
        {"Id": 50, "Titel": "Bus 1", "Volgnummer": 1, "IsOpInTeSchrijven": False}]})
    assert [e["id"] for e in elements] == ["50", "51"]
    assert elements[1]["subscribed"] is True and elements[1]["places"] == 39
    assert elements[1]["_subscribe"] == "/api/inschrijvingen/20/51/aanmelden"
    assert elements[0]["can_subscribe"] is False and elements[0]["subscribed"] is False


def test_absences_types_and_order():
    raw = {"Items": [
        {"Id": 1, "Start": "2026-12-15T07:25:00Z", "Eind": "2026-12-15T07:30:00Z", "Lesuur": 1, "Geoorloofd": True,
         "AfspraakId": 99, "Omschrijving": "Te laat", "Verantwoordingtype": 2, "Code": "T2"},
        {"Id": 2, "Start": "2026-12-10T07:30:00Z", "Eind": "2026-12-10T13:20:00Z", "Lesuur": 0, "Geoorloofd": False,
         "Omschrijving": "Afwezig", "Verantwoordingtype": 1, "Code": "A"},
        {"Id": 3, "Start": "2026-12-12T07:30:00Z", "Verantwoordingtype": 99}]}
    rows = n.absences(raw)
    assert [r["id"] for r in rows] == ["1", "3", "2"]
    assert rows[0] == {"id": "1", "type": "late", "start": "2026-12-15T08:25:00+01:00",
                       "end": "2026-12-15T08:30:00+01:00", "allowed": True, "description": "Te laat", "code": "T2",
                       "lesson": 1, "appointment_id": "99"}
    assert rows[1]["type"] == "unknown" and rows[1]["allowed"] is True and rows[1]["lesson"] is None
    assert rows[2]["type"] == "absent" and rows[2]["allowed"] is False
