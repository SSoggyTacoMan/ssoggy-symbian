// Tests for qml/js/Catalog.js (what the manager shows and decides).   node --test apps/store/phone/tests/*.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "qml", "js", "Catalog.js"), "utf8").replace(/^\.pragma library/m, "");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(SRC, ctx);
// Objects built inside the vm have another realm's prototypes: round-trip them for deepEqual.
const plain = (v) => JSON.parse(JSON.stringify(v));
const C = ctx;

const SHA = "a".repeat(64);
function entry(over) {
    return Object.assign({
        id: "symchat", name: "Symchat", uid3: "0xE1B3C4A2", version: "1.1.0", versionCode: 34,
        sisFile: "Symchat.sis", size: 243708, sha256: SHA, changelog: "Fix the chat list", minFirmware: "Belle"
    }, over || {});
}
const catalog = (apps, over) => JSON.stringify(Object.assign({ schema: 1, release: "store/build-1", apps: apps }, over || {}));

test("parseCatalog accepts a good catalog and keeps the order", () => {
    const r = C.parseCatalog(catalog([entry({ id: "symstore", name: "Symstore", version: "1.0.0" }), entry()]));
    assert.equal(r.ok, true);
    assert.deepEqual(plain(r.apps.map((a) => a.id)), ["symstore", "symchat"]);
});

test("parseCatalog rejects what is not a catalog", () => {
    assert.equal(C.parseCatalog("<html>").ok, false);
    assert.equal(C.parseCatalog("{}").ok, false);
    assert.match(C.parseCatalog(catalog([entry()], { schema: 2 })).error, /newer store/);
    assert.match(C.parseCatalog(JSON.stringify({ apps: [entry()] })).error, /not a store catalog/);
    assert.equal(C.parseCatalog(catalog([])).ok, false);
});

test("parseCatalog skips bad entries but keeps the good ones, and says why", () => {
    const r = C.parseCatalog(catalog([
        entry({ sha256: "xyz" }),
        entry({ id: "evil", sisFile: "../../x.sis" }),
        entry({ id: "evil2", sisFile: "a b.sis" }),
        entry({ id: "big", size: 99999999 }),
        entry({ id: "frac", versionCode: 1.5 }),
        entry({ id: "ver", version: "latest" }),
        entry({ id: "uid", uid3: "E1B3C4A2" }),
        entry({ id: "ok", name: "Fine" }),
    ]));
    assert.equal(r.ok, true);
    assert.deepEqual(plain(r.apps.map((a) => a.id)), ["ok"]);
    assert.equal(r.skipped.length, 7);
});

test("parseCatalog drops duplicate ids and control characters in remote text", () => {
    const r = C.parseCatalog(catalog([entry({ changelog: "a\u0000b\u001bc\nline2" }), entry({ name: "Second" })]));
    assert.equal(r.apps.length, 1);
    assert.equal(r.apps[0].changelog, "abc\nline2");
    assert.match(r.skipped[0], /listed twice/);
});

test("parseCatalog enforces entry limits and cleans optional remote text", () => {
    const maxSize = 16 * 1024 * 1024;
    const r = C.parseCatalog(catalog([
        entry({ id: "longname", name: "x".repeat(41) }),
        entry({ id: "badcode", versionCode: 0 }),
        entry({ id: "badsize", size: maxSize + 1 }),
        entry({
            id: "ok", version: "2.4", versionCode: 1, size: maxSize, sisFile: "App.SISX",
            changelog: "x".repeat(1100), minFirmware: "a\u0000b\u001b" + "c".repeat(130)
        })
    ]));
    assert.equal(r.ok, true);
    assert.deepEqual(plain(r.apps.map((a) => a.id)), ["ok"]);
    assert.equal(r.skipped.length, 3);
    assert.equal(r.apps[0].version, "2.4");
    assert.equal(r.apps[0].sisFile, "App.SISX");
    assert.equal(r.apps[0].changelog, "x".repeat(1000));
    assert.equal(r.apps[0].minFirmware, "abc" + "c".repeat(117));
});

