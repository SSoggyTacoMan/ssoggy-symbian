"""Turn Spotify's large JSON objects into the small shapes the phone uses.

The phone parses JSON in QML's JavaScript on a 680 MHz ARM11, so every
field it doesn't show is cut here. Every shape is a flat dict of strings,
numbers and booleans (QML ListModel handles nothing deeper well).
"""

from __future__ import annotations

import html
import re
from typing import Any

Obj = dict[str, Any]


def image(images: list[Obj] | None, want: int = 300) -> str:
    """The URL of the image closest to `want` pixels wide, preferring larger."""
    if not images:
        return ""
    sized = [i for i in images if isinstance(i, dict) and i.get("url")]
    if not sized:
        return ""

    def score(img: Obj) -> tuple[int, int]:
        width = img.get("width") or want
        return (0 if width >= want else 1, abs(width - want))

    return min(sized, key=score)["url"]


def artist_names(artists: list[Obj] | None) -> str:
    return ", ".join(a.get("name", "") for a in artists or [] if a.get("name"))


def track(t: Obj | None) -> Obj | None:
    if not t or not t.get("id") and not t.get("uri"):
        return None
    album = t.get("album") or {}
    artists = t.get("artists") or []
    first = (artists[0].get("name") or "") if artists else ""
    return {
        "kind": "track",
        "id": t.get("id") or "",
        "uri": t.get("uri") or "",
        "name": t.get("name") or "",
        "artists": artist_names(artists),
        "artist_id": (artists[0].get("id") or "") if artists else "",
        "album": album.get("name") or "",
        "album_id": album.get("id") or "",
        "img": image(album.get("images")),
        "ms": int(t.get("duration_ms") or 0),
        "explicit": bool(t.get("explicit")),
        "playable": t.get("is_playable", True) is not False,
        "local": bool(t.get("is_local")),
        # Only for names `artists` can't be split back into ("Tyler, The Creator, Kali Uchis").
        **({"artist": first} if ", " in first else {}),
    }


def episode(e: Obj | None, show: Obj | None = None) -> Obj | None:
    """An episode. `show` stands in for e["show"], which Spotify leaves out of
    a show's own episode list."""
    if not e or not e.get("uri"):
        return None
    show = e.get("show") or show or {}
    resume = e.get("resume_point") or {}
    return {
        "kind": "episode",
        "id": e.get("id") or "",
        "uri": e["uri"],
        "name": e.get("name") or "",
        "artists": show.get("name") or "",
        "artist_id": "",
        "album": show.get("name") or "",
        "album_id": "",
        "img": image(e.get("images") or show.get("images")),
        "ms": int(e.get("duration_ms") or 0),
        "explicit": bool(e.get("explicit")),
        "playable": e.get("is_playable", True) is not False,
        "local": False,
        # Where you stopped (needs the user-read-playback-position scope;
        # without it Spotify sends no resume_point and these stay 0/False).
        "resume_ms": int(resume.get("resume_position_ms") or 0),
        "done": bool(resume.get("fully_played")),
        "date": e.get("release_date") or "",
    }


def show(s: Obj | None) -> Obj | None:
    """A podcast."""
    if not s or not s.get("id"):
        return None
    return {
        "kind": "show",
        "id": s["id"],
        "uri": s.get("uri") or f"spotify:show:{s['id']}",
        "name": s.get("name") or "",
        "owner": s.get("publisher") or "",
        "img": image(s.get("images")),
        "count": int(s.get("total_episodes") or 0),
        "desc": _plain(s.get("description") or ""),
    }


def playable(item: Obj | None) -> Obj | None:
    if not item:
        return None
    if item.get("type") == "episode":
        return episode(item)
    return track(item)


def album(a: Obj | None) -> Obj | None:
    if not a or not a.get("id"):
        return None
    date = a.get("release_date") or ""
    return {
        "kind": "album",
        "id": a["id"],
        "uri": a.get("uri") or f"spotify:album:{a['id']}",
        "name": a.get("name") or "",
        "artists": artist_names(a.get("artists")),
        "artist_id": ((a.get("artists") or [{}])[0].get("id") or ""),
        "img": image(a.get("images")),
        "year": date[:4],
        "type": a.get("album_type") or "album",
        "count": int(a.get("total_tracks") or 0),
    }


def artist(a: Obj | None) -> Obj | None:
    if not a or not a.get("id"):
        return None
    return {
        "kind": "artist",
        "id": a["id"],
        "uri": a.get("uri") or f"spotify:artist:{a['id']}",
        "name": a.get("name") or "",
        "img": image(a.get("images")),
        "genres": ", ".join((a.get("genres") or [])[:3]),
    }


def playlist(p: Obj | None, me: str | None = None) -> Obj | None:
    if not p or not p.get("id"):
        return None
    owner = p.get("owner") or {}
    # Feb 2026: the count moved from tracks.total to items.total; accept both.
    counts = p.get("items") if isinstance(p.get("items"), dict) else p.get("tracks")
    count = (counts or {}).get("total") if isinstance(counts, dict) else None
    return {
        "kind": "playlist",
        "id": p["id"],
        "uri": p.get("uri") or f"spotify:playlist:{p['id']}",
        "name": p.get("name") or "",
        "owner": owner.get("display_name") or owner.get("id") or "",
        "img": image(p.get("images")),
        "count": int(count or 0),
        # Spotify only lists the songs of playlists you own or collaborate on.
        "mine": bool(me and owner.get("id") == me) or bool(p.get("collaborative")),
        "desc": _plain(p.get("description") or ""),
    }


def device(d: Obj | None, n8_name: str) -> Obj | None:
    if not d or not d.get("id"):
        return None
    return {
        "id": d["id"],
        "name": d.get("name") or "",
        "type": (d.get("type") or "").lower(),
        "active": bool(d.get("is_active")),
        "volume": d.get("volume_percent"),
        "can_volume": bool(d.get("supports_volume", True)),
        "restricted": bool(d.get("is_restricted")),
        "is_phone": d.get("name") == n8_name,
    }


def paging(items: list[Obj], total: int | None, offset: int, limit: int) -> Obj:
    total = len(items) + offset if total is None else int(total)
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "next": offset + limit if offset + limit < total else None,
    }


def _plain(text: str) -> str:
    """Playlist descriptions are HTML-ish; the phone shows plain text."""
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()
