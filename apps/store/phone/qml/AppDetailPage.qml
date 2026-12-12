import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Catalog.js" as Catalog

Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    property string appId: ""
    // A snapshot of the list row; app.rebuilds changes whenever the list is rebuilt, which re-reads it.
    property variant row: rowFor(app.rebuilds)

    function rowFor(rebuildCount) {
        var i = app.rowIndex(appId);
        return i >= 0 ? app.rows.get(i) : null;
    }

    // idle | checking | downloading | installing | done | failed
    property string phase: "idle"
    property int received: 0
    property int jobId: 0
    property string message: ""
    property bool isSelf: appId === config.selfId

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: {
                if (page.phase === "downloading")
                    page.cancelDownload();
                pageStack.pop();
            }
        }
    }

    function start() {
        if (!row)
            return;
        // The build the list names is the one inside Symstore-full.sis: nothing to download.
        if (app.bundledFor(row)) {
            installBundled();
            return;
        }
        // A list from the cache (offline start, or no check on open) may name a build the release no
        // longer has: its checksum would fail. Fetch the catalog first, then go on (onCatalogLoaded).
        if (!app.fresh) {
            phase = "checking";
            message = "";
            app.refresh(false);
            return;
        }
        var free = installer.freeBytes();
        if (free >= 0 && free < row.size * 3) {
            phase = "failed";
            message = "Not enough free space on the phone (" + Catalog.formatSize(free) + " free).";
            return;
        }
        message = "";
        received = 0;
        phase = "downloading";
        jobId = fetcher.download(row.sisFile, row.size, row.sha256);
    }

    function installBundled() {
        var free = installer.freeBytes();
        if (free >= 0 && free < row.size * 3) {
            phase = "failed";
            message = "Not enough free space on the phone (" + Catalog.formatSize(free) + " free).";
            return;
        }
        message = "";
        phase = "installing";
        var path = bundle.stage(row.sisFile, row.size, row.sha256);
        if (path === "") {
            if (bundle.lastWasMismatch()) {
                // The bundled file is damaged. Remember that, and take this build from the store instead
                // (the hash is checked on that copy too, before anything is installed).
                config.set("bundleBad/" + row.sha256, "1");
                phase = "idle";
                start();
                return;
            }
            phase = "failed";
            message = bundle.lastError();
            return;
        }
        handOff(path);
    }

    function cancelDownload() {
        fetcher.cancel(jobId);
        jobId = 0;
        phase = "idle";
    }

    function handOff(path) {
        phase = "installing";
        if (!installer.install(path, row.sha256)) {
            phase = "failed";
            message = installer.lastError();
            return;
        }
        // Remembered so an equal-version update can be told apart next time (see Catalog.appState).
        config.set("code/" + row.appId, "" + row.versionCode);
        app.openInstallerWatch();
        phase = "done";
        message = isSelf
            ? "The installer is open. Symstore closes while it updates itself; open it again afterwards."
            : "The installer is open. Accept it, then come back here.";
        if (app.bundledFor(row) && !isSelf)
            message = "Installing the copy that came with Symstore. " + message;
    }

    Connections {
        target: app
        onCatalogLoaded: {
            if (page.phase !== "checking")
                return;
            if (!ok) {
                page.phase = "failed";
                page.message = app.catalogError;
            } else if (!page.row) {
                page.phase = "failed";
                page.message = "The store no longer lists this app.";
            } else {
                page.phase = "idle";
                page.start();
            }
        }
    }

    Connections {
        target: fetcher
        onProgress: if (id === page.jobId) page.received = received
        onDownloadDone: {
            if (id !== page.jobId)
                return;
            page.jobId = 0;
            if (ok) {
                page.handOff(path);
            } else {
                page.phase = "failed";
                page.message = error;
            }
        }
    }

    Flickable {
        anchors { fill: parent; margins: platformStyle.paddingLarge }
        contentHeight: column.height
        clip: true

        Column {
            id: column
            width: parent.width
            spacing: platformStyle.paddingMedium

            Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                width: parent.width
                text: row ? row.name : ""
                color: platformStyle.colorNormalLight
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeLarge + 6
                font.bold: true
            }
            Label {
                width: parent.width
                wrapMode: Text.WordWrap
                text: row ? row.detail : ""
            }
            Label {
                width: parent.width
                wrapMode: Text.WordWrap
                color: platformStyle.colorDisabledLight
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                text: row ? "Version " + row.version + ", build " + row.versionCode + " · " + Catalog.formatSize(row.size) : ""
            }

            Button {
                width: parent.width
                text: page.phase === "checking" ? "Checking for the newest build…" : (row ? Catalog.actionText(row.appState) : "")
                enabled: row !== null && (page.phase === "idle" || page.phase === "failed" || page.phase === "done")
                visible: page.phase !== "downloading"
                onClicked: page.start()
            }

            // Download progress
            Column {
                width: parent.width
                spacing: platformStyle.paddingSmall
                visible: page.phase === "downloading"
                ProgressBar {
                    width: parent.width
                    minimumValue: 0
                    maximumValue: row ? row.size : 1
                    value: page.received
                }
                Label {
                    width: parent.width
                    text: "Downloading " + (row ? Catalog.formatSize(page.received) + " of " + Catalog.formatSize(row.size) : "")
                }
                Button {
                    width: parent.width
                    text: "Cancel"
                    onClicked: page.cancelDownload()
                }
            }

            Text {
                width: parent.width
                visible: page.message !== ""
                text: page.message
                wrapMode: Text.WordWrap
                color: page.phase === "failed" ? "#E57373" : "#6DBF73"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
            }

            ListHeading {
                visible: row !== null && row.changelog !== ""
                ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "What's new" }
            }
            Label {
                width: parent.width
                visible: row !== null && row.changelog !== ""
                wrapMode: Text.WordWrap
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                text: row ? row.changelog : ""
            }

            ListHeading { ListItemText { anchors.fill: parent.paddingItem; role: "Heading"; text: "Details" } }
            Label {
                width: parent.width
                wrapMode: Text.WordWrap
                color: platformStyle.colorDisabledLight
                text: row ? "Works on: " + (row.minFirmware !== "" ? row.minFirmware : "Symbian Belle")
                            + "\nUID " + row.uid3 + "\nSHA-256 " + row.sha256.substring(0, 16) + "…" : ""
            }
        }
    }
}
