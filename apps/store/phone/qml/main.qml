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
    property int updates: 0
    // After handing a .sis to the installer the rows are re-read every few seconds for a while,
    // so the list catches up when the user comes back from the install prompt.
    property int watchTicks: 0
    property int catalogJob: 0
    property int rebuilds: 0            // bumped by rebuild(): pages bind to it to re-read their row

    ListModel { id: rowsModel }
    property alias rows: rowsModel

    function toast(text) {
        banner.text = text;
        banner.open();
    }

    function refresh() {
        if (loading)
            return;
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
            return;
        }
        var parsed = Catalog.parseCatalog(text);
        if (!parsed.ok) {
            catalogError = parsed.error;
            return;
        }
        apps = parsed.apps;
        loadedOnce = true;
        skippedNote = parsed.skipped.length > 0 ? parsed.skipped.length + " entries in the catalog were ignored" : "";
        rebuild();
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
        if (config.get("autoCheck", "1") === "1")
            refresh();
    }

    InfoBanner {
        id: banner
        z: 10
    }
}
