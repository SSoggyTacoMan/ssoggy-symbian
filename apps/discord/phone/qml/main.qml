// Symbiscord: a Discord client for Symbian Belle, talking to its own relay or, in
// direct mode, to Discord itself.
import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/theme.js" as T
import "js/util.js" as U

PageStackWindow {
    id: app
    showStatusBar: true      // native Belle status bar + pull-down notification shade
    showToolBar: true        // native bottom toolbar (Back / Options), no hamburger
    platformInverted: client.lightTheme  // D9: light theme flips the Belle platform style too

    Client {
        id: client
        onPing: app.mentioned(author, text, channelName, channelId)
        onNotice: app.toast(text)
        onSignInNeeded: app.openLogin()
        onSessionEnded: { pageStack.clear(); app.openSetup(true); }
        onChannelGone: app.channelGone()
        // Signed in (QR approved on the other phone): leave the login page.
        onSignedInChanged: if (client.signedIn && pageStack.currentPage
                               && pageStack.currentPage.objectName === "login") app.goHome()
    }

    // Optional QtMobility pieces, loaded so a missing module can't stop the app.
    Loader { id: haptics; source: "Haptics.qml" }
    Loader { id: sound; source: "Sound.qml" }
    Loader { id: profile; source: "Profile.qml" }

    InfoBanner { id: banner }

    // D7: quick-action ping banner (the nokia-whatsapp pop-up idea, in-app): sender + text,
    // "n of m" navigation when several pings queue up, Mark read / Open actions.
    property variant pingQueue: []
    property int pingIndex: 0
    Rectangle {
        id: pingBanner
        anchors.top: parent.top
        width: parent.width
        height: visible ? 76 : 0
        color: "#1e1f22"
        border.color: "#3ba55c"
        border.width: 1
        visible: app.pingQueue.length > 0 && Qt.application.active
        clip: true
        Column {
            anchors.fill: parent
            anchors.margins: 8
            spacing: 4
            Text {
                textFormat: Text.PlainText   // remote strings: never auto-detect rich text
                width: parent.width
                maximumLineCount: 2
                elide: Text.ElideRight
                wrapMode: Text.Wrap
                color: "white"
                font.pixelSize: 15
                text: app.pingQueue.length > 0
                      ? app.pingQueue[app.pingIndex].author + app.pingQueue[app.pingIndex].where + ": "
                        + app.pingQueue[app.pingIndex].text
                      : ""
            }
            Row {
                spacing: 12
                Text {
                    textFormat: Text.PlainText
                    visible: app.pingQueue.length > 1
                    color: "#949ba4"; font.pixelSize: 13
                    text: (app.pingIndex + 1) + " of " + app.pingQueue.length
                }
                Text {
                    textFormat: Text.PlainText
                    visible: app.pingQueue.length > 1
                    color: "#949ba4"; font.pixelSize: 13
                    text: "◀"
                    MouseArea { anchors.fill: parent; anchors.margins: -8
                        onClicked: app.pingIndex = (app.pingIndex + app.pingQueue.length - 1) % app.pingQueue.length }
                }
                Text {
                    textFormat: Text.PlainText
                    visible: app.pingQueue.length > 1
                    color: "#949ba4"; font.pixelSize: 13
                    text: "▶"
                    MouseArea { anchors.fill: parent; anchors.margins: -8
                        onClicked: app.pingIndex = (app.pingIndex + 1) % app.pingQueue.length }
                }
                Item { width: 1; height: 1 }
                Text {
                    textFormat: Text.PlainText
                    color: "#949ba4"; font.pixelSize: 14
                    text: "Mark read"
                    MouseArea { anchors.fill: parent; anchors.margins: -8; onClicked: app.pingMarkRead() }
                }
                Text {
                    textFormat: Text.PlainText
                    color: "#00a8fc"; font.pixelSize: 14; font.bold: true
                    text: "Open"
                    MouseArea { anchors.fill: parent; anchors.margins: -8; onClicked: app.pingOpen() }
                }
            }
        }
    }

    // D7: "remind me about unread mentions" — while hidden, repeat the system pop-up at
    // most 3 times, 5 minutes apart (setting, default off).
    property int remindCount: 0
    Timer {
        id: remindTimer
        interval: 300000
        repeat: true
        onTriggered: {
            if (!client.remindMentions) {   // setting turned off while hidden: stop reminding
                app.remindCount = 0;
                stop();
                return;
            }
            if (Qt.application.active || app.pingQueue.length === 0 || app.remindCount >= 3) {
                app.remindCount = 0;
                stop();
                return;
            }
            app.remindCount++;
            var p = app.pingQueue[app.pingIndex];
            nativeApi.systemNotify(p.author + p.where, p.text, p.channelId);
            if (app.remindCount >= 3) { app.remindCount = 0; stop(); }
        }
    }

    // Relay certificate trust (relay mode only): first contact and certificate changes
    // are never silent — the dialog shows the fingerprint and only Trust pins it.
    TrustDialog {
        id: trustDialog
        onTrusted: client.start()   // retry the connection that failed on the untrusted cert
    }
    Connections {
        target: nativeApi
        onCertificateSeen: if (!client.direct) trustDialog.open()
    }

    // One sign-out dialog for every page: the action means the same thing everywhere.
    QueryDialog {
        id: signOutDialog
        titleText: "Sign out?"
        message: client.direct
                 ? "This phone forgets your Discord token and Discord signs it out. To use Symbiscord again you sign in again."
                 : "The relay forgets your Discord token. To use Symbiscord again you scan a new QR code."
        acceptButtonText: "Sign out"
        rejectButtonText: "Cancel"
        onAccepted: client.signOut(function (ok) {
            if (!ok) app.toast("Couldn't sign out. Try again.");
        })
    }

    // Long-press on a DM, server or channel row: mute or unmute it on this phone.
    ContextMenu {
        id: muteMenu
        property string target: ""
        property bool muted: false
        MenuLayout {
            MenuItem {
                text: muteMenu.muted ? "Unmute notifications" : "Mute notifications"
                onClicked: app.toggleMute(muteMenu.target)
            }
            MenuItem {
                text: "Mark as unread"
                onClicked: client.markUnread(muteMenu.target, function (ok) {
                    if (!ok) app.toast("Couldn't mark as unread.");
                })
            }
        }
    }

    // A background pop-up was tapped: come forward on that conversation.
    Connections {
        target: nativeApi
        onNotificationTapped: app.openFromPopup(tag)
        onDownloadDone: client.saveDone(id, path)
    }
    Connections {
        target: client
        onNote: app.toast(text)
    }

    function openImageViewer(src) {
        pageStack.push(Qt.resolvedUrl("ImageViewerPage.qml"), pages({ src: src }));
    }

    function openSearch(channelId, guildId) {
        pageStack.push(Qt.resolvedUrl("SearchPage.qml"),
                        pages({ channelId: channelId || "", guildId: guildId || "" }));
    }

    function openUserProfile(uid, gid) {
        pageStack.push(Qt.resolvedUrl("UserProfilePage.qml"),
                        pages({ userId: uid, guildId: gid || "" }));
    }

    // QML 1 has no clipboard API, but TextEdit can copy its own selection.
    TextEdit { id: clip; visible: false }

    function tap() { if (haptics.status === Loader.Ready) haptics.item.tap(); }
    function buzz() { if (haptics.status === Loader.Ready) haptics.item.buzz(); }
    // Remote text (names, message snippets) must never be parsed as markup.
    function toast(t) { banner.text = String(t).replace(/</g, "\u2039"); banner.open(); }
    function copy(t) {
        clip.text = t;
        clip.selectAll();
        clip.copy();
        toast("Copied");
    }

    function mentioned(author, text, channelName, channelId) {
        var page = pageStack.currentPage;
        var looking = Qt.application.active && page && page.objectName === "chat" &&
                      channelId === client.currentChannel && client.viewerAtBottom;
        if (looking) {
            tap();                                   // already reading it: a subtle nudge
            return;
        }
        // The tone follows the phone's profile (none on Silent), like Messaging does.
        var toneOk = profile.status !== Loader.Ready || profile.item.toneAllowed();
        if (toneOk && sound.status === Loader.Ready) sound.item.ping();
        buzz();
        channelName = String(channelName || "");
        var where = "";
        if (channelName.charAt(0) === "#") where = " in " + channelName;
        else if (channelName !== "" && channelName !== author) where = " in " + channelName;
        var ping = { author: String(author || "?"), where: where,
                     text: String(text || ""), channelId: String(channelId || "") };
        if (Qt.application.active) {
            // D7: queue the ping and show the quick-action banner (Open / Mark read / n of m)
            if (pingQueue.length >= 20) pingQueue.shift();   // a flood can't grow this forever
            pingQueue.push(ping);
            if (pingIndex >= pingQueue.length) pingIndex = pingQueue.length - 1;
            // no pingBanner.visible assignment: it would break the visibility binding
            // (queue non-empty && app active), leaving an empty banner with Open/Mark read.
        } else {
            // In the background the in-app banner can't be seen: ask the system instead.
            nativeApi.systemNotify(ping.author + where, ping.text, channelId);
            // D7: optionally repeat the pop-up (at most 3 times, 5 min apart, default off)
            if (client.remindMentions) {
                pingQueue.push(ping);
                if (!remindTimer.running) { remindCount = 0; remindTimer.start(); }
            }
        }
    }

    function pingOpen() {
        if (pingQueue.length === 0) return;
        var p = pingQueue[pingIndex];
        pingQueue.splice(pingIndex, 1);
        if (pingIndex >= pingQueue.length) pingIndex = Math.max(0, pingQueue.length - 1);
        openFromPopup(p.channelId);
    }

    function pingMarkRead() {
        if (pingQueue.length === 0) return;
        var p = pingQueue[pingIndex];
        pingQueue.splice(pingIndex, 1);
        if (pingIndex >= pingQueue.length) pingIndex = Math.max(0, pingQueue.length - 1);
        client.markReadChannel(p.channelId);
        if (pingQueue.length === 0) toast("Marked as read");
    }

    // Back on the home screen. Symbian's own Messaging doesn't close there: it goes
    // behind other apps and keeps receiving, and Options -> Exit really quits.
    // DECISION (owner): return "hide" to work like Messaging, or "quit" to close the
    // app like before (then pings stop until you open it again).
    function backAtHome() {
        return "hide";
    }
    function leaveHome() {
        if (backAtHome() === "quit") Qt.quit();
        else {
            nativeApi.sendToBackground();   // D7: background cadence starts here; appActive binding follows the OS flag
        }
    }

    function openFromPopup(cid) {
        nativeApi.bringToForeground();
        client.restartPoll();              // D7: resume normal polling; appActive binding follows bringToForeground()
        var page = pageStack.currentPage;
        if (!page || !client.signedIn || cid === "") return;
        // Not while signing in or setting up: those pages own the whole screen.
        if (page.objectName === "login" || page.objectName === "setup") return;
        if (page.objectName === "chat" && client.currentChannel === cid) return;
        // Unknown channel (deleted, access lost, not loaded): leave the pages as they are.
        if (!client.hasChannel(cid)) {
            toast("That conversation isn't available.");
            return;
        }
        // Like opening it from Mentions: Home underneath, the chat on top, so Back
        // walks up the way it always does.
        while (pageStack.depth > 1) pageStack.pop(undefined, true);
        openChat(cid);
    }

    function muteMenuFor(id) {
        muteMenu.target = id;
        muteMenu.muted = client.isMuted(id);
        muteMenu.open();
    }
    function toggleMute(id) {
        if (!id) return;
        var on = !client.isMuted(id);
        client.setMuted(id, on);
        toast(on ? "Muted on this phone: no sound or pop-ups." : "Unmuted.");
    }

    function pages(extra) {
        var p = { client: client, app: app };
        for (var k in extra) p[k] = extra[k];
        return p;
    }
    // Device check rows: are the optional QtMobility pieces loaded? (Each is behind a
    // Loader, so a missing module must not stop the app — or the check.)
    function multimediaOk() { return sound.status === Loader.Ready && haptics.status === Loader.Ready; }
    function profileOk() { return profile.status === Loader.Ready; }
    function openDeviceCheck() {
        pageStack.push(Qt.resolvedUrl("DeviceCheckPage.qml"), pages({}));
    }
    function openDiagnostics() {
        pageStack.push(Qt.resolvedUrl("DiagnosticsPage.qml"), pages({}));
    }

    // D9: sign out AND wipe everything stored on this phone (token in direct mode, relay
    // address/key, settings, drafts, mutes, caches, voice files).
    QueryDialog {
        id: wipeDialog
        titleText: "Sign out and wipe?"
        message: "Signs out of Discord and deletes everything Symbiscord stored on this phone: the token (direct mode), relay address and key, settings, drafts, mutes, caches and downloaded voice files. You start from setup next time."
        acceptButtonText: "Wipe"
        rejectButtonText: "Cancel"
        onAccepted: client.wipeAll(function (ok) {
            if (!ok) { app.toast("Couldn't wipe. Try again."); return; }
            pageStack.clear();   // a shared relay's sign-out may have opened Setup already
            app.openSetup(true);
        })
    }
    function confirmWipe() { wipeDialog.open(); }
    function openSetup(firstRun) { pageStack.push(Qt.resolvedUrl("SetupPage.qml"), pages({ firstRun: firstRun })); }
    function confirmSignOut() { signOutDialog.open(); }
    function channelGone() {
        // The open conversation disappeared (deleted or access lost): go up a level.
        var page = pageStack.currentPage;
        if (!page || (page.objectName !== "chat" && page.objectName !== "pins")) return;
        if (page.objectName === "pins") pageStack.pop(undefined, true);
        if (pageStack.currentPage && pageStack.currentPage.objectName === "chat") pageStack.pop();
        toast("That channel is no longer available.");
    }
    function openLogin() {
        signOutDialog.close();
        if (pageStack.currentPage && pageStack.currentPage.objectName === "login") return;
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("LoginPage.qml"), pages({}), true);
    }
    function goHome(initialTab) {
        signOutDialog.close();
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("HomePage.qml"), pages({ initialTab: initialTab || "" }), true);
    }
    function openGuild(gid) {
        client.openGuild(gid);
        pageStack.push(Qt.resolvedUrl("ChannelsPage.qml"), pages({}));
    }
    function openForum(cid) {
        var name = client.channelName(cid);
        pageStack.push(Qt.resolvedUrl("ForumPage.qml"),
                       pages({ forumId: cid, forumName: name }));
    }
    function openNewThread(cid, mid, tag, suggested) {
        pageStack.push(Qt.resolvedUrl("NewThreadPage.qml"),
                       pages({ channelId: cid, messageId: mid, tagId: tag, suggested: suggested }));
    }
    function openPins() {
        if (client.currentChannel === "") return;
        client.loadPins(client.currentChannel);
        pageStack.push(Qt.resolvedUrl("PinsPage.qml"), pages({}));
    }
    function openChat(cid, mid) {
        // Re-opening the channel that is already current (after Back) reloads it:
        // it may have failed to load, or be stale.
        client.focusMid = mid || "";      // a ping from Mentions: show that message
        client.openChannel(cid, cid === client.currentChannel);
        pageStack.push(Qt.resolvedUrl("ChatPage.qml"), pages({}));
    }

    Component.onCompleted: {
        client.loadSettings();
        // D9: apply theme, font scale, density and clock before any page is created (bindings don't re-evaluate)
        T.apply(client.lightTheme, client.fontScale, client.compactMessages);
        U.setClock12(client.clock12);
        if (!client.configured) {
            pageStack.push(Qt.resolvedUrl("SetupPage.qml"), pages({ firstRun: true }), true);
            return;
        }
        var last = client.lastChannel();
        goHome(last.channel !== "" && last.guild === client.dmGuild ? "dms" : "");
        if (last.channel !== "") {
            // Straight back into the last conversation; Back still walks up the stack.
            client.resume(last);
            // A DM goes back to the DMs tab; a server channel to its channel list.
            if (last.guild !== client.dmGuild)
                pageStack.push(Qt.resolvedUrl("ChannelsPage.qml"), pages({}), true);
            pageStack.push(Qt.resolvedUrl("ChatPage.qml"), pages({}), true);
        }
        client.start();
    }
}
