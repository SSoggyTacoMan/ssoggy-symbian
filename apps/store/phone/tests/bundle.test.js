// Exercise the QML methods on the host with stand-ins for Qt and native services.
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (file) => fs.readFileSync(path.join(__dirname, "../qml", file), "utf8");
const Catalog = vm.runInNewContext(
    read("js/Catalog.js").replace(/^\.pragma library/m, "") + "\nthis",
    {}, { filename: "Catalog.js" });

function methods(file, names, state) {
    const source = read(file);
    const ctx = vm.createContext(state);
    for (const name of names) {
        // Top-level QML methods and their closing braces use four spaces.
        const method = source.match(new RegExp("^    function " + name + "\\([^\\n]*\\) \\{[\\s\\S]*?^    \\}", "m"));
        assert.ok(method, file + ": missing method " + name);
        vm.runInContext(method[0], ctx, { filename: file });
    }
    return ctx;
}

const appEntry = {
    id: "symchat", name: "Symchat", uid3: "0xE1B3C4A2",
    version: "1.1.9", versionCode: 9, sisFile: "Symchat.sis", size: 1024,
    sha256: "a".repeat(64),
};
const newer = { ...appEntry, version: "1.1.10", versionCode: 10, sha256: "b".repeat(64) };
const catalog = (build, entry = appEntry) =>
    JSON.stringify({ schema: 1, release: "store/build-" + build, apps: [entry] });
const staged = "/downloads/Symchat.sis";

function fixture({
    cached = "", signature = "signed", bundled = catalog(9), available = true,
    present = true, free = -1, stage = staged, mismatch = false, installerOK = true,
} = {}) {
    const calls = [];
    const settings = new Map([
        ["catalog/text", cached], ["catalog/signature", signature], ["catalog/checkedAt", "123"],
    ]);
    const config = {
        selfId: "symstore",
        get: (key, fallback) => settings.get(key) ?? fallback,
        set: (key, value) => settings.set(key, value),
    };
    const bundle = {
        available: () => available,
        catalog: () => {
            assert.ok(available, "an unavailable bundle must not be read");
            return bundled;
        },
        has: (file, size) => present && file === appEntry.sisFile && size === appEntry.size,
        stage: (...args) => { calls.push(["stage", ...args]); return stage; },
        lastWasMismatch: () => mismatch,
        lastError: () => "Cannot write to the download folder.",
    };
    const fetcher = {
        fetchText: (file) => { calls.push(["fetch", file]); return 1; },
        download: (...args) => { calls.push(["download", ...args]); return 2; },
        catalogSignature: () => "signed",
    };
    const rows = [];
    const app = methods("main.qml", [
        "loadCached", "applyCatalog", "rebuild", "rowIndex", "bundledFor",
        "onCatalogText", "refresh", "openInstallerWatch",
    ], {
        Catalog, config, bundle, fetcher, bundledShas: {}, fromBundle: false,
        fresh: false, checkedAt: 0, release: "", loadedOnce: false, rebuilds: 0,
        loading: false, catalogError: "", catalogJob: 0, watchTicks: 0,
        rowsModel: {
            get count() { return rows.length; },
            get: (i) => rows[i],
            clear: () => { rows.length = 0; },
            append: (row) => rows.push(row),
        },
        registry: { installedVersion: () => "" },
        catalogLoaded: (ok) => calls.push(["catalogLoaded", ok]),
    });
    const installer = {
        freeBytes: () => free,
        install: (...args) => { calls.push(["install", ...args]); return installerOK; },
        lastError: () => "Installer rejected the file.",
    };
    app.loadCached();
    const detail = methods("AppDetailPage.qml", ["start", "installBundled", "handOff"], {
        get row() { return rows[0] ?? null; },
        Catalog, config, app, bundle, fetcher, installer, isSelf: false,
        phase: "idle", message: "",
    });
    return { app, detail, rows, settings, calls };
}

test("startup uses the newer bundle, or the cache on a tie", () => {
    const offline = fixture({ cached: catalog(8) });
    assert.equal(offline.app.release, "store/build-9");
    assert.equal(offline.app.fromBundle, true);
    assert.equal(offline.app.checkedAt, 0);
    assert.equal(offline.app.fresh, false);

    const tied = fixture({ cached: catalog(9) });
    assert.equal(tied.app.fromBundle, false);
    assert.equal(tied.app.checkedAt, 123);
    assert.equal(tied.app.bundledFor(tied.rows[0]), true);
});

test("startup ignores untrusted or unreadable catalog candidates", () => {
    for (const options of [{ cached: catalog(10, newer), signature: "" }, { cached: "{broken" }]) {
        const { app } = fixture(options);
        assert.equal(app.release, "store/build-9");
        assert.equal(app.fromBundle, true);
    }
    for (const options of [{ bundled: "{broken" }, { available: false }]) {
        const { app, rows } = fixture({ cached: catalog(8), ...options });
        assert.equal(app.release, "store/build-8");
        assert.equal(app.fromBundle, false);
        assert.equal(app.bundledFor(rows[0]), false);
    }
    const { app, rows } = fixture({ available: false, cached: "{broken" });
    assert.equal(app.loadedOnce, false);
    assert.equal(rows.length, 0);
});