test("parseCatalog newer schema requires a valid self entry", () => {
    const r = C.parseCatalog(catalog([
        entry({ id: "symstore", versionCode: 0 }),
        entry()
    ], { schema: 2 }), "symstore");
    assert.equal(r.ok, false);
    assert.match(r.error, /newer store/);
    assert.equal(r.skipped.length, 1);
    assert.deepEqual(plain(r.apps), []);
});

test("compareVersions is numeric, not textual", () => {
    assert.equal(C.compareVersions("1.1.0", "1.1.0"), 0);
    assert.equal(C.compareVersions("1.10.0", "1.9.0"), 1);
    assert.equal(C.compareVersions("0.2.0", "0.3.0"), -1);
    assert.equal(C.compareVersions("1.1", "1.1.0"), 0);
    assert.equal(C.compareVersions("2.0.0", "1.99.99"), 1);
});

test("compareVersions compares build counters and leading zeroes numerically", () => {
    assert.equal(C.compareVersions("1.1.9", "1.1.10"), -1);
    assert.equal(C.compareVersions("01.02.003", "1.2.3"), 0);
    assert.equal(C.compareVersions("1.2", "1.2.1"), -1);
});

test("appState: not installed", () => {
    assert.equal(C.appState(entry(), "", 0).state, "available");
});

test("appState: older installed version is an update whatever we remember", () => {
    assert.equal(C.appState(entry(), "1.0.0", 0).state, "update");
    assert.equal(C.appState(entry(), "1.0.0", 99).state, "update");
});

test("appState: same version decided by the build this manager installed", () => {
    assert.equal(C.appState(entry({ versionCode: 34 }), "1.1.0", 33).state, "update");
    assert.equal(C.appState(entry({ versionCode: 34 }), "1.1.0", 34).state, "current");
    assert.equal(C.appState(entry({ versionCode: 34 }), "1.1.0", 40).state, "current");
});

test("appState: same version, nothing remembered = installed by hand, build unknown", () => {
    const s = C.appState(entry(), "1.1.0", 0);
    assert.equal(s.state, "unknown");
    assert.match(s.detail, /build unknown/);
});

test("appState: a build with its counter in the version is compared exactly, memory ignored", () => {
    const e = entry({ version: "1.1.45", versionCode: 45 });
    assert.equal(C.appState(e, "1.1.45", 0).state, "current");     // installed by hand: still known
    assert.equal(C.appState(e, "1.1.45", 44).state, "current");    // stale memory doesn't make an update
    assert.equal(C.appState(e, "1.1.44", 0).state, "update");
    assert.equal(C.appState(e, "1.1.46", 45).state, "newer");
});

test("appState: a cancelled install still shows the update", () => {
    // The manager remembers build 45 as handed over, but the user cancelled the installer.
    const e = entry({ version: "1.1.45", versionCode: 45 });
    assert.equal(C.appState(e, "1.1.44", 45).state, "update");
    assert.equal(C.appState(e, "1.1.0", 45).state, "update");      // an old-style build is still there
});

test("appState: old-style builds (third field 0) still go by the remembered build", () => {
    const e = entry({ version: "1.1.0", versionCode: 34 });
    assert.equal(C.appState(e, "1.1.0", 33).state, "update");
    assert.equal(C.appState(e, "1.1.0", 34).state, "current");
    assert.equal(C.appState(e, "1.1.0", 0).state, "unknown");
});

test("appState: a newer install than the store has is left alone", () => {
    assert.equal(C.appState(entry(), "1.2.0", 0).state, "newer");
});

test("appState: a registry failure is its own state, never 'not installed'", () => {
    assert.equal(C.appState(entry(), "error:-5", 0).state, "error");
});

test("updateCount counts only certain updates", () => {
    const rows = [{ state: "update" }, { state: "unknown" }, { state: "available" }, { state: "update" }];
    assert.equal(C.updateCount(rows), 2);
});

