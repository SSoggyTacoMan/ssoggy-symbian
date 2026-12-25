"""Feed bundles the phone can add in one go: presets/*.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "presets"


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    feeds: tuple[dict, ...]  # {name, url, site, category}


def load(folder: Path = FOLDER) -> dict[str, Preset]:
    found = {}
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        found[path.stem] = Preset(path.stem, data["name"], tuple(data["feeds"]))
    return found
