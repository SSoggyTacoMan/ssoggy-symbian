"""Shared locations and contact cards arrive as something the phone can read and tap."""

from belle_relay import convert

THUMB = "/9j/4AAQSkZJRgABAQAAAQABAAD" * 50  # whatsapp-web.js: a location's body is its map thumbnail


def row(**m):
    base = {"id": "M1", "from": "31600000001@c.us", "timestamp": 1, "body": ""}
    return convert.message_row({**base, **m})


def test_location_becomes_place_and_map_link_not_the_thumbnail():
    r = row(type="location", body=THUMB,
            location={"latitude": 52.3731, "longitude": 4.8922, "description": "Dam Square", "address": "Amsterdam"})
    assert r["type"] == "other"
    assert r["body"] == "Location: Dam Square - Amsterdam\nhttps://maps.google.com/?q=52.373100,4.892200"
    assert "9j" not in r["body"]


def test_location_without_coordinates_is_just_labelled():
    assert row(type="location", body=THUMB)["body"] == "[Location]"
    assert row(type="location", location={"latitude": 999, "longitude": 0})["body"] == "[Location]"


def test_location_without_a_name_still_links():
    assert row(type="location", location={"latitude": -33.5, "longitude": 151})["body"] == (
        "Location\nhttps://maps.google.com/?q=-33.500000,151.000000")


def test_contact_card_shows_name_and_numbers():
    vcard = "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Doe;Jane;;;\r\nFN:Jane Doe\r\nitem1.TEL;waid=31612345678:+31 6 12345678\r\nEND:VCARD"
    assert row(type="contact", body=vcard)["body"] == "Contact: Jane Doe\n+31 6 12345678"


def test_contact_card_with_nothing_useful_is_labelled():
    assert row(type="vcard", body="BEGIN:VCARD\nVERSION:3.0\nEND:VCARD")["body"] == "[Contact]"


def test_other_types_keep_their_labels():
    assert row(type="document", media={"filename": "plan.pdf"})["body"] == "[Document: plan.pdf]"
