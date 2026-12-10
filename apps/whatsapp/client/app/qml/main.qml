import QtQuick 1.1
import com.nokia.symbian 1.1
import com.nokia.extras 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store
import "js/Live.js" as Live
import "js/Pending.js" as Pending

PageStackWindow {
    id: app

    showStatusBar: true
    showToolBar: true
    platformSoftwareInputPanelEnabled: true

    // WhatsApp green only for outgoing bubbles, unread badges and the send button (PLAN section 4)
    property color green: "#25D366"
    // When anything last went out, across all chats: the relay wants 3 s between sends per key and
    // counts every refusal as a strike, so the chat pages pace themselves instead of being refused.
    property real lastSendAt: 0
    property int sendSpacingMs: 3200
    property real sendBlockedUntil: 0

    function sendWaitMs() {
        return Math.max(lastSendAt + sendSpacingMs, sendBlockedUntil) - new Date().getTime();
    }

    function blockSends(seconds) {
        sendBlockedUntil = Math.max(sendBlockedUntil, new Date().getTime() + seconds * 1000);
    }

    function actionError(what, status, data) {
        if (status === 429) {
            var seconds = (data && data.retry_after) || 5;
            blockSends(seconds);
            return what + ": too much at once. Try again in " + seconds + " s.";
        }
        return what + ": " + Util.friendlyError(status, data);
    }

    function beginAction(what, wait) {
        wait = Math.max(sendWaitMs(), wait || 0);
        if (wait > 0) {
            statusMessage(what + ": try again in " + Math.ceil(wait / 1000) + " s.");
            return false;
        }
        lastSendAt = new Date().getTime();
        return true;
    }
    property color outgoing: "#005C4B"

    property string accountState: "unknown"   // ready | linking | connecting | unlinked
    property bool gatewayDown: false
    property bool online: true
    property bool keyRejected: false
    // True while the link screen is the whole app: there are no chat pages until WhatsApp is linked.
    property bool gated: false
    property int pollFailures: 0  // in a row; one dropped long-poll is normal on a phone and stays quiet
    // Names the linked WhatsApp number (from /me). Queued messages carry it, and the relay sends
    // them only while that same number is linked.
    property string numberTag: ""
    property string openChat: ""
    property int seq: 0
    // Bumped when the account changes (start(), unlink): replies to requests sent before
    // then belong to the old connection and must not mark the new one as linked.
    property int linkEpoch: 0
    property bool polling: false
    property int retryDelay: 2000
    property real lastNotify: 0

    // voice note playback (one at a time)
    property string voiceId: ""
    property string voiceLoadingId: ""
    property bool voicePlaying: false
    property int voicePosition: 0
    property int voiceDuration: 0

    signal messageEvent(variant m)
    signal ackEvent(variant a)
    signal deleteEvent(variant d)
    signal statusMessage(string text)
    signal chatsUpdated               // anything in the chat list changed (filtered views rebuild)
    signal typingEvent(variant t)     // {chat, state: typing|recording|"", who}

    // phone-only preferences (Store.js), read once and kept here so pages can bind to them
    property bool sendTypingPref: Store.flag("typing", true)
    property bool enterSendsPref: Store.flag("enterSends", false)
    property int typingActive: 0

    Binding {
        target: platform
        property: "composerEnterEnabled"
        value: !!pageStack.currentPage && !!pageStack.currentPage.composerEnterEnabled
    }

    // The green Call key belongs to the page while it offers someone to call (ChatPage.callNumber).
    Binding {
        target: platform
        property: "callKeyEnabled"
        value: !!pageStack.currentPage && !!pageStack.currentPage.callNumber
    }

    // A tapped link, e-mail address or phone number opens in the phone's own app, like in Messages.
    function openLink(url) {
        if (!platform.openUrl(url))
            statusMessage("Couldn't open " + url.replace(/^(tel|mailto):/, ""));
    }

    // An ordinary phone call through the phone's dialler; WhatsApp calls aren't supported.
    function call(number) {
        if (number !== "")
            openLink("tel:" + number);
    }

    ListModel { id: chatModel }
    property alias chats: chatModel
    ListModel { id: archivedModel }   // chats archived in WhatsApp, on their own page
    property alias archived: archivedModel

    // What the phone still has to send, across all chats; kept on the phone (Outbox.qml).
    Outbox { id: outboxQueue }
    property alias outbox: outboxQueue

    // ---------------------------------------------------------------- network
    function request(method, path, body, cb, base) {
        var xhr = new XMLHttpRequest();
        var epoch = linkEpoch;
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            Pending.release(xhr);
            var data = null;
            try {
                data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
            } catch (e) {
                data = null;
            }
            if (xhr.status === 401 && !base && epoch === linkEpoch)
                app.keyRejected = true;  // only the current account's key, not a replaced one
            if (cb)
                cb(xhr.status, data);
        };
        Pending.hold(xhr);  // see Pending.js: an unreferenced request can be collected mid-flight
        xhr.open(method, (base || config.relayUrl) + path);
        if (body !== undefined && body !== null) {
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.send(JSON.stringify(body));
        } else {
            xhr.send();
        }
        return xhr;
    }

    function avatarUrl(chatId, size) {
        return config.relayUrl + "/avatar/" + encodeURIComponent(chatId) + "?s=" + (size <= 48 ? 48 : 96);
    }

    function mediaUrl(msgId, w) {
        return config.relayUrl + "/media/" + encodeURIComponent(msgId) + "?w=" + w;
    }

    // ---------------------------------------------------------------- start-up
    function start() {
        linkEpoch++;
        keyRejected = false;
        accountState = "unknown";  // never gate the new account on the old one's state
        seq = parseInt(Store.get("seq:" + config.relayUrl, "0"), 10) || 0;
        var cached = Store.getJson("chats:" + config.relayUrl, []);
        chatModel.clear();
        archivedModel.clear();
        for (var i = 0; i < cached.length; i++)
            upsertChat(cached[i]);
        numberTag = Store.get(numberKey(), "");  // known while offline too
        outboxQueue.open("outbox:" + config.relayUrl + "#" + config.accountTag);
        gated = !everLinked();
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl(gated ? "LinkPage.qml" : "ChatListPage.qml"));
        refreshMe(function (state) {
            if (state === "ready")
                loadChats();
        });
        startPolling();
    }

    // "connecting" is not a reason to leave the chats: the server reconnects by itself.
    onAccountStateChanged: {
        if (accountState === "unlinked" || accountState === "linking")
            showLink();
        else if (accountState === "ready")
            refreshMe(null);  // a new link may be another number: learn it before anything is queued
    }

    // The server says WhatsApp is no longer linked: the chats go away until it is again. If that was
    // a false alarm, the link page's /link/start answers "ready" and leads straight back.
    function showLink() {
        if (gated || !config.configured)
            return;
        gated = true;
        Store.set(linkedKey(), "");
        numberTag = "";  // queued messages keep their own stamp; new ones get the next number's
        Store.set(numberKey(), "");
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl("LinkPage.qml"));
    }

    function signOut() {
        request("POST", "/link/reset", {}, function (status, data) {
            if (status !== 200 || !data) {  // still linked on the server: keep everything, say why
                statusMessage(actionError("Couldn't sign out", status, data));
                return;
            }
            chatModel.clear();
            archivedModel.clear();
            Store.setJson("chats:" + config.relayUrl, []);
            forgetLinked(data.seq);  // a new link may be another number; drops older replies and events
            accountState = "unlinked";
            showLink();
        });
    }

    function refreshMe(done) {
        var epoch = linkEpoch;
        request("GET", "/me", null, function (status, data) {
            if (epoch !== linkEpoch)
                return;  // asked before an unlink or an account switch
            if (status === 200 && data) {
                online = true;  // not the long-poll's failure count: /events can fail while /me works
                gatewayDown = data.gateway === "down";
                if (data.number && data.number !== numberTag) {
                    numberTag = data.number;
                    Store.set(numberKey(), numberTag);
                }
                accountState = data.state;
                if (data.state === "ready")
                    markEverLinked();
                if (seq === 0 || seq > data.last_seq)
                    seq = data.last_seq;  // nothing to replay from before we knew this relay
                if (done) done(data.state);
            } else if (done) {
                done("");
            }
        });
    }

    function loadChats(done) {
        request("GET", "/chats", null, function (status, data) {
            if (status === 200 && data) {
                chatModel.clear();
                archivedModel.clear();
                var all = data.chats.concat(data.archived || []);  // an older relay sends no "archived"
                for (var i = 0; i < all.length; i++)
                    upsertChat(all[i]);
                saveChats();
                chatsUpdated();
            }
            if (done) done(status);
        });
    }

    function typingText(t, isGroup) {
        if (!t || t.state === "")
            return "";
        var what = t.state === "recording" ? "recording audio" : "typing";
        return t.who !== "" && isGroup ? t.who + " is " + what : what;
    }

    function saveChats() {
        var list = [];
        function keep(model, max, archived) {
            for (var i = 0; i < model.count && i < max; i++) {
                var c = model.get(i);
                list.push({ id: c.chatId, name: c.name, initials: c.initials, group: c.group, snippet: c.snippet,
                            snippet_me: c.snippetMe, snippet_type: c.snippetType, ts: c.ts, unread: c.unread,
                            muted: c.muted, archived: archived });
            }
        }
        keep(chatModel, 60, false);
        keep(archivedModel, 40, true);
        Store.setJson("chats:" + config.relayUrl, list);
    }

    // "This account was linked on this phone before", per relay and personal key: another
    // account on the same relay starts with the QR page.
    function numberKey() {
        return "number:" + config.relayUrl + "#" + config.accountTag;
    }

    function linkedKey() {
        return "linked:" + config.relayUrl + "#" + config.accountTag;
    }

    function everLinked() {
        return Store.get(linkedKey(), "") === "1";
    }

    // Older builds kept one marker per relay. It belongs to the account configured when this
    // build first starts, so it moves to that account's key at boot, before Settings or the
    // welcome page can switch accounts.
    function migrateLegacyLinked() {
        var old = "linked:" + config.relayUrl;
        if (Store.get(old, "") !== "1")
            return;
        Store.set(old, "");
        Store.set(linkedKey(), "1");
    }

    // The server was renamed and Config switched to the new address: what is kept per address
    // moves along, so the phone stays linked and unsent messages still go out.
    function moveServer() {
        var from = config.movedFromUrl;
        if (!from)
            return;
        var tag = "#" + config.movedFromTag;
        moveStored("seq:" + from, "seq:" + config.relayUrl);
        moveStored("chats:" + from, "chats:" + config.relayUrl);
        moveStored("linked:" + from, "linked:" + config.relayUrl);  // older builds' marker
        moveStored("linked:" + from + tag, linkedKey());
        moveStored("number:" + from + tag, numberKey());
        moveStored("outbox:" + from + tag, "outbox:" + config.relayUrl + "#" + config.accountTag);
    }

    function moveStored(from, to) {
        var value = Store.get(from, "");
        if (value === "")
            return;
        Store.set(to, value);
        Store.set(from, "");
    }

    // The configured account changed: replies to anything asked before are stale.
    function accountChanged() {
        linkEpoch++;
    }

    function markEverLinked() {
        if (!everLinked())
            Store.set(linkedKey(), "1");
    }

    // After /link/reset. boundarySeq is the relay's event cursor at the reset: events from
    // before it (a "ready" of the old link) are never replayed; later ones (a new link) are.
    function forgetLinked(boundarySeq) {
        linkEpoch++;
        outboxQueue.clear();  // a new link may be another number: never send the old queue there
        Store.set(linkedKey(), "");
        numberTag = "";
        Store.set(numberKey(), "");
        if (boundarySeq !== undefined && boundarySeq !== null && boundarySeq >= 0) {
            seq = boundarySeq;
            Store.set("seq:" + config.relayUrl, seq);
        }
    }

    function linked() {
        if (!pageStack.currentPage || pageStack.currentPage.objectName !== "linkPage")
            return;  // already handled
        accountState = "ready";
        markEverLinked();
        start();
    }

    // ---------------------------------------------------------------- chat list
    function indexIn(model, id) {
        for (var i = 0; i < model.count; i++)
            if (model.get(i).chatId === id)
                return i;
        return -1;
    }

    // The list holding this chat (main or archived), or null when neither does.
    function modelOf(id) {
        return indexIn(chatModel, id) >= 0 ? chatModel : indexIn(archivedModel, id) >= 0 ? archivedModel : null;
    }

    function chatById(id) {
        var model = modelOf(id);
        return model ? model.get(indexIn(model, id)) : null;
    }

    function chatName(id) {
        var c = chatById(id);
        return c ? c.name : "";
    }

    function upsertChat(c) {
        var row = { chatId: c.id, name: c.name, initials: c.initials || "#", group: !!c.group,
                    snippet: c.snippet || "", snippetMe: !!c.snippet_me, snippetType: c.snippet_type || "text",
                    ts: c.ts || 0, unread: c.unread || 0, muted: !!c.muted, typing: "", typingUntil: 0 };
        var target = c.archived ? archivedModel : chatModel;
        var source = modelOf(c.id);
        var at = -1;
        if (source) {
            at = indexIn(source, c.id);
            var old = source.get(at);
            if (old.typingUntil > new Date().getTime() && !(c.snippet_me === false && row.ts > old.ts)) {
                row.typing = old.typing;  // still typing (a message from them ends it)
                row.typingUntil = old.typingUntil;
            }
            if (source === target && (at === 0 || target.get(at - 1).ts >= row.ts)
                    && (at + 1 >= target.count || target.get(at + 1).ts <= row.ts)) {
                target.set(at, row);  // same place: update in place, no remove/insert flicker
                chatsUpdated();
                return;
            }
            source.remove(at);
        }
        var pos = 0;
        while (pos < target.count && target.get(pos).ts > row.ts)
            pos++;
        target.insert(pos, row);
        chatsUpdated();
    }

    function setChatField(id, field, value) {
        var model = modelOf(id);
        if (model) {
            model.setProperty(indexIn(model, id), field, value);
            chatsUpdated();
        }
    }

    function removeChat(id) {
        var model = modelOf(id);
        if (model) {
            model.remove(indexIn(model, id));
            chatsUpdated();
        }
    }

    function markRead(id) {
        setChatField(id, "unread", 0);
        request("POST", "/chats/" + encodeURIComponent(id) + "/read", {}, null);
    }

    function markUnread(id) {
        var c = chatById(id);
        if (c && c.unread === 0)
            setChatField(id, "unread", 1);
        request("POST", "/chats/" + encodeURIComponent(id) + "/unread", {}, null);
    }

    // Our own "typing..." in a chat: typing | recording | paused. The relay throttles it too.
    function sendTyping(id, state) {
        if (!sendTypingPref || accountState !== "ready")
            return;
        request("POST", "/chats/" + encodeURIComponent(id) + "/typing", { state: state }, null);
    }

    function setPref(name, on) {
        Store.setFlag(name, on);
        if (name === "typing") sendTypingPref = on;
        if (name === "enterSends") enterSendsPref = on;
    }

    // ---------------------------------------------------------------- live events (long-poll)
    function startPolling() {
        if (polling || !config.configured)
            return;
        polling = true;
        poll();
    }

    // Tapping "Reconnecting..." or coming back to the app: try now, not when the back-off runs out.
    function reconnect() {
        if (!polling) {
            startPolling();
        } else if (retryTimer.running) {
            retryTimer.stop();
            retryDelay = 2000;
            refreshMe(null);
            poll();
        } else {
            Live.abortStale();  // the poll in flight may be hung: its callback starts a fresh one
        }
    }

    function stopPolling() {
        polling = false;
        pollWatchdog.stop();
        retryTimer.stop();
    }

    function poll() {
        if (!polling)
            return;
        pollWatchdog.restart();
        var epoch = linkEpoch;
        Live.setXhr(request("GET", "/events?since=" + seq, null, function (status, data) {
            pollWatchdog.stop();
            if (!polling)
                return;
            if (epoch !== linkEpoch) {
                poll();  // any answer from before an unlink or account switch: ask the new one
                return;
            }
            if (status === 0 && Live.wasStale()) {
                poll();  // our own watchdog cut a hung request: just ask again
                return;
            }
            if (status === 200 && data) {
                online = true;
                pollFailures = 0;
                retryDelay = 2000;
                if (data.reset) {
                    seq = data.seq;
                    loadChats();
                } else {
                    for (var i = 0; i < data.events.length; i++)
                        handleEvent(data.events[i]);
                    seq = data.seq;
                }
                Store.set("seq:" + config.relayUrl, seq);
                poll();
            } else {
                if (status === 401) {
                    polling = false;
                } else {
                    pollFailures++;
                    if (pollFailures >= 2)
                        online = false;
                    retryTimer.start();
                }
            }
        }));
    }

    Timer {  // typing indicators fade out by themselves when WhatsApp never says "paused"
        interval: 1000
        repeat: true
        running: app.typingActive > 0
        onTriggered: {
            var now = new Date().getTime(), left = 0, expired = false;
            var models = [chatModel, archivedModel];
            for (var k = 0; k < models.length; k++) {
                for (var i = 0; i < models[k].count; i++) {
                    var c = models[k].get(i);
                    if (c.typing === "")
                        continue;
                    if (c.typingUntil <= now) {
                        models[k].setProperty(i, "typing", "");
                        expired = true;
                    } else {
                        left++;
                    }
                }
            }
            app.typingActive = left;
            if (expired)
                app.chatsUpdated();
        }
    }

    Timer {  // a long-poll that hangs past the relay's 25 s answer time is dead: start a new one
        id: pollWatchdog
        interval: 40000
        onTriggered: Live.abortStale()
    }

    Timer {
        id: retryTimer
        interval: app.retryDelay
        onTriggered: {
            app.retryDelay = Math.min(app.retryDelay * 2, 60000);
            app.refreshMe(null);
            app.poll();
        }
    }

    function handleEvent(e) {
        var d = e.data;
        if (e.kind === "msg") {
            if (!d.me)
                setChatField(d.chat, "typing", "");  // their message ends their typing
            messageEvent(d);
            if (d["new"] && !d.me)
                maybeNotify(d);
        } else if (e.kind === "ack") {
            ackEvent(d);
        } else if (e.kind === "del") {
            deleteEvent(d);
        } else if (e.kind === "chat") {
            if (d.id === openChat && platform.active)
                d.unread = 0;
            upsertChat(d);
            saveChats();
        } else if (e.kind === "chat_hidden") {
            removeChat(d.id);
            saveChats();
        } else if (e.kind === "typing") {
            var chat = chatById(d.chat);
            if (chat) {
                var text = typingText(d, chat.group);
                setChatField(d.chat, "typing", text);
                setChatField(d.chat, "typingUntil", text === "" ? 0 : new Date().getTime() + 6000);
                if (text !== "")
                    typingActive++;
            }
            typingEvent(d);
        } else if (e.kind === "session") {
            var was = accountState;
            accountState = d.state;
            if (d.state === "ready")
                markEverLinked();
            if (d.state === "ready" && was !== "ready")
                loadChats();
        }
    }

    function maybeNotify(m) {
        var c = chatById(m.chat);
        if (c && c.muted)
            return;
        if (m.archived && !notifyArchived(m))  // from the relay: the chat may not be in either list
            return;
        if (platform.active && openChat === m.chat)
            return;
        if (!platform.active && !config.notifications)
            return;
        var now = new Date().getTime();
        if (now - lastNotify < 3000)
            return;  // a burst of messages gives one popup, not ten
        lastNotify = now;
        var title = chatName(m.chat) || "New message";
        if (m.author)
            title = m.author + " @ " + title;
        var text = m.type === "text" || m.type === "other" ? m.body
                 : (m.type === "image" ? "Photo" : (m.type === "audio" ? "Voice message" : "Sticker"));
        platform.notify(title, text);
        if (config.tone && toneWanted(m))
            platform.playTone();
        if (config.vibrate)
            platform.vibrate(250);
    }

    // Whether a new message in an archived chat gets a popup. Archived chats are the ones put out of
    // sight, so by default they stay silent, as in WhatsApp. `m` is the message: m.chat, m.author, m.body.
    function notifyArchived(m) {
        // TODO(maaren): return true here for the archived messages that should still interrupt.
        return false;
    }

    // Whether a message that already gets a popup should also sound the profile's message tone.
    // Muted chats, the open chat and bursts never reach here (see maybeNotify).
    function toneWanted(m) {
        // TODO(maaren): foreground policy -- see the request in the chat. Default: always sound.
        return true;
    }

    Connections {
        target: platform
        onActiveChanged: {
            if (platform.active) {
                app.reconnect();
                if (app.openChat !== "") app.markRead(app.openChat);
            } else if (!config.notifications) {
                app.stopPolling();  // user switched background checking off
            }
        }
    }

    // ---------------------------------------------------------------- voice notes
    Loader {
        id: audioLoader
        source: "AudioEngine.qml"
    }
    property bool canPlayAudio: audioLoader.status === Loader.Ready

    function toggleVoice(id) {
        if (!canPlayAudio) {
            statusMessage("This phone can't play voice notes (QtMultimediaKit missing)");
            return;
        }
        var p = audioLoader.item;
        if (voiceId === id && p.playing) {
            if (p.paused) p.play(); else p.pause();
            return;
        }
        stopVoice();
        var url = audioCache.cached(id);
        if (url === "") {
            voiceLoadingId = id;
            audioCache.fetch(id);
            return;
        }
        playFile(id, url);
    }

    function playFile(id, url) {
        var p = audioLoader.item;
        voiceId = id;
        voicePosition = 0;
        voiceDuration = 0;
        p.source = url;
        p.play();
        voiceTimer.start();
    }

    function stopVoice() {
        if (canPlayAudio && audioLoader.item.playing)
            audioLoader.item.stop();
        voiceId = "";
        voiceLoadingId = "";
        voicePlaying = false;
        voiceTimer.stop();
    }

    Timer {
        id: voiceTimer
        interval: 200
        repeat: true
        onTriggered: {
            var p = audioLoader.item;
            if (!p) return;
            app.voicePlaying = p.playing && !p.paused;
            app.voicePosition = p.position;
            if (p.duration > 0) app.voiceDuration = p.duration;
            if (!p.playing && app.voiceId !== "" && p.status === 7 /* EndOfMedia */) {
                app.voicePosition = app.voiceDuration;
                app.voiceId = "";
                app.voicePlaying = false;
                stop();
            }
        }
    }

    Connections {
        target: audioCache
        onReady: if (messageId === app.voiceLoadingId) { app.voiceLoadingId = ""; app.playFile(messageId, url); }
        onFailed: if (messageId === app.voiceLoadingId) { app.voiceLoadingId = ""; app.statusMessage(reason); }
    }

    InfoBanner {
        id: toast
        timeout: 3500
    }
    onStatusMessage: {
        toast.text = text;
        toast.open();
    }

    // ---------------------------------------------------------------- boot
    Component.onCompleted: {
        if (config.configured) {
            moveServer();
            migrateLegacyLinked();
        }
        if (config.configured)
            start();
        else
            pageStack.push(Qt.resolvedUrl("WelcomePage.qml"));
    }
}