test("a failed refresh leaves the bundle visible; a newer fetch takes over", () => {
    const { app, rows, detail, calls } = fixture();
    app.refresh(false);
    app.onCatalogText(1, 503, "Offline");
    assert.equal(app.fromBundle, true);
    assert.equal(app.bundledFor(rows[0]), true);
    assert.deepEqual(calls.splice(0), [["fetch", "catalog.json"], ["catalogLoaded", false]]);

    app.refresh(false);
    app.onCatalogText(1, 200, catalog(10, newer));
    assert.equal(app.fromBundle, false);
    assert.equal(app.fresh, true);
    assert.equal(app.release, "store/build-10");

    detail.start();
    assert.equal(detail.phase, "downloading");
    assert.deepEqual(calls, [
        ["fetch", "catalog.json"], ["catalogLoaded", true],
        ["download", newer.sisFile, newer.size, newer.sha256],
    ]);
});

test("a newer cache can still use the bundled file when the build is identical", () => {
    const { app, rows } = fixture({ cached: catalog(10) });
    assert.equal(app.release, "store/build-10");
    assert.equal(app.fromBundle, false);
    assert.equal(app.bundledFor(rows[0]), true);
});

test("a missing file or a different size requires a catalog refresh before downloading", () => {
    for (const options of [
        { present: false },
        { cached: catalog(10, { ...appEntry, size: appEntry.size + 1 }) },
    ]) {
        const { detail, calls } = fixture(options);
        detail.start();
        assert.equal(detail.phase, "checking");
        assert.deepEqual(calls, [["fetch", "catalog.json"]]);
    }
});

test("an offline install stages the exact file and hands it off with the expected hash", () => {
    for (const free of [appEntry.size * 3, -1]) {
        const { detail, app, calls, settings } = fixture({ free });
        detail.start();
        assert.deepEqual(calls, [
            ["stage", appEntry.sisFile, appEntry.size, appEntry.sha256],
            ["install", staged, appEntry.sha256],
        ]);
        assert.equal(detail.phase, "done");
        assert.match(detail.message, /copy that came with Symstore/);
        assert.equal(settings.get("code/symchat"), String(appEntry.versionCode));
        assert.ok(app.watchTicks > 0);
    }
});

test("one byte below the free space limit blocks staging and installation", () => {
    const { detail, calls } = fixture({ free: appEntry.size * 3 - 1 });
    detail.start();
    assert.equal(detail.phase, "failed");
    assert.match(detail.message, /not enough free space/i);
    assert.deepEqual(calls, []);
});

test("a damaged bundle falls back to the store and is remembered by hash", () => {
    const { detail, app, rows, calls, settings } = fixture({ stage: "", mismatch: true });
    detail.start();
    assert.equal(detail.phase, "checking");
    assert.deepEqual(calls.splice(0), [
        ["stage", appEntry.sisFile, appEntry.size, appEntry.sha256],
        ["fetch", "catalog.json"],
    ]);
    assert.equal(settings.get("bundleBad/" + appEntry.sha256), "1");
    assert.equal(app.bundledFor(rows[0]), false);

    app.onCatalogText(1, 200, catalog(9));
    assert.deepEqual(calls.splice(0), [["catalogLoaded", true]]);
    // Retry against the now-fresh catalog, as the detail page does after a successful check.
    detail.start();
    assert.equal(detail.phase, "downloading");
    assert.deepEqual(calls, [["download", appEntry.sisFile, appEntry.size, appEntry.sha256]]);
});

test("a staging error that isn't a mismatch reports the error and permits an offline retry", () => {
    const { detail, app, rows, calls } = fixture({ stage: "" });
    detail.start();
    assert.equal(detail.phase, "failed");
    assert.equal(detail.message, "Cannot write to the download folder.");
    assert.equal(app.bundledFor(rows[0]), true);
    assert.deepEqual(calls, [["stage", appEntry.sisFile, appEntry.size, appEntry.sha256]]);
});

test("an installer rejection does not record a successful bundled handoff", () => {
    const { detail, app, settings, calls } = fixture({ installerOK: false });
    detail.start();
    assert.equal(detail.phase, "failed");
    assert.equal(detail.message, "Installer rejected the file.");
    assert.equal(settings.has("code/symchat"), false);
    assert.equal(app.watchTicks, 0);
    assert.deepEqual(calls, [
        ["stage", appEntry.sisFile, appEntry.size, appEntry.sha256],
        ["install", staged, appEntry.sha256],
    ]);
});

test("diagnostics distinguish a usable bundle, a rejected bundle, and no bundle", () => {
    for (const [available, problem, ok, text] of [
        [true, "", true, /yes, in E:\/private\/bundle/],
        [false, "wrong signature", false, /found but not used: wrong signature/],
        [false, "", true, /none found/],
    ]) {
        const messages = [];
        const ctx = methods("DiagnosticsPage.qml", ["run"], {
            log: { clear() {} },
            add: (...args) => messages.push(args),
            ms: () => 123,
            bundle: { available: () => available, problem: () => problem, dir: () => "E:/private/bundle" },
            fetcher: { mode: () => "direct", fetchText: () => 1 },
        });
        ctx.run();
        const status = messages.filter(([, message]) => message.startsWith("Bundled copy:"));
        assert.equal(status.length, 1);
        assert.equal(status[0][0], ok);
        assert.match(status[0][1], text);
    }
});
