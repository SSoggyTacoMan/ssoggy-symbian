// Symbslack: a Slack client for Symbian Belle, talking to its own relay (relay/slackrelay).
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/theme.js" as T

PageStackWindow {
    id: app
    showStatusBar: true      // native Belle status bar + pull-down notification shade
    showToolBar: true        // native bottom toolbar (Back / tabs / Options)
    platformInverted: false  // dark; applyTheme() turns on Belle's light (inverted) style

    Client {
        id: client
        onPing: app.alert(author, text, channelName, channelId, kind)
        onNotice: app.toast(text)
        onSignInNeeded: app.openLogin()
        onChannelGone: app.channelGone()
        // Signed in on the login page: on to the workspace.
        onSignedInChanged: if (client.signedIn && pageStack.currentPage
                               && pageStack.currentPage.objectName === "login") app.goHome()
    }

    // Optional QtMobility pieces, loaded so a missing module can't stop the app.
    Loader { id: haptics; source: "Haptics.qml" }
    Loader { id: sound; source: "Sound.qml" }

    InfoBanner { id: banner }

    // One sign-out dialog for every page: the action means the same thing everywhere.
    QueryDialog {
        id: signOutDialog
        titleText: "Sign out of Slack?"
        message: (client.direct ? "This phone" : "The relay") + " forgets your Slack session and Slack signs it out. To use Symbslack again you sign in again."
        acceptButtonText: "Sign out"
        rejectButtonText: "Cancel"
        onAccepted: client.signOut(function (ok) {
            if (!ok) app.toast("Couldn't sign out. Try again.");
        })
    }

    // QML 1 has no clipboard API, but TextEdit can copy its own selection.
    TextEdit { id: clip; visible: false }

    // Dark (true black, the default), Light, or "auto": follow the phone's theme. Runs before
    // any page is made, because pages read T.* once when they are built.
    function applyTheme() {
        var mode = client.setting("theme", "auto");
        var light = mode === "light" || (mode === "auto" && typeof platformStyle !== "undefined"
                                         && T.isLightText(platformStyle.colorNormalLight));
        T.apply(light ? "light" : "dark");
        app.platformInverted = light;
        signOutDialog.platformInverted = light;
    }
    // A theme change: rebuild the pages so every colour is read again, back on the You tab.
    function setTheme(mode) {
        client.setSetting("theme", mode);
        applyTheme();
        if (!client.configured) return;
        goHome();
        var home = pageStack.currentPage;
        if (home && home.openTab) home.openTab("you");
    }

    function tap() { if (haptics.status === Loader.Ready) haptics.item.tap(); }
    function buzz() { if (client.alertVibrate && haptics.status === Loader.Ready) haptics.item.buzz(); }
    // Remote text (names, message snippets) must never be parsed as markup.
    function toast(t) { banner.text = String(t).replace(/</g, "‹"); banner.open(); }
    function copy(t) {
        clip.text = t;
        clip.selectAll();
        clip.copy();
        toast("Copied");
    }

    // A mention, DM or thread reply (filtered by the Alerts settings in Client.shouldAlert).
    function alert(author, text, channelName, channelId, kind) {
        var page = pageStack.currentPage;
        var looking = Qt.application.active && page && page.objectName === "chat" &&
                      channelId === client.currentChannel && client.viewerAtBottom;
        if (looking) {
            tap();                                   // already reading it: a subtle nudge
            return;
        }
        if (client.alertTone && sound.status === Loader.Ready) sound.item.ping();
        buzz();
        channelName = String(channelName || "");
        var where = channelName !== "" && channelName !== author ? " in " + channelName : "";
        toast(author + where + ": " + text);
        if (!Qt.application.active) nativeApi.notify(author + where, text);
    }
    // Message links: only http(s), mailto and tel leave the app (Native.openUrl refuses the rest).
    function openLink(url) {
        if (!nativeApi.openUrl(String(url))) toast("Couldn't open that link.");
    }

    function pages(extra) {
        var p = { client: client, app: app };
        for (var k in extra) p[k] = extra[k];
        return p;
    }
    function openSetup(firstRun) { pageStack.push(Qt.resolvedUrl("SetupPage.qml"), pages({ firstRun: firstRun })); }
    function confirmSignOut() { signOutDialog.open(); }
    function channelGone() {
        // The open conversation disappeared (archived, left, access lost): go up a level.
        if (!pageStack.currentPage || pageStack.currentPage.objectName !== "chat") return;
        pageStack.pop();
        toast("That conversation is no longer available.");
    }
    function openLogin() {
        signOutDialog.close();
        if (pageStack.currentPage && pageStack.currentPage.objectName === "login") return;
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("LoginPage.qml"), pages({}), true);
    }
    function goHome() {
        signOutDialog.close();
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("HomePage.qml"), pages({}), true);
    }
    function openChat(cid, mid) {
        // Re-opening the conversation that is already current (after Back) reloads it:
        // it may have failed to load, or be stale.
        client.focusMid = mid || "";      // from search or activity: show that message
        client.openChannel(cid, cid === client.currentChannel);
        pageStack.push(Qt.resolvedUrl("ChatPage.qml"), pages({}));
    }
    function openThread(cid, ts) {
        client.openThread(cid, ts);
        pageStack.push(Qt.resolvedUrl("ThreadPage.qml"), pages({}));
    }
    function openThreads() {
        client.loadThreads();
        pageStack.push(Qt.resolvedUrl("ThreadsPage.qml"), pages({}));
    }
    function openImage(path, title, w, h) {
        if (!path) return;
        pageStack.push(Qt.resolvedUrl("ImageViewerPage.qml"), pages({ path: path, title: title || "", imgW: w || 0, imgH: h || 0 }));
    }
    // `query` starts the search at once, e.g. "in:#general " from a channel's details.
    function openSearch(query) {
        var p = pageStack.push(Qt.resolvedUrl("SearchPage.qml"), pages({}));
        if (query) p.prefill(query);
    }
    function openInfo() {
        if (client.currentChannel === "") return;
        client.loadPins(client.currentChannel);
        pageStack.push(Qt.resolvedUrl("ChannelInfoPage.qml"), pages({}));
    }

    Component.onCompleted: {
        client.loadSettings();
        applyTheme();
        if (!client.configured) {
            pageStack.push(Qt.resolvedUrl("SetupPage.qml"), pages({ firstRun: true }), true);
            return;
        }
        goHome();
        var last = client.lastChannel();
        if (last.channel !== "") {
            // Straight back into the last conversation; Back goes to Home.
            client.resume(last);
            pageStack.push(Qt.resolvedUrl("ChatPage.qml"), pages({}), true);
        }
        client.start();
    }
}
