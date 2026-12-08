// Everything the manager decides about the catalog, with no Qt in it, so node can test it
// (tests/catalog.test.js). QML pages pass in what only the phone knows: what the SIS registry
// says is installed, and which build this manager last handed to the installer.
.pragma library

var ID_RE = /^[a-z0-9]{1,24}$/;
var UID_RE = /^0x[0-9A-Fa-f]{8}$/;
var VERSION_RE = /^\d+(\.\d+){1,2}$/;
var FILE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(sis|sisx)$/i;
var SHA_RE = /^[0-9a-f]{64}$/;
var MAX_SIZE = 16 * 1024 * 1024;

function clean(s, limit) {
    var out = "";
    s = "" + (s === undefined || s === null ? "" : s);
    for (var i = 0; i < s.length && out.length < limit; i++) {
        var c = s.charCodeAt(i);
        if (c === 10 || c >= 32)        // no control characters from remote text
            out += s.charAt(i);
    }
    return out;
}

// One catalog entry, or null (with a reason in `why`) when it can't be trusted.
function validateEntry(e, why) {
    function bad(msg) { why.push((e && e.id ? e.id : "?") + ": " + msg); return null; }
    if (!e || typeof e !== "object")
        return bad("not an object");
    if (typeof e.id !== "string" || !ID_RE.test(e.id))
        return bad("bad id");
    if (typeof e.name !== "string" || e.name.length === 0 || e.name.length > 40)
        return bad("bad name");
    if (typeof e.uid3 !== "string" || !UID_RE.test(e.uid3))
        return bad("bad uid3");
    if (typeof e.version !== "string" || !VERSION_RE.test(e.version))
        return bad("bad version");
    if (typeof e.versionCode !== "number" || e.versionCode < 1 || e.versionCode % 1 !== 0)
        return bad("bad versionCode");
    if (typeof e.sisFile !== "string" || !FILE_RE.test(e.sisFile))
        return bad("bad sisFile");
    if (typeof e.size !== "number" || e.size < 1 || e.size > MAX_SIZE || e.size % 1 !== 0)
        return bad("bad size");
    if (typeof e.sha256 !== "string" || !SHA_RE.test(e.sha256))
        return bad("bad sha256");
    return {
        id: e.id, name: e.name, uid3: e.uid3, version: e.version, versionCode: e.versionCode,
        sisFile: e.sisFile, size: e.size, sha256: e.sha256,
        changelog: clean(e.changelog, 1000), minFirmware: clean(e.minFirmware, 120)
    };
}

// text -> { ok, apps, skipped, error, release, selfOnly }. Unusable entries are skipped, not fatal; an
// unusable catalog (not JSON, nothing valid in it) is an error.
//
// A catalog with a newer schema than this manager knows still yields the manager's own entry
// (selfId), alone and with selfOnly set: otherwise an old Symstore could never update itself to one
// that reads the new format. build_catalog.py keeps the symstore entry readable by schema 1.
function parseCatalog(text, selfId) {
    var data;
    try {
        data = JSON.parse(text);
    } catch (e) {
        return { ok: false, apps: [], skipped: [], error: "The catalog is not valid JSON" };
    }
    if (!data || typeof data.schema !== "number" || !(data.apps instanceof Array))
        return { ok: false, apps: [], skipped: [], error: "This is not a store catalog" };
    var selfOnly = data.schema !== 1;
    var apps = [], skipped = [], seen = {};
    for (var i = 0; i < data.apps.length; i++) {
        if (selfOnly && !(data.apps[i] && data.apps[i].id === selfId))
            continue;
        var entry = validateEntry(data.apps[i], skipped);
        if (!entry)
            continue;
        if (seen[entry.id]) {
            skipped.push(entry.id + ": listed twice");
            continue;
        }
        seen[entry.id] = true;
        apps.push(entry);
    }
    if (selfOnly && apps.length === 0)
        return { ok: false, apps: [], skipped: skipped, error: "The catalog is from a newer store. Install the newest Symstore by hand." };
    if (apps.length === 0)
        return { ok: false, apps: [], skipped: skipped, error: "The catalog lists no usable apps" };
    return {
        ok: true, apps: apps, skipped: skipped, error: "", selfOnly: selfOnly,
        release: typeof data.release === "string" ? clean(data.release, 40) : ""
    };
}

