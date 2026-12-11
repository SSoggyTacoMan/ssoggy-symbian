// Symspot: Spotify on a Nokia N8, played and controlled through the relay
// on your computer. This file holds the window, the shared Store, the mini
// player, toasts, and page navigation.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "components"
import "pages"
import "js/relay.js" as Relay
import "js/haptic.js" as Haptic

PageStackWindow {
    platformInverted: skin.light
    id: window
    showStatusBar: true
    showToolBar: true

    property variant current: pageStack.currentPage
    property bool unpairedByUser: false
    property bool miniAllowed: current !== null && current !== undefined && current.showMiniPlayer === true

    // Colours for every page and component (components/Skin.qml).
    Skin {
        id: skin
        light: appStore.lightTheme
    }

    Store {
        id: appStore
        barSpace: miniPlayer.visible ? miniPlayer.height : 0
        onToast: window.toast(text)
        onNotice: queueNotice.show(text)
        onUnpaired: {
            window.showWelcome(window.unpairedByUser ? ""
                               : "This phone isn't paired any more. Pair it again to continue.");
            window.unpairedByUser = false;
        }
        onNavigate: window.go(page, props)
    }

    function toast(text) {
        banner.text = text;
        banner.open();
    }

    // Pages are declared below as Components so each one gets `store` the
    // moment it is created.
    function go(name, props) {
        var target = null;
        switch (name) {
        case "Collection": target = collectionPage; break;
        case "Artist": target = artistPage; break;
        case "List": target = listPage; break;
        case "Replay": target = replayPage; break;
        case "NowPlaying": target = nowPlayingPage; break;
        case "Queue": target = queuePage; break;
        case "Devices": target = devicesPage; break;
        case "Settings": target = settingsPage; break;
        case "Local": target = localPage; break;
        }
        if (!target)
            return;
        // Don't stack a second copy of a page that's already on top.
        if (current && current.objectName === name && name !== "Collection" && name !== "Artist" && name !== "List")
            return;
        pageStack.push(target, props || {});
    }

    function showMain() {
        pageStack.clear();
        pageStack.push(mainPage);
    }

    function showWelcome(message) {
        pageStack.clear();
        pageStack.push(welcomePage, {message: message || ""});
    }

    // Leaving stops music that plays on this phone, so ask first then.
    function askExit() {
        if (appStore.onPhone && appStore.playing)
            exitDialog.open();
        else
            Qt.quit();
    }

    // Back on the root page. Belle's own Music player keeps playing when you
    // press Back: it goes behind the other apps and stays in the task
    // switcher, and only Options > Exit closes it. Symspot does the same
    // while music plays (here or on another Spotify device, so the home
    // screen widget and Bluetooth song info keep following it). With nothing
    // playing, Back closes the app as other Belle apps do.
    function backFromRoot() {
        // An older shell (developer mode) has no sendToBackground(): ask
        // to exit as before.
        if (appStore.playing && typeof nowPlaying !== "undefined"
                && typeof nowPlaying.sendToBackground === "function") {
            nowPlaying.sendToBackground();
            return;
        }
        askExit();
    }

    function exitNow() {
        if (appStore.phoneIsPlayer && appStore.playing && !appStore.localMode) {
            Relay.command("pause", {}, function () { Qt.quit(); });
            quitTimer.start();   // don't wait forever for the relay
        } else {
            Qt.quit();
        }
    }

    Timer {
        id: quitTimer
        interval: 1500
        onTriggered: Qt.quit()
    }

    // --- overlays (above every page) -------------------------------------
    // Placed from the page area's real edges (between status bar and
    // toolbar), whatever item the window puts us in. mapFromItem() isn't a
    // binding source itself, so each binding reads what moves those edges
    // first: the stack's own geometry, and the window turning (Now Playing
    // may rotate; the status bar and toolbar change height in landscape).
    property real pagesTop
    pagesTop: {
        var moves = [pageStack.y, pageStack.height, window.width, window.height];
        return miniPlayer.parent.mapFromItem(pageStack, 0, 0).y;
    }
    property real pagesBottom
    pagesBottom: {
        var moves = [pageStack.y, pageStack.height, window.width, window.height];
        return miniPlayer.parent.mapFromItem(pageStack, 0, pageStack.height).y;
    }

    MiniPlayer {
        id: miniPlayer
        anchors.left: parent.left
        anchors.right: parent.right
        y: window.pagesBottom - height
        store: appStore
        visible: window.miniAllowed && appStore.track !== null
        onClicked: appStore.navigate("NowPlaying", {})
    }

    // Lists fade out just above the floating mini player instead of ending
    // in a hard line (BitChord's BottomFadeScrim.kt): a short ramp into the
    // page's own colour, flat, no blur. Pages painted in a cover's colour
    // say so with `pageColor`.
    Rectangle {
        id: scrim
        anchors.left: parent.left
        anchors.right: parent.right
        height: 28
        y: miniPlayer.y - height
        visible: miniPlayer.visible
        property color base: window.current && window.current.pageColor !== undefined
                             ? window.current.pageColor : skin.bg
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.rgba(scrim.base.r, scrim.base.g, scrim.base.b, 0) }
            GradientStop { position: 0.6; color: Qt.rgba(scrim.base.r, scrim.base.g, scrim.base.b, 0.6) }
            GradientStop { position: 1; color: scrim.base }
        }
    }

    Rectangle {
        id: reconnectBar
        y: window.pagesTop
        width: parent.width
        height: 30
        color: "#5c3d00"
        visible: appStore.paired && appStore.reconnecting && (appStore.failures >= 2 || appStore.certChanged)

        Text {
            anchors.centerIn: parent
            width: parent.width - 16
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            color: "#ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
            text: appStore.certChanged ? "The relay's certificate changed. Not connecting."
                                    : "Can't reach the relay. Retrying…"
        }
    }

    // "Added to the queue": a small dark pill just above the mini player
    // (or the toolbar), from BitChord's QueueActionNotice.kt. Slides up
    // and fades in, stays 2 s, fades out; a new one replaces the text and
    // starts the 2 s again.
    Rectangle {
        id: queueNotice
        property real lift: 0
        property real baseY: (miniPlayer.visible ? miniPlayer.y : window.pagesBottom) - height - 8
        anchors.horizontalCenter: parent.horizontalCenter
        y: baseY + lift
        width: Math.min(parent.width - 32, noticeText.paintedWidth + 36)
        height: 36
        radius: 18
        color: "#ee282828"
        opacity: 0
        visible: opacity > 0

        function show(text) {
            noticeText.text = text;
            // Already up: just hold it longer, don't slide it in again.
            noticeIn.from = opacity > 0.5 ? 0 : 12;
            noticeAnim.restart();
        }

        Text {
            id: noticeText
            anchors.centerIn: parent
            width: window.width - 68
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            color: "#ffffff"
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeSmall
        }

        SequentialAnimation {
            id: noticeAnim
            ParallelAnimation {
                NumberAnimation { target: queueNotice; property: "opacity"; to: 1; duration: 150 }
                NumberAnimation {
                    id: noticeIn
                    target: queueNotice
                    property: "lift"
                    from: 12
                    to: 0
                    duration: 150
                    easing.type: Easing.OutCubic
                }
            }
            PauseAnimation { duration: 2000 }
            NumberAnimation { target: queueNotice; property: "opacity"; to: 0; duration: 250 }
        }
    }

    VolumeOverlay {
        anchors.centerIn: parent
        store: appStore
    }

    // Belle touch feedback, if this phone has Qt Mobility's feedback module.
    Loader {
        source: "components/Haptic.qml"
        onLoaded: Haptic.attach(item)
    }

    InfoBanner {
        platformInverted: skin.light
        id: banner
        timeout: 3000
    }

    QueryDialog {
        platformInverted: skin.light
        id: exitDialog
        titleText: "Exit Symspot?"
        message: "Music playing on this phone will stop."
        acceptButtonText: "Exit"
        rejectButtonText: "Cancel"
        onAccepted: window.exitNow()
    }

    // --- pages ----------------------------------------------------------------
    Component {
        id: mainPage
        MainPage {
            objectName: "Main"
            store: appStore
            onExitRequested: window.askExit()
            onBackRequested: window.backFromRoot()
        }
    }
    Component {
        id: welcomePage
        WelcomePage {
            objectName: "Welcome"
            store: appStore
            onPaired: window.showMain()
            onExitRequested: window.askExit()
        }
    }
    Component {
        id: collectionPage
        CollectionPage { objectName: "Collection"; store: appStore }
    }
    Component {
        id: artistPage
        ArtistPage { objectName: "Artist"; store: appStore }
    }
    Component {
        id: listPage
        ListPage { objectName: "List"; store: appStore }
    }
    Component {
        id: replayPage
        ReplayPage { objectName: "Replay"; store: appStore }
    }
    Component {
        id: nowPlayingPage
        NowPlayingPage { objectName: "NowPlaying"; store: appStore }
    }
    Component {
        id: queuePage
        QueuePage { objectName: "Queue"; store: appStore }
    }
    Component {
        id: localPage
        LocalPage { objectName: "Local"; store: appStore }
    }
    Component {
        id: devicesPage
        DevicesPage { objectName: "Devices"; store: appStore }
    }
    Component {
        id: settingsPage
        SettingsPage {
            objectName: "Settings"
            store: appStore
            onUnpairRequested: {
                window.unpairedByUser = true;
                appStore.handleUnpaired();
            }
            onExitRequested: window.askExit()
        }
    }

    Component.onCompleted: {
        relay.connectNetwork();
        if (appStore.paired)
            pageStack.push(mainPage);
        else
            pageStack.push(welcomePage);
    }
}
