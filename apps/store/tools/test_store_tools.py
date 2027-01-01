"""Tests for make_meta.py and build_catalog.py.   python3 -m unittest discover -s apps/store/tools"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import build_catalog as bc
import make_meta as mm
import sis_version as sv

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "catalog" / "apps.json").read_text())
NOW = "2026-12-08T12:00:00Z"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Env:
    """A scratch tree with artifacts/, previous/, legacy/ and out/."""

    def __init__(self, tmp: Path):
        self.root = tmp
        self.artifacts, self.previous, self.legacy, self.out = (tmp / n for n in ("artifacts", "previous", "legacy", "out"))
        self.changelogs = tmp / "changelogs"
        self.changelogs.mkdir()

    def app(self, app_id: str) -> dict:
        return next(a for a in CONFIG["apps"] if a["id"] == app_id)

    def put_build(self, root: Path, app_id: str, code: int, payload: bytes, version="1.0.0", signer=None, nest=""):
        app = self.app(app_id)
        d = root / app_id / nest
        d.mkdir(parents=True, exist_ok=True)
        meta = {"schema": 1, "id": app_id, "version": version, "versionCode": code, "commit": "abc1234"}
        if signer:
            meta["signer"] = signer
        (d / "meta.json").write_text(json.dumps(meta))
        (d / app["sisFile"]).write_bytes(payload)
        for extra in app["extras"]:
            (d / extra["src"]).write_text("licence " + extra["src"])

    def put_previous(self, builds: dict[str, tuple[int, bytes]]):
        self.previous.mkdir(parents=True, exist_ok=True)
        entries = []
        for app_id, (code, payload) in builds.items():
            app = self.app(app_id)
            (self.previous / app["sisFile"]).write_bytes(payload)
            for extra in app["extras"]:
                (self.previous / extra["as"]).write_text("licence")
            entries.append({"id": app_id, "name": app["name"], "uid3": app["uid3"], "version": "1.0.0",
                            "versionCode": code, "sisFile": app["sisFile"], "size": len(payload),
                            "sha256": sha(payload), "changelog": "old notes", "minFirmware": "", "commit": "old"})
        (self.previous / "catalog.json").write_text(json.dumps({"schema": 1, "release": "store/build-1", "apps": entries}))

    def run(self, **kw):
        return bc.build(CONFIG, self.artifacts, self.previous, self.legacy, self.out, "store/build-2",
                        self.changelogs, NOW)

    def catalog(self) -> dict:
        return json.loads((self.out / "catalog.json").read_text())

    def entry(self, app_id: str) -> dict:
        return next(e for e in self.catalog()["apps"] if e["id"] == app_id)


class BuildCatalogTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.env = Env(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_bare_name_rejects_paths_and_accepts_plain_files(self):
        self.assertEqual(bc.bare_name("Symstore.sis"), "Symstore.sis")
        for bad in ("", ".", "..", "../evil.sis", "a/b.sis", "a\\b.sis", "sub/dir", None, 42):
            self.assertIsNone(bc.bare_name(bad), bad)

    def test_extra_asset_with_path_name_is_refused_and_writes_nothing(self):
        cfg = json.loads(json.dumps(CONFIG))
        spot = next(a for a in cfg["apps"] if a["id"] == "symspot")
        spot["extras"][0]["as"] = "../evil.txt"          # artifact-controlled name must stay in OUT
        e = self.env
        e.put_build(e.artifacts, "symchat", 1, b"c")   # keep the catalog non-empty
        e.put_build(e.artifacts, "symspot", 2, b"sis-bytes", signer="symspot")
        result = bc.build(cfg, e.artifacts, e.previous, e.legacy, e.out, "store/build-2", e.changelogs, NOW)
        self.assertNotIn("symspot", result["apps"])
        self.assertNotIn("symspot", [en["id"] for en in e.catalog()["apps"]])
        self.assertFalse((e.root / "evil.txt").exists())   # nothing escaped the release folder
        self.assertFalse(list(e.out.glob("*evil*")))

    def test_new_artifact_beats_previous_and_is_listed_as_changed(self):
        e = self.env
        e.put_previous({"symchat": (33, b"old")})
        e.put_build(e.artifacts, "symchat", 34, b"new", version="1.1.0")
        (e.changelogs / "symchat.txt").write_text("Fix chat list\n")
        summary = e.run()
        self.assertEqual(summary["changedApps"], ["symchat"])
        self.assertTrue(summary["changed"])
        entry = e.entry("symchat")
        self.assertEqual((entry["versionCode"], entry["sha256"], entry["size"]), (34, sha(b"new"), 3))
        self.assertEqual(entry["changelog"], "Fix chat list")
        self.assertEqual((e.out / "Symchat.sis").read_bytes(), b"new")

    def test_same_build_keeps_previous_bytes_and_reports_no_change(self):
        e = self.env
        e.put_previous({"symchat": (33, b"old")})
        e.put_build(e.artifacts, "symchat", 33, b"rebuilt-with-other-timestamp")
        summary = e.run()
        self.assertFalse(summary["changed"])
        self.assertEqual(e.entry("symchat")["sha256"], sha(b"old"))
        self.assertEqual(e.entry("symchat")["changelog"], "old notes")

    def test_older_artifact_never_downgrades(self):
        e = self.env
        e.put_previous({"symchat": (40, b"newer")})
        e.put_build(e.artifacts, "symchat", 39, b"older")
        e.run()
        self.assertEqual(e.entry("symchat")["versionCode"], 40)

    def test_choose_prefers_newer_build_then_previous_artifact_legacy(self):
        def candidate(kind, code):
            return bc.Candidate(kind, "symchat", "1.0.0", code, "", Path("unused"))

        previous = candidate("previous", 10)
        artifact = candidate("artifact", 10)
        legacy = candidate("legacy", 10)
        newer = candidate("artifact", 11)
        self.assertIs(bc.choose([legacy, artifact, previous]), previous)
        self.assertIs(bc.choose([legacy, artifact]), artifact)
        self.assertIs(bc.choose([previous, newer]), newer)

    def test_meta_candidate_rejects_invalid_version_codes(self):
        e = self.env
        app = e.app("symchat")
        for code in (True, 0, -1, 1.5, "2"):
            e.put_build(e.artifacts, "symchat", code, b"payload")
            self.assertIsNone(bc.load_meta_candidate("artifact", e.artifacts, app), repr(code))

    def test_previous_app_removal_marks_release_changed(self):
        e = self.env
        e.put_previous({"symchat": (33, b"old"), "symbiscord": (29, b"old")})
        (e.previous / e.app("symbiscord")["sisFile"]).unlink()
        e.put_build(e.artifacts, "symchat", 33, b"rebuilt")
        summary = e.run()
        self.assertTrue(summary["changed"])
        self.assertEqual(summary["changedApps"], [])
        self.assertNotIn("symbiscord", [a["id"] for a in e.catalog()["apps"]])

    def test_artifact_in_nested_folder_is_found(self):
        e = self.env
        e.put_build(e.artifacts, "symbiscord", 29, b"x", nest="out")
        e.run()
        self.assertEqual(e.entry("symbiscord")["versionCode"], 29)

    def test_artifact_without_meta_is_skipped_for_legacy(self):
        e = self.env
        d = e.artifacts / "symchat"
        d.mkdir(parents=True)
        (d / "Symchat.sis").write_bytes(b"from an old run")      # old artifact, no meta.json
        e.put_build(e.legacy, "symchat", 33, b"legacy", version="1.1.0")
        e.run()
        self.assertEqual(e.entry("symchat")["sha256"], sha(b"legacy"))
        self.assertIn("own releases", e.entry("symchat")["changelog"])

    def test_spotify_build_signed_with_qt_cert_is_refused(self):
        e = self.env
        e.put_build(e.artifacts, "symspot", 61, b"qt-signed", signer="qt")
        e.put_build(e.legacy, "symspot", 60, b"good", signer="symspot")
        e.run()
        self.assertEqual(e.entry("symspot")["versionCode"], 60)

    def test_spotify_ships_licence_files_and_refuses_builds_without_them(self):
        e = self.env
        e.put_build(e.artifacts, "symspot", 61, b"good", signer="symspot")
        e.run()
        self.assertEqual((e.out / "symspot-LICENSE.txt").read_text(), "licence LICENSE.txt")
        self.assertTrue((e.out / "symspot-NOTICE.txt").exists())
        # a build missing them is skipped
        (e.artifacts / "symspot" / "NOTICE.txt").unlink()
        e2 = Env(Path(tempfile.mkdtemp()))
        e2.put_build(e2.artifacts, "symchat", 1, b"c")
        e2.put_build(e2.artifacts, "symspot", 2, b"s", signer="symspot")
        (e2.artifacts / "symspot" / "NOTICE.txt").unlink()
        e2.run()
        self.assertNotIn("symspot", [a["id"] for a in e2.catalog()["apps"]])

    def test_previous_with_wrong_sha_is_ignored(self):
        e = self.env
        e.put_previous({"symchat": (33, b"old")})
        (e.previous / "Symchat.sis").write_bytes(b"corrupted on the way")
        e.put_build(e.legacy, "symchat", 31, b"legacy")
        e.run()
        self.assertEqual(e.entry("symchat")["versionCode"], 31)

    def test_lone_sisx_is_renamed_to_the_catalog_name(self):
        e = self.env
        d = e.artifacts / "symbiscord"
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"id": "symbiscord", "version": "1.0.0", "versionCode": 30}))
        (d / "Whatever_signed.sisx").write_bytes(b"signed")
        e.run()
        self.assertEqual((e.out / "Symbiscord.sis").read_bytes(), b"signed")

    def test_app_with_no_build_is_left_out_and_nothing_at_all_aborts(self):
        e = self.env
        e.put_build(e.artifacts, "symchat", 5, b"c")
        e.run()
        self.assertEqual([a["id"] for a in e.catalog()["apps"]], ["symchat"])
        e2 = Env(Path(tempfile.mkdtemp()))
        with self.assertRaises(SystemExit):
            e2.run()

    def test_catalog_order_follows_config_and_has_schema(self):
        e = self.env
        for app_id, code in (("symbiscord", 28), ("symstore", 1), ("symchat", 33)):
            e.put_build(e.legacy, app_id, code, app_id.encode())
        e.run()
        cat = e.catalog()
        self.assertEqual(cat["schema"], 1)
        self.assertEqual(cat["release"], "store/build-2")
        self.assertEqual([a["id"] for a in cat["apps"]], ["symstore", "symchat", "symbiscord"])
        self.assertTrue(all(bc.HEX64.match(a["sha256"]) for a in cat["apps"]))

    def test_changelog_is_sanitised_and_bounded(self):
        self.assertEqual(bc.clean_text("a\x00b\x1b[31mc"), "ab[31mc")
        self.assertLessEqual(len(bc.clean_text("x" * 5000)), bc.CHANGELOG_MAX)

    def test_first_release_counts_as_changed(self):
        e = self.env
        e.put_build(e.legacy, "symchat", 33, b"c")
        self.assertTrue(e.run()["changed"])


class RepoConsistencyTests(unittest.TestCase):
    """The catalog's identity of each app must match what the app itself says, or installed apps are never found."""

    REPO = Path(__file__).resolve().parents[3]

    def uid_in(self, rel: str) -> str:
        text = (self.REPO / rel).read_text()
        if rel.endswith(".json"):
            return json.loads(text)["uid3"]
        import re
        return re.search(r"TARGET\.UID3\s*=\s*(0x[0-9A-Fa-f]{8})", text).group(1)

    def test_catalog_uid3_matches_each_apps_own_uid3(self):
        for app in CONFIG["apps"]:
            self.assertEqual(self.uid_in(app["versionFrom"]).lower(), app["uid3"].lower(), app["id"])

    def test_uid3s_are_unique_and_in_the_test_range(self):
        uids = [a["uid3"].lower() for a in CONFIG["apps"]]
        self.assertEqual(len(uids), len(set(uids)))
        self.assertTrue(all(u.startswith("0xe") for u in uids))

    def test_manager_version_h_matches_its_pro_file(self):
        import re
        h = (self.REPO / "apps/store/phone/src/version.h").read_text()
        self.assertEqual(re.search(r'#define STORE_VERSION "([^"]+)"', h).group(1),
                         mm.version_from_pro((self.REPO / "apps/store/phone/Symstore.pro").read_text()))

    def test_manager_default_relay_port_matches_the_nginx_config(self):
        import re
        h = (self.REPO / "apps/store/phone/src/version.h").read_text()
        port = re.search(r"STORE_DEFAULT_RELAY_PORT (\d+)", h).group(1)
        conf = (self.REPO / "apps/store/relay/deploy/nginx-store.conf").read_text()
        self.assertIn(f"listen {port} ssl;", conf)

    def test_no_relay_host_ships_as_default_and_direct_is_the_default(self):
        import re
        store = self.REPO / "apps/store"
        version_h = (store / "phone/src/version.h").read_text()
        # A relay is opt-in: no non-empty default host may be compiled in (a dead host is not a fallback).
        host = re.search(r'#define\s+STORE_DEFAULT_RELAY_HOST\s+"([^"]*)"', version_h)
        self.assertTrue(host is None or host.group(1) == "", "version.h must not ship a default relay host")
        fetcher = (store / "phone/src/fetcher.cpp").read_text()
        self.assertIn('get(QLatin1String("mode"), QLatin1String("direct"))', fetcher)
        self.assertIn('get(QLatin1String("relayHost"))', fetcher)
        settings = (store / "phone/qml/SettingsPage.qml").read_text()
        self.assertIn('config.get("mode", "direct")', settings)
        for path in [store / "phone/src/version.h", store / "phone/src/fetcher.cpp",
                     *sorted((store / "phone/qml").glob("*.qml"))]:
            text = path.read_text()
            self.assertNotIn("belle.ssoggy.com", text.lower(), f"{path.name} still points at the dead relay")
            self.assertIsNone(re.search(r'relayHost"\s*,\s*"[^"]+"', text),
                              f"{path.name} falls back to a non-empty relay host")

    def test_every_workflow_named_in_the_catalog_exists_and_uploads_that_artifact(self):
        for app in CONFIG["apps"]:
            wf = (self.REPO / ".github/workflows" / app["workflow"]).read_text()
            self.assertIn(f"name: {app['artifact']}", wf, app["id"])
            self.assertIn("make_meta.py", wf, app["id"])
            self.assertIn(f"--app {app['id']} ", wf, app["id"])

    def test_store_release_runs_after_every_catalog_apps_build(self):
        import re
        workflows = self.REPO / ".github/workflows"
        listened = re.findall(r'^      - "([^"]+)"$', (workflows / "store-release.yml").read_text(), re.MULTILINE)
        for app in CONFIG["apps"]:
            name = re.search(r"^name: (.+)$", (workflows / app["workflow"]).read_text(), re.MULTILINE).group(1)
            self.assertIn(name.strip(), listened, app["id"])

    def test_collect_only_trusts_pushes_to_main_of_this_repo(self):
        sh = (self.REPO / "apps/store/tools/collect.sh").read_text()
        self.assertIn("--event push", sh)
        self.assertIn("head_repository.full_name", sh)
        self.assertIn("merge-base --is-ancestor", sh)

    def test_qrc_lists_every_qml_file(self):
        qrc = (self.REPO / "apps/store/phone/app.qrc").read_text()
        for f in (self.REPO / "apps/store/phone/qml").rglob("*"):
            if f.suffix in (".qml", ".js"):
                self.assertIn(f.relative_to(self.REPO / "apps/store/phone").as_posix(), qrc)

    def test_bundle_folder_in_the_pro_file_is_the_one_bundle_cpp_reads(self):
        import re
        pro = (self.REPO / "apps/store/phone/Symstore.pro").read_text()
        cpp = (self.REPO / "apps/store/phone/src/bundle.cpp").read_text()
        dest = re.search(r"bundle_files\.path = !:/(\S+)", pro).group(1)
        self.assertEqual(re.search(r'BundleSubdir\[\] = "([^"]+)"', cpp).group(1), dest)
        # the folder is named after the manager's own UID3
        self.assertIn(re.search(r"TARGET\.UID3 = 0x([0-9A-Fa-f]{8})", pro).group(1).lower(), dest)

    def test_bundle_workflow_follows_the_release_and_checks_what_it_packs(self):
        wf = (self.REPO / ".github/workflows/store-bundle-sis.yml").read_text()
        self.assertIn('workflows: ["store / release"]', wf)
        for needed in ("sign_catalog.py verify", "Get-FileHash", "sis_version.py", "Symstore-full.sis"):
            self.assertIn(needed, wf)

    def test_bundle_dir_reaches_qmake_before_the_after_assignments(self):
        cmd = (self.REPO / "apps/store/ci/build-qt.cmd").read_text()
        line = next(l for l in cmd.splitlines() if l.startswith("qmake "))
        self.assertLess(line.index("%BUNDLE%"), line.index("%AFTER%"))

    def test_pro_file_lists_every_source(self):
        pro = (self.REPO / "apps/store/phone/Symstore.pro").read_text()
        for f in (self.REPO / "apps/store/phone/src").iterdir():
            self.assertIn(f"src/{f.name}", pro, f.name)