// "just now", "5 min ago", "3 h ago", "2 days ago" for a time in ms since the epoch; "" when unknown.
// "store/build-12" -> 12; 0 for anything else (no release name, or not one of ours).
function releaseNumber(release) {
    var m = /^store\/build-(\d{1,9})$/.exec("" + release);
    return m ? parseInt(m[1], 10) : 0;
}

// Which catalog the list starts from: the copy bundled in Symstore-full.sis or the last one fetched.
// The newer release wins; on a tie (or when neither names one) the fetched copy, which this phone has seen more recently.
function startFrom(cachedRelease, bundledRelease, hasCache, hasBundle) {
    if (!hasBundle)
        return hasCache ? "cache" : "none";
    if (!hasCache)
        return "bundle";
    return releaseNumber(bundledRelease) > releaseNumber(cachedRelease) ? "bundle" : "cache";
}

function ago(thenMs, nowMs) {
    if (!(thenMs > 0))
        return "";
    var s = Math.floor((nowMs - thenMs) / 1000);
    if (s < 60)
        return "just now";
    if (s < 3600)
        return Math.floor(s / 60) + " min ago";
    if (s < 86400)
        return Math.floor(s / 3600) + " h ago";
    var d = Math.floor(s / 86400);
    return d === 1 ? "yesterday" : d + " days ago";
}

function versionParts(v) {
    var p = ("" + v).split(".");
    var out = [];
    for (var i = 0; i < 3; i++)
        out.push(i < p.length ? parseInt(p[i], 10) || 0 : 0);
    return out;
}

// -1, 0 or 1, comparing major.minor.build numerically (1.10.0 > 1.9.0).
function compareVersions(a, b) {
    var x = versionParts(a), y = versionParts(b);
    for (var i = 0; i < 3; i++) {
        if (x[i] < y[i]) return -1;
        if (x[i] > y[i]) return 1;
    }
    return 0;
}

// What the list shows for one app.
//   installed:    registry.installedVersion(uid3): "" none, "1.1.0", or "error:..."
//   rememberedCode: the versionCode this manager last handed to the installer for the app (0 = never)
//
// The SIS registry only knows major.minor.build of the package. CI builds put their build counter
// (versionCode) in that third field, so for those the registry says exactly which build is installed
// and the versions alone decide: a cancelled install leaves the old build, which still shows as an update.
// Older builds have 0 there and kept one version across many builds; for those, at an equal version,
// the build this manager last handed to the installer decides. Installed by hand: the build is
// unknown, which shows as "installed" and can be reinstalled.
//
// state: available | update | current | unknown | newer | error
function appState(app, installed, rememberedCode) {
    if (installed.indexOf("error:") === 0)
        return { state: "error", label: "Unknown", detail: "Could not read what is installed" };
    if (installed === "")
        return { state: "available", label: "Get", detail: "Not installed · " + app.version };
    var cmp = compareVersions(installed, app.version);
    if (cmp < 0)
        return { state: "update", label: "Update", detail: "Installed " + installed + " → " + app.version };
    if (cmp > 0)
        return { state: "newer", label: "Newer", detail: "Installed " + installed + " (store has " + app.version + ")" };
    if (versionParts(installed)[2] > 0)
        return { state: "current", label: "Installed", detail: "Up to date · " + app.version };
    if (rememberedCode > 0 && rememberedCode < app.versionCode)
        return { state: "update", label: "Update", detail: "Build " + rememberedCode + " → " + app.versionCode + " · " + app.version };
    if (rememberedCode >= app.versionCode)
        return { state: "current", label: "Installed", detail: "Up to date · " + app.version };
    return { state: "unknown", label: "Installed", detail: "Installed " + installed + " · build unknown" };
}

// The button on the detail page.
function actionText(state) {
    switch (state) {
    case "available": return "Install";
    case "update": return "Update";
    case "current": return "Reinstall";
    case "unknown": return "Install this build";
    case "newer": return "Install older version";
    default: return "Install";
    }
}

function updateCount(rows) {
    var n = 0;
    for (var i = 0; i < rows.length; i++)
        if (rows[i].state === "update")
            n++;
    return n;
}

function formatSize(bytes) {
    if (bytes < 1024)
        return bytes + " B";
    if (bytes < 1024 * 1024)
        return Math.round(bytes / 1024) + " KB";
    return (Math.round(bytes / 104857.6) / 10).toFixed(1) + " MB";
}

// The smallest download, for the diagnostics probe.
function smallest(apps) {
    var best = null;
    for (var i = 0; i < apps.length; i++)
        if (!best || apps[i].size < best.size)
            best = apps[i];
    return best;
}