test("actionText", () => {
    assert.equal(C.actionText("available"), "Install");
    assert.equal(C.actionText("update"), "Update");
    assert.equal(C.actionText("current"), "Reinstall");
});

test("actionText covers unknown, newer, and fallback states", () => {
    assert.equal(C.actionText("unknown"), "Install this build");
    assert.equal(C.actionText("newer"), "Install older version");
    assert.equal(C.actionText("error"), "Install");
});

test("formatSize", () => {
    assert.equal(C.formatSize(900), "900 B");
    assert.equal(C.formatSize(243708), "238 KB");
    assert.equal(C.formatSize(1572864), "1.5 MB");
});

test("smallest picks the cheapest download for the probe", () => {
    assert.equal(C.smallest([entry({ size: 300 }), entry({ id: "b", size: 100 }), entry({ id: "c", size: 200 })]).id, "b");
    assert.equal(C.smallest([]), null);
});

test("the catalog the release tool writes parses (shape contract with build_catalog.py)", () => {
    // Same keys build_catalog.entry_for() emits.
    const fromTool = { id: "symspot", name: "Symspot", uid3: "0xE5F07A01", version: "0.3.0", versionCode: 61,
        sisFile: "symspot.sis", size: 219384, sha256: SHA, changelog: "", minFirmware: "Belle", commit: "abc1234" };
    assert.equal(C.parseCatalog(catalog([fromTool], { generated: "2026-12-08T12:00:00Z" })).ok, true);
});

test("a newer catalog schema still offers the manager its own update, and nothing else", () => {
    const self = entry({ id: "symstore", name: "Symstore", uid3: "0xE5707E01", version: "1.1.0", sisFile: "Symstore.sis" });
    const r = C.parseCatalog(catalog([self, entry(), { id: "symspot", someNewShape: true }], { schema: 2 }), "symstore");
    assert.equal(r.ok, true);
    assert.equal(r.selfOnly, true);
    assert.deepEqual(plain(r.apps.map((a) => a.id)), ["symstore"]);
    assert.deepEqual(plain(r.skipped), []);
    // A current catalog is not "self only", and carries its release tag.
    const cur = C.parseCatalog(catalog([self, entry()]), "symstore");
    assert.equal(cur.selfOnly, false);
    assert.equal(cur.release, "store/build-1");
});

test("ago", () => {
    const now = 1_800_000_000_000;
    assert.equal(C.ago(0, now), "");
    assert.equal(C.ago(now - 5_000, now), "just now");
    assert.equal(C.ago(now - 5 * 60_000, now), "5 min ago");
    assert.equal(C.ago(now - 3 * 3600_000, now), "3 h ago");
    assert.equal(C.ago(now - 30 * 3600_000, now), "yesterday");
    assert.equal(C.ago(now - 5 * 86400_000, now), "5 days ago");
});

test("releaseNumber reads store/build-N and nothing else", () => {
    assert.equal(C.releaseNumber("store/build-12"), 12);
    assert.equal(C.releaseNumber("store/build-0"), 0);
    for (const bad of ["", undefined, null, "build-3", "store/build-", "store/build-1x", "x/store/build-2", "store/build--4"])
        assert.equal(C.releaseNumber(bad), 0, String(bad));
});

test("startFrom: the newer release wins, the fetched copy wins a tie", () => {
    assert.equal(C.startFrom("", "", false, false), "none");
    assert.equal(C.startFrom("store/build-5", "", true, false), "cache");
    assert.equal(C.startFrom("", "store/build-5", false, true), "bundle");
    // A plain Symstore.sis installed over a full one, or the reverse: whichever is newer is shown.
    assert.equal(C.startFrom("store/build-4", "store/build-6", true, true), "bundle");
    assert.equal(C.startFrom("store/build-9", "store/build-6", true, true), "cache");
    assert.equal(C.startFrom("store/build-6", "store/build-6", true, true), "cache");
    // A catalog without a release name never beats one with it.
    assert.equal(C.startFrom("store/build-2", "", true, true), "cache");
});