class MakeMetaTests(unittest.TestCase):
    def test_version_from_pro(self):
        self.assertEqual(mm.version_from_pro("TARGET = X\nVERSION = 1.1.0\n"), "1.1.0")
        self.assertEqual(mm.version_from_pro("symbian {\n    VERSION = 1.0.0\n}\n"), "1.0.0")
        with self.assertRaises(ValueError):
            mm.version_from_pro("TARGET = X\n")

    def test_version_from_project_json(self):
        self.assertEqual(mm.version_from_project_json('{"version": [0, 3, 0]}'), "0.3.0")

    def test_project_json_rejects_invalid_version_shapes(self):
        for text in ("{}", '{"version": []}', '{"version": "1.2.3"}', '{"version": null}'):
            with self.assertRaises((KeyError, ValueError)):
                mm.version_from_project_json(text)

    def test_real_project_files_have_readable_versions(self):
        repo = Path(__file__).resolve().parents[3]
        for rel in ("apps/whatsapp/client/app/Symchat.pro", "apps/discord/phone/symbiscord.pro",
                    "apps/spotify/phone/shell/project.json", "apps/store/phone/Symstore.pro", "apps/slack/phone/symbslack.pro",
                    "apps/press/phone/Sympress.pro", "apps/ao3/phone/Symao3.pro"):
            self.assertRegex(mm.read_version(repo / rel), r"^\d+\.\d+\.\d+$", rel)

    def test_make_meta_validates(self):
        self.assertEqual(mm.make_meta("symchat", "1.1.0", 64, "a" * 50, None)["commit"], "a" * 40)
        for bad in (("x", "v1", 1), ("x", "1.0.0", 0), ("x", "1.0.0", 32768)):
            with self.assertRaises(ValueError):
                mm.make_meta(bad[0], bad[1], bad[2], "c", None)

    def test_build_counter_is_the_third_version_field(self):
        # What the SIS registry will report for the package, so the store can tell builds apart.
        self.assertEqual(mm.make_meta("symchat", "1.1.0", 64, "c", None)["version"], "1.1.64")
        self.assertEqual(mm.make_meta("symspot", "0.3.7", 61, "c", None)["version"], "0.3.61")
        self.assertEqual(mm.make_meta("x", "2.1", 32767, "c", None)["version"], "2.1.32767")

    def test_cli_writes_file(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "nested" / "meta.json"
            rc = mm.main(["--app", "symspot", "--version", "0.3.0", "--version-code", "61", "--commit", "abc",
                          "--signer", "symspot", "--out", str(out)])
            self.assertEqual(rc, 0)
            meta = json.loads(out.read_text())
            self.assertEqual((meta["signer"], meta["version"], meta["versionCode"]), ("symspot", "0.3.61", 61))


def field(ftype: int, data: bytes) -> bytes:
    return struct.pack("<II", ftype, len(data)) + data + b"\0" * (-len(data) % 4)


def fake_sis(uid: int, version: tuple[int, int, int], compress=True, pad_vendor=b"Ven") -> bytes:
    """A .sis laid out like makesis writes one, with only the fields the reader walks through."""
    info = (field(sv.T_UID, struct.pack("<I", uid))
            + field(1, pad_vendor.decode().encode("utf-16-le"))        # unique vendor name (SISString)
            + field(2, struct.pack("<I", 1))                           # names (empty SISArray of strings)
            + field(2, struct.pack("<I", 1))                           # vendor names
            + field(sv.T_VERSION, struct.pack("<iii", *version))
            + field(8, b"\0" * 12)                                    # creation time
            + b"\0\0")                                                 # install type and flags: not fields
    controller = field(sv.T_CONTROLLER, field(sv.T_INFO, info) + field(15, b"\0" * 4))
    body = zlib.compress(controller) if compress else controller
    compressed = struct.pack("<IQ", 1 if compress else 0, len(controller)) + body
    contents = field(34, b"\0" * 4) + field(35, b"\0" * 4) + field(sv.T_COMPRESSED, compressed) + field(30, b"")
    return struct.pack("<IIII", sv.SIS_UID1, 0, uid, 0) + field(sv.T_CONTENTS, contents)


class SisVersionTests(unittest.TestCase):
    def test_reads_uid_and_version(self):
        self.assertEqual(sv.read_sis(fake_sis(0xE5F07A01, (0, 3, 61))), (0xE5F07A01, "0.3.61"))
        # Odd-length strings get padding; an uncompressed controller is allowed too.
        self.assertEqual(sv.read_sis(fake_sis(0x2006E2D2, (1, 1, 32767), compress=False, pad_vendor=b"Abcde")),
                         (0x2006E2D2, "1.1.32767"))

    def test_refuses_what_is_not_a_sis(self):
        for data in (b"", b"PK\3\4" + b"\0" * 40, fake_sis(1, (1, 0, 0))[:30]):
            with self.assertRaises((ValueError, struct.error)):
                sv.read_sis(data)

    def test_cli_compares_with_the_expected_version(self):
        with tempfile.TemporaryDirectory() as t:
            sis = Path(t) / "Symchat.sis"
            sis.write_bytes(fake_sis(0xE1B3C4A0, (1, 1, 64)))
            self.assertEqual(sv.main([str(sis), "--root", t, "--expect", "1.1.64"]), 0)
            self.assertEqual(sv.main([str(sis), "--root", t, "--expect", "1.1.0"]), 1)
            self.assertEqual(sv.main([str(Path(t) / "missing.sis"), "--root", t]), 1)
            outside = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, outside, True)
            self.assertEqual(sv.main([str(sis), "--root", outside]), 1)  # not under the build dir
            self.assertEqual(sv.main([str(Path(t) / "sub" / ".." / sis.name), "--root", t]), 0)  # only the file name counts


if __name__ == "__main__":
    unittest.main()
