// Sympress: an RSS and Dutch news reader for Symbian Belle, talking to its own relay.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "components"
import "js/pending.js" as Pending
import "js/strings.js" as S
import "js/util.js" as U

PageStackWindow {
    id: app
    property variant player: playerLoader.item
    showStatusBar: true
    showToolBar: true

    Client {
        id: client
        onNotice: app.toast(text)
        onWipeFailed: {
            var which = account;
            app.confirm(S.forgetFailed, S.forgetHereAsk, S.forgetHere, function () { client.forgetHere(which); });
        }
        onUnpaired: {
            if (app.player)
                app.player.stop();
            app.goSetup(standard);
            if (text !== "" && !standard)
                app.toast(text);
        }
    }
    Loader { id: playerLoader; source: "components/Player.qml" }
    // Only there while someone measures: its animation would otherwise cost battery.
    Loader {
        anchors { top: parent.top; topMargin: 30; horizontalCenter: parent.horizontalCenter }
        z: 100
        source: client.showMeter ? "components/FrameMeter.qml" : ""
    }
    Connections {
        target: playerLoader.item
        onFailed: app.toast(S.audioFailed)
    }
    InfoBanner { id: banner }
    QueryDialog {
        id: dialog
        rejectButtonText: S.cancel
        onAccepted: app.answered()
    }

    // The saved lists are on screen before the relay is asked for anything.
    Component.onCompleted: {
        client.load();
        if (client.configured)
            goHome();
        else
            goSetup(true);
        starter.start();
    }
    Timer { id: starter; interval: 50; onTriggered: client.start() }

    // Page changes slide, except in Lite mode.
    function show(page, extra) {
        var props = { client: client, app: app };
        for (var k in extra)
            props[k] = extra[k];
        return pageStack.push(Qt.resolvedUrl("pages/" + page), props, client.liteMode);
    }
    function pop() { pageStack.pop(undefined, client.liteMode); }
    function goHome() {
        pageStack.clear();
        show("HomePage.qml", {});
    }
    // auto: connect to the built-in relay without asking anything.
    function goSetup(auto) {
        pageStack.clear();
        show("SetupPage.qml", { auto: auto });
    }
    function openTab(name) {
        if (pageStack.currentPage && pageStack.currentPage.objectName === "home")
            pageStack.currentPage.openTab(name);
    }
    function openEntry(id, list) { show("ReaderPage.qml", { entryId: id, listName: list }); }
    function openFeed(id, title) {
        client.openFeed(id);
        show("EntriesPage.qml", { feedTitle: title });
    }
    function openSearch() { show("SearchPage.qml", {}); }

    function toast(text) {
        banner.text = U.plain(text);
        banner.open();
    }

    // One dialog for every question. What to do on "yes" is a function, which a QML 1 property can't hold.
    function confirm(title, text, yes, fn) {
        Pending.onYes = fn;
        dialog.titleText = U.plain(title);
        dialog.message = U.plain(text);
        dialog.acceptButtonText = yes;
        dialog.open();
    }
    function answered() {
        var fn = Pending.onYes;
        Pending.onYes = null;
        if (fn)
            fn();
    }
    function tell(title, text) { confirm(title, text, S.back, null); }
}
