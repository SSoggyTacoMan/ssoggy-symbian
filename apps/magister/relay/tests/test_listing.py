"""store/: what is ready for Symstore agrees with the app, its build and the relay."""

import json
import re
from pathlib import Path

from symmagister_relay import accounts
from symmagister_relay.config import Config

APP = Path(__file__).resolve().parents[2]
REPO = APP.parents[1]
ENTRY = json.loads((APP / "store" / "catalog-entry.json").read_text(encoding="utf-8"))
TEXT = " ".join((APP / "store" / "README.md").read_text(encoding="utf-8").split())
STRINGS = (APP / "phone" / "qml" / "js" / "strings.js").read_text(encoding="utf-8")


def test_the_entry_matches_the_app_and_its_build():
    pro = (REPO / ENTRY["versionFrom"]).read_text(encoding="utf-8")
    assert re.search(r"TARGET\.UID3 = (\w+)", pro)[1] == ENTRY["uid3"] and f"TARGET = {ENTRY['name']}\n" in pro
    build = (REPO / ".github" / "workflows" / ENTRY["workflow"]).read_text(encoding="utf-8")
    assert f"name: {ENTRY['artifact']}\n" in build and f"--app {ENTRY['id']} " in build
    for extra in ENTRY["extras"]:           # GPL-3.0: the licence travels along
        assert f"out/{extra['src']}\n" in build


def test_the_entry_has_what_the_catalog_wants_and_no_id_is_taken():
    apps = json.loads((REPO / "apps" / "store" / "catalog" / "apps.json").read_text(encoding="utf-8"))["apps"]
    others = [a for a in apps if a["id"] != ENTRY["id"]]
    assert set(others[-1]) <= set(ENTRY)
    for key in ("id", "name", "uid3", "sisFile", "artifact"):
        assert ENTRY[key].lower() not in {a[key].lower() for a in others}
    listed = [a for a in apps if a["id"] == ENTRY["id"]]
    assert listed in ([], [ENTRY])


def test_the_texts_promise_what_the_relay_does():
    cfg = Config()
    assert f"Na {cfg.idle_days} dagen niet gebruiken" in TEXT and f"na {cfg.idle_days} dagen" in STRINGS
    assert f"tot {accounts.IDLE // 60} minuten daarna" in TEXT
    assert f"for {accounts.LINK_TTL // 60} minutes" in TEXT and f"{cfg.max_accounts} phones is the limit" in TEXT
    assert accounts.EMPTY_AFTER == 3600


def test_the_pictures_exist_in_the_harness():
    harness = (APP / "tools" / "uiharness" / "run.py").read_text(encoding="utf-8")
    for name in re.findall(r"`((?:main|open|look)-[\w-]+)`", TEXT):
        scenario, _, shot = name.partition("-")
        words = shot.split("-")             # look's names are made from a list of tabs
        assert f'"{scenario}"' in harness and (f'"{shot}"' in harness or f'"{words[-1]}"' in harness), name
