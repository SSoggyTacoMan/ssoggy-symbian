import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/Catalog.js" as Catalog

PageStackWindow {
    id: app

    showStatusBar: true
    showToolBar: true
    initialPage: AppListPage { }

    // ---- state shared by the pages
    property variant apps: []           // validated catalog entries, catalog order
    property bool loading: false
    property string catalogError: ""
    property string skippedNote: ""     // entries the catalog listed but the phone refused
    property bool loadedOnce: false
    property bool fresh: false          // fetched in this session (not only the cached copy)
    property variant bundledShas: ({})  // sisFile -> sha256 of each app in the bundled catalog
    property bool fromBundle: false     // the list is the copy inside Symstore-full.sis (not fetched, not cached)
    property bool selfOnly: false       // the catalog is newer than this manager: only its own update is shown
    property bool selfUpdate: false     // the store has a newer Symstore
    property string release: ""         // "store/build-N" of the catalog shown
    property variant checkedAt: 0       // when that catalog was fetched, ms since the epoch (variant: qreal is float on ARM)
    property int updates: 0
    // After handing a .sis to the installer the rows are re-read every few seconds for a while,
    // so the list catches up when the user comes back from the install prompt.
    property int watchTicks: 0
    property int catalogJob: 0
    property int rebuilds: 0            // bumped by rebuild(): pages bind to it to re-read their row

    // Every finished catalog fetch, good or not (the detail page waits on it before a download).
    signal catalogLoaded(bool ok)

    ListModel { id: rowsModel }
    property alias rows: rowsModel

    function toast(text) {
        banner.text = text;
        banner.open();
    }

    // force: drop a fetch in flight and start again (the fetch path just changed).
    function refresh(force) {
        if (loading && !force)
            return;
        if (loading)
            fetcher.cancel(catalogJob);
        loading = true;
        catalogError = "";
        catalogJob = fetcher.fetchText("catalog.json");
    }

    function onCatalogText(id, status, text) {
        if (id !== catalogJob)
            return;
        loading = false;
        if (status !== 200) {
            catalogError = text;
            catalogLoaded(false);
            return;
        }
        if (!applyCatalog(text)) {
            catalogLoaded(false);
            return;
        }
        fresh = true;
        fromBundle = false;
        checkedAt = new Date().getTime();
        // Kept for the next start, so the list shows at once and offline. It is checked again when read.
        // "catalog/signature" says the copy passed Fetcher's signature check (a 1.0.0 cache did not).
        config.set("catalog/signature", fetcher.catalogSignature());
        config.set("catalog/text", text);
        config.set("catalog/checkedAt", "" + checkedAt);
        catalogLoaded(true);
    }

    function applyCatalog(text) {
        var parsed = Catalog.parseCatalog(text, config.selfId);
        if (!parsed.ok) {
            catalogError = parsed.error;
            return false;
        }
        apps = parsed.apps;
        selfOnly = parsed.selfOnly;
        release = parsed.release;
        loadedOnce = true;
        skippedNote = parsed.skipped.length > 0 ? parsed.skipped.length + " entries in the catalog were ignored" : "";
        rebuild();
        return true;
    }

    // The list to show before (or instead of, when offline) a fetch: the last good one, or the copy
    // bundled in Symstore-full.sis, whichever is from the newer release.
    function loadCached() {
        var text = config.get("catalog/text", "");
        // A copy saved before signatures were checked is not shown: the next fetch replaces it.
        if (config.get("catalog/signature", "") === "")
            text = "";
        var cachedRelease = "";
        if (text !== "") {
            var c = Catalog.parseCatalog(text, config.selfId);
            if (c.ok)
                cachedRelease = c.release;
            else
                text = "";
        }
        var bundled = bundle.available() ? bundle.catalog() : "";
        var bundledRelease = "";
        if (bundled !== "") {
            var b = Catalog.parseCatalog(bundled, config.selfId);
            if (b.ok) {
                bundledRelease = b.release;
                var shas = {};
                for (var k = 0; k < b.apps.length; k++)
                    shas[b.apps[k].sisFile] = b.apps[k].sha256;
                bundledShas = shas;
            } else {
                bundled = "";
            }
        }
        var from = Catalog.startFrom(cachedRelease, bundledRelease, text !== "", bundled !== "");
        if (from === "bundle") {
            if (applyCatalog(bundled))
                fromBundle = true;
            return;
        }
        if (from === "cache" && applyCatalog(text))
            checkedAt = parseFloat(config.get("catalog/checkedAt", "0")) || 0;
        else
            catalogError = "";
    }

    // The bundled .sis for this row, when it is exactly the build the list names (same size and
    // sha256 checked on copy). Then an install needs no network at all.
    function bundledFor(row) {
        // A copy that failed its hash check is not used again (its sha256 is remembered): the network's
        // copy of the same build is installed instead, until a different build is the bundled one.
        return bundledShas[row.sisFile] === row.sha256 && bundle.has(row.sisFile, row.size)
            && config.get("bundleBad/" + row.sha256, "") !== "1";
    }

    // The registry and this manager's own memory decide each row's state.
    function rebuild() {
        var list = apps;
        var plain = [];
        rowsModel.clear();
        for (var i = 0; i < list.length; i++) {
            var a = list[i];
            var installed = registry.installedVersion(a.uid3);
            var code = parseInt(config.get("code/" + a.id, "0"), 10) || 0;
            // The remembered build only counts while the app is installed. Forget it once the app has been
            // seen installed and then gone (not before: right after the hand-off it isn't installed yet).
            if (installed !== "" && installed.indexOf("error:") !== 0) {
                if (config.get("seen/" + a.id) !== "1")
                    config.set("seen/" + a.id, "1");
            } else if (installed === "" && config.get("seen/" + a.id) === "1") {
                config.remove("seen/" + a.id);
                config.remove("code/" + a.id);
                code = 0;
            }
            var s = Catalog.appState(a, installed, installed === "" ? 0 : code);
            var row = {
                appId: a.id, name: a.name, uid3: a.uid3, version: a.version, versionCode: a.versionCode,
                sisFile: a.sisFile, size: a.size, sha256: a.sha256, changelog: a.changelog,
                minFirmware: a.minFirmware, installed: installed, appState: s.state, label: s.label, detail: s.detail
            };
            rowsModel.append(row);
            plain.push({ state: s.state });
        }
        updates = Catalog.updateCount(plain);
        var mine = rowIndex(config.selfId);
        selfUpdate = mine >= 0 && rowsModel.get(mine).appState === "update";
        rebuilds++;
    }

    function rowIndex(appId) {
        for (var i = 0; i < rowsModel.count; i++)
            if (rowsModel.get(i).appId === appId)
                return i;
        return -1;
    }

    function openInstallerWatch() {
        watchTicks = 45;    // about three minutes
    }

    Connections {
        target: fetcher
        onTextDone: app.onCatalogText(id, status, text)
    }

    Timer {
        interval: 4000
        repeat: true
        running: app.watchTicks > 0
        onTriggered: {
            app.watchTicks--;
            app.rebuild();
        }
    }

    Component.onCompleted: {
        loadCached();
        if (config.get("autoCheck", "1") === "1")
            refresh();
    }

    InfoBanner {
        id: banner
        z: 10
    }
}
