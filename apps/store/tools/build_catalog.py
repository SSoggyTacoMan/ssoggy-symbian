#!/usr/bin/env python3
"""Pick the newest build of every store app and write the release folder.

Called by .github/workflows/store-release.yml after it has downloaded what is available
into three folders, each with one sub-folder per app id (catalog/apps.json):

  --artifacts DIR   the app's latest build artifact:   DIR/<id>/meta.json + the .sis (+ extras)
  --previous  DIR   the previous store/build-N release: DIR/catalog.json + every asset in it
  --legacy    DIR   the app's old per-app release:       DIR/<id>/meta.json + its assets

For each app the candidate with the highest versionCode wins. On a tie the previous release
wins, so an unchanged app is re-attached byte-identical (same sha256) and phones only
download what changed. Candidates that are unusable are skipped with a warning: no .sis, a
sha256 that no longer matches the previous catalog, a missing licence file, or (Symspot) a
build not signed with the app's own certificate.

Writes OUT/catalog.json, OUT/<sis files>, OUT/notes.md, and the summary file the workflow
reads ({"changed": bool, "apps": [...], "changedApps": [...]}).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Bumping SCHEMA: an older Symstore then reads only the "symstore" entry (Catalog.parseCatalog), so it can
# still update itself. Keep that entry valid under schema 1 (same fields, same types) in any new format.
SCHEMA = 1
# Tie-break order when two candidates are the same build: previous = identical bytes.
PREFERENCE = {"previous": 0, "artifact": 1, "legacy": 2}
CHANGELOG_MAX = 1000
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def warn(msg: str) -> None:
    print(f"::warning::{msg}" if _in_actions() else f"warning: {msg}", file=sys.stderr)


def _in_actions() -> bool:
    import os
    return os.environ.get("GITHUB_ACTIONS") == "true"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def clean_text(s: str, limit: int = CHANGELOG_MAX) -> str:
    """Remote-controlled text ends up on a phone screen: no control characters, bounded."""
    s = "".join(ch for ch in s if ch == "\n" or ch >= " ")
    s = s.strip()
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


@dataclass
class Candidate:
    kind: str                      # artifact | previous | legacy
    app_id: str
    version: str
    version_code: int
    commit: str
    sis_path: Path
    extras: list[tuple[Path, str]] = field(default_factory=list)   # (file, asset name)
    changelog: str = ""

    @property
    def rank(self) -> tuple[int, int]:
        return (self.version_code, -PREFERENCE[self.kind])


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def bare_name(name: object) -> str | None:
    """An output file name must be a bare file name: artifact-controlled names never
    escape the release folder (no '/', '\\', '..' or empty)."""
    if (not isinstance(name, str) or not name or name != Path(name).name
            or name in (".", "..") or "/" in name or "\\" in name):
        return None
    return name


def find_sis(folder: Path, sis_file: str) -> Path | None:
    """The app's .sis: its own name, else the only .sis/.sisx in the folder (renamed on output)."""
    exact = sorted(folder.rglob(sis_file))
    if exact:
        return exact[0]
    others = sorted(p for p in folder.rglob("*") if p.suffix.lower() in (".sis", ".sisx"))
    return others[0] if len(others) == 1 else None


def _extras(folder: Path, app: dict, from_previous: bool) -> list[tuple[Path, str]] | None:
    out = []
    for extra in app.get("extras", []):
        name = extra["as"] if from_previous else extra["src"]
        out_name = bare_name(extra["as"])
        if out_name is None:
            return None
        hits = sorted(folder.rglob(name))
        if not hits:
            return None
        out.append((hits[0], out_name))
    return out


def load_meta_candidate(kind: str, root: Path, app: dict) -> Candidate | None:
    folder = root / app["id"]
    if not folder.is_dir():
        return None
    meta_file = next(iter(sorted(folder.rglob("meta.json"))), None)   # artifacts nest it under out/ etc.
    meta = _read_json(meta_file) if meta_file else None
    if not meta:
        warn(f"{app['id']}: no meta.json in the {kind} download, skipping it")
        return None
    code = meta.get("versionCode")
    version = meta.get("version")
    if not isinstance(code, int) or isinstance(code, bool) or code < 1 or not isinstance(version, str):
        warn(f"{app['id']}: bad meta.json in the {kind} download, skipping it")
        return None
    required = app.get("requireSigner")
    if required and meta.get("signer") != required:
        warn(f"{app['id']}: build {code} is signed by {meta.get('signer')!r}, not {required!r}; skipping it")
        return None
    sis = find_sis(folder, app["sisFile"])
    if not sis:
        warn(f"{app['id']}: no {app['sisFile']} in the {kind} download, skipping it")
        return None
    extras = _extras(folder, app, from_previous=False)
    if extras is None:
        warn(f"{app['id']}: licence files missing in the {kind} download, skipping it")
        return None
    return Candidate(kind, app["id"], version, code, str(meta.get("commit", ""))[:40], sis, extras)


def load_previous(root: Path | None, apps: list[dict]) -> tuple[dict, dict[str, Candidate]]:
    """The previous catalog plus a candidate per app, each verified against its recorded sha256."""
    if not root or not (root / "catalog.json").is_file():
        return {}, {}
    catalog = _read_json(root / "catalog.json") or {}
    by_id = {a["id"]: a for a in apps}
    found: dict[str, Candidate] = {}
    for entry in catalog.get("apps", []):
        app = by_id.get(entry.get("id"))
        if not app:
            continue
        sis = root / str(entry.get("sisFile", ""))
        if not sis.is_file() or sha256_of(sis) != entry.get("sha256"):
            warn(f"{app['id']}: the previous release's {entry.get('sisFile')} is missing or fails its sha256, ignoring it")
            continue
        extras = _extras(root, app, from_previous=True)
        if extras is None:
            warn(f"{app['id']}: the previous release lacks its licence files, ignoring it")
            continue
        found[app["id"]] = Candidate("previous", app["id"], str(entry["version"]), int(entry["versionCode"]),
                                     str(entry.get("commit", "")), sis, extras, str(entry.get("changelog", "")))
    return catalog, found


