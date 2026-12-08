import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Catalog.js" as Catalog

// The first thing to run on a new phone, and the answer to "why doesn't it download?".
// It exercises every step a real install needs, one at a time, and says which one fails:
//   1 fetch catalog.json          TLS + (direct) GitHub's redirect to its asset host, and its signature
//   2 read the catalog
//   3 download the smallest .sis  a binary download, size and SHA-256 checked
//   4 ask the SIS registry        for Symstore itself, which is installed
//   5 free space
//   6 (button) open that .sis in the installer, to see the system's prompt (press Cancel there)
Page {
    id: page
    orientationLock: PageOrientation.LockPortrait

    property bool running: false
    property int step: 0
    property int job: 0
    property variant probe: null        // the app whose .sis step 3 downloads
    property string probePath: ""
    property string startedAt: ""

    tools: ToolBarLayout {
        ToolButton {
            iconSource: "toolbar-back"
            onClicked: pageStack.pop()
        }
    }

    ListModel { id: log }

    function add(ok, text) {
        log.append({ ok: ok, text: text });
        list.positionViewAtEnd();
    }

    function ms() { return new Date().getTime(); }

    function run() {
        log.clear();
        probePath = "";
        probe = null;
        running = true;
        add(true, "Fetch path: " + fetcher.mode() + (fetcher.mode() === "relay" ? " (" + config.get("relayHost", "belle.ssoggy.com") + ":" + config.get("relayPort", "9447") + ")" : " (github.com)"));
        if (bundle.available())
            add(true, "Bundled copy: yes, in " + bundle.dir());
        else if (bundle.problem() !== "")
            add(false, "Bundled copy: found but not used: " + bundle.problem());
        else
            add(true, "Bundled copy: none found");
        step = 1;
        startedAt = "" + ms();
        job = fetcher.fetchText("catalog.json");
    }

    function finish() {
        running = false;
        step = 0;
    }

    function elapsed() { return Math.round((ms() - parseInt(startedAt, 10)) / 100) / 10 + " s"; }

    function afterCatalog(status, text) {
        if (status !== 200) {
            add(false, "catalog.json: " + text);
            finish();
            return;
        }
        add(true, "catalog.json arrived in " + elapsed());
        add(true, fetcher.catalogSignature() === "signed" ? "Signature checked (catalog.json.sig)"
                                                          : "No signature yet: accepted only while signing rolls out");
        var parsed = Catalog.parseCatalog(text, config.selfId);
        if (!parsed.ok) {
            add(false, "Catalog unusable: " + parsed.error);
            finish();
            return;
        }
        add(true, "Catalog lists " + parsed.apps.length + " apps" + (parsed.skipped.length > 0 ? ", " + parsed.skipped.length + " ignored" : ""));
        probe = Catalog.smallest(parsed.apps);
        step = 3;
        startedAt = "" + ms();
        add(true, "Downloading " + probe.sisFile + " (" + Catalog.formatSize(probe.size) + ")...");
        job = fetcher.download(probe.sisFile, probe.size, probe.sha256);
    }

    function afterDownload(ok, path, error) {
        if (!ok) {
            add(false, probe.sisFile + ": " + error);
            finish();
            return;
        }
        probePath = path;
        add(true, probe.sisFile + " downloaded in " + elapsed() + ", SHA-256 matches");
        var own = registry.installedVersion("0xE5707E01");
        if (!registry.onDevice())
            add(true, "Not a phone: the installed-version check is skipped");
        else if (own.indexOf("error:") === 0)
            add(false, "SIS registry: " + own + ". Installed versions can't be read.");
        else if (own === "")
            add(false, "SIS registry does not list Symstore itself. Installed versions can't be read, so every app will show as not installed.");
        else
            add(true, "SIS registry works: Symstore " + own + " installed (this is " + config.version + ")");
        var free = installer.freeBytes();
        add(true, "Downloads go to " + installer.downloadDir() + (free >= 0 ? ", " + Catalog.formatSize(free) + " free" : ""));
        add(true, "All checks passed. Open the file in the installer to test the last step.");
        finish();
    }

    Connections {
        target: fetcher
        onTextDone: if (page.step === 1 && id === page.job) page.afterCatalog(status, text)
        onDownloadDone: if (page.step === 3 && id === page.job) page.afterDownload(ok, path, error)
    }

    Column {
        id: top
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: platformStyle.paddingLarge }
        spacing: platformStyle.paddingMedium
        Button {
            width: parent.width
            text: page.running ? "Testing..." : "Run the tests"
            enabled: !page.running
            onClicked: page.run()
        }
        Button {
            width: parent.width
            text: "Open the download in the installer"
            visible: page.probePath !== ""
            onClicked: {
                if (installer.install(page.probePath, page.probe.sha256))
                    page.add(true, "The installer opened. Cancel it: this was only a test.");
                else
                    page.add(false, "Installer: " + installer.lastError());
            }
        }
    }

    ListView {
        id: list
        anchors { left: parent.left; right: parent.right; top: top.bottom; bottom: parent.bottom; topMargin: platformStyle.paddingMedium }
        clip: true
        model: log
        delegate: Item {
            width: list.width
            height: line.paintedHeight + platformStyle.paddingMedium * 2
            Text {
                id: line
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge }
                wrapMode: Text.WordWrap
                text: (model.ok ? "OK  " : "FAIL  ") + model.text
                color: model.ok ? "#6DBF73" : "#E57373"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
        }
    }
}