def choose(cands: list[Candidate]) -> Candidate | None:
    return max(cands, key=lambda c: c.rank) if cands else None


def entry_for(app: dict, cand: Candidate, changelog: str) -> dict:
    return {
        "id": app["id"],
        "name": app["name"],
        "uid3": app["uid3"],
        "version": cand.version,
        "versionCode": cand.version_code,
        "sisFile": app["sisFile"],
        "size": cand.sis_path.stat().st_size,
        "sha256": sha256_of(cand.sis_path),
        "changelog": changelog,
        "minFirmware": app.get("minFirmware", ""),
        "commit": cand.commit,
    }


def notes_for(tag: str, entries: list[dict], changed: list[str], extras: list[str]) -> str:
    lines = [f"Symbian app store, `{tag}`.", ""]
    lines += ["| App | Version | Build | |", "|---|---|---|---|"]
    for e in entries:
        mark = "new" if e["id"] in changed else ""
        lines.append(f"| {e['name']} | {e['version']} | {e['versionCode']} | {mark} |")
    lines += [
        "",
        "**First install:** put `Symstore.sis` on the phone and open it (Settings > Application manager >"
        " Installation settings > Software installation: *All*). Everything else installs from inside Symstore.",
        "",
        "No network on the phone, or no working TLS to GitHub yet? `Symstore-full.sis` (attached a few minutes"
        " after the release) is the same manager with these apps inside it: it installs them from itself and goes"
        " online only to look for something newer.",
        "",
        "Each app's `.sis` is attached unchanged for anyone who wants one by itself; `catalog.json` is what"
        " Symstore reads (sha256 of every file is in it).",
    ]
    if extras:
        lines += ["", "Licence files for the GPL-3.0 app Symspot: " + ", ".join(f"`{e}`" for e in extras) + "."]
    return "\n".join(lines) + "\n"


def build(config: dict, artifacts: Path | None, previous: Path | None, legacy: Path | None,
          out: Path, tag: str, changelog_dir: Path | None, now: str) -> dict:
    apps = config["apps"]
    prev_catalog, prev_cands = load_previous(previous, apps)
    prev_codes = {e.get("id"): e.get("versionCode") for e in prev_catalog.get("apps", [])}

    out.mkdir(parents=True, exist_ok=True)
    entries: list[dict] = []
    changed: list[str] = []
    extra_assets: list[str] = []
    for app in apps:
        cands: list[Candidate] = []
        if app["id"] in prev_cands:
            cands.append(prev_cands[app["id"]])
        for kind, root in (("artifact", artifacts), ("legacy", legacy)):
            if root:
                c = load_meta_candidate(kind, root, app)
                if c:
                    cands.append(c)
        best = choose(cands)
        if not best:
            warn(f"{app['id']}: no usable build anywhere, leaving it out of the catalog")
            continue
        is_new = best.kind != "previous"
        changelog = best.changelog
        if is_new:
            note = (changelog_dir / f"{app['id']}.txt") if changelog_dir else None
            changelog = clean_text(note.read_text(encoding="utf-8")) if note and note.is_file() else ""
            if not changelog and best.kind == "legacy":
                changelog = "Carried over from the app's own releases."
        sis_name = bare_name(app["sisFile"])
        if sis_name is None:
            warn(f"{app['id']}: sisFile {app['sisFile']!r} is not a bare file name, skipping the app")
            continue
        shutil.copyfile(best.sis_path, out / sis_name)
        for src, name in best.extras:
            if bare_name(name) is None:   # belt and braces: extras were checked at load
                warn(f"{app['id']}: extra asset {name!r} is not a bare file name, skipping it")
                continue
            shutil.copyfile(src, out / name)
            extra_assets.append(name)
        entry = entry_for(app, best, changelog)
        entries.append(entry)
        if is_new and prev_codes.get(app["id"]) != best.version_code:
            changed.append(app["id"])
        print(f"{app['id']}: build {best.version_code} from {best.kind}"
              f"{' (new)' if app['id'] in changed else ''}")

    if not entries:
        raise SystemExit("no app has a usable build: nothing to release")
    removed = [i for i in prev_codes if i not in {e["id"] for e in entries}]
    did_change = bool(changed) or bool(removed) or not prev_catalog
    catalog = {"schema": SCHEMA, "release": tag, "generated": now, "apps": entries}
    (out / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    (out / "notes.md").write_text(notes_for(tag, entries, changed, sorted(set(extra_assets))), encoding="utf-8")
    return {"changed": did_change, "apps": [e["id"] for e in entries], "changedApps": changed}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=Path(__file__).resolve().parent.parent / "catalog" / "apps.json")
    ap.add_argument("--artifacts", type=Path)
    ap.add_argument("--previous", type=Path)
    ap.add_argument("--legacy", type=Path)
    ap.add_argument("--changelog-dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tag", required=True, help="release tag, e.g. store/build-3")
    ap.add_argument("--summary", type=Path, required=True)
    ap.add_argument("--now", default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    args = ap.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    summary = build(config, args.artifacts, args.previous, args.legacy, args.out, args.tag,
                    args.changelog_dir, args.now)
    args.summary.write_text(json.dumps(summary) + "\n", encoding="utf-8")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
