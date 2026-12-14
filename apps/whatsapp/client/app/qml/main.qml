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
    property variant lastSendAt: 0   // ms; variant, qreal is float32 on ARM
    property int sendSpacingMs: 3200
    property variant sendBlockedUntil: 0   // ms; variant, qreal is float32 on ARM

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
            if (data && data.reason === "paused")
                return what + ": sending is paused on the server for now.";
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
    property string downloadId: ""        // the video or document coming down now (W5)
    property real downloadFraction: 0
    property string saveId: ""            // the photo being saved to the phone (W7)
    property bool voicePlaying: false
    property int voicePosition: 0
    property int voiceDuration: 0

    signal messageEvent(variant m)
    signal ackEvent(variant a)
    signal deleteEvent(variant d)
    signal statusMessage(string text)
    signal chatsUpdated               // anything in the chat list changed (filtered views rebuild)
    signal localArchiveChanged        // local-archive membership changed (ArchivedPage refills)
    signal chatsLoaded                // /chats was applied: the lists are as new as the relay's answer
    property int chatsRev: 0          // counts list changes, so an older answer can tell it was overtaken
    onChatsUpdated: chatsRev++
    signal typingEvent(variant t)     // {chat, state: typing|recording|"", who}

    // phone-only preferences (Store.js), read once and kept here so pages can bind to them
    property bool sendTypingPref: Store.flag("typing", true)
    property bool enterSendsPref: Store.flag("enterSends", false)
    property bool voicePreviewPref: Store.flag("voicePreview", false)   // play a voice note back before it goes (W7)
    property bool unreadFirstPref: Store.flag("chatsUnreadFirst", false) // list unread chats on top
    // W7 notifications: quiet hours (no tone or vibration from quietFrom up to quietTo, -1 = off) and
    // reminders about unread messages every remindEvery minutes, at most 3 times (0 = off, plan D7).
    property int quietFrom: Store.num("quietFrom", -1)
    property int quietTo: Store.num("quietTo", -1)
    property int remindEvery: Store.num("remindEvery", 0)
    // W8 text size: extra pixels for bubble and chat-list text (0 normal, 2 large, 4 larger)
    property int textBoost: Store.num("textSize", 0)
    property variant firstNotifyAt: 0   // ms
    property int remindersSent: 0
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
    ListModel { id: localArchivedModel }  // archived on this phone only, kept out of the main list
    property alias localArchived: localArchivedModel

    // What the phone still has to send, across all chats; kept on the phone (Outbox.qml).
    Outbox { id: outboxQueue }
    property alias outbox: outboxQueue

    // ---------------------------------------------------------------- network
    Component { id: timerComponent; Timer { repeat: false } }

    // cb(status, json). status 0 = network error / timeout. Returns the xhr.
    // timeoutMs 0 = no client-side timeout (the long-poll has its own watchdog).
    function request(method, path, body, cb, base, timeoutMs) {
        var xhr = new XMLHttpRequest();
        var epoch = linkEpoch;
        var finished = false;
        var timer = null;
        if (timeoutMs !== 0) {
            timer = timerComponent.createObject(app, { interval: timeoutMs || 15000 });
            timer.triggered.connect(function () {
                if (finished)
                    return;
                finished = true;
                xhr.abort();
                Pending.release(xhr);
                if (cb)
                    cb(0, null);  // the same answer a dead connection gives
                timer.destroy();
            });
            timer.start();
        }
        xhr.onreadystatechange = function () {
            if (xhr.readyState !== XMLHttpRequest.DONE || finished)
                return;
            finished = true;
            if (timer) {
                timer.stop();
                timer.destroy();
            }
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

    // For ExpiredNote.qml: the text to show for a picture that would not load, "" when it isn't expired.
    function whyNoPicture(msgId, w, cb) {
        request("GET", "/media/" + encodeURIComponent(msgId) + "?w=" + w, null, function (status, data) {
            cb(status === 410 ? Util.friendlyError(status, data) : "");
        });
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
        localArchivedModel.clear();
        for (var i = 0; i < cached.length; i++)
            upsertChat(cached[i]);
        numberTag = Store.get(numberKey(), "");  // known while offline too
        outboxQueue.open("outbox:" + config.relayUrl + "#" + config.accountTag);
        gated = !everLinked();
        pageStack.clear();
        pageStack.push(Qt.resolvedUrl(gated ? "LinkPage.qml" : "ChatListPage.qml"));
        checkHealth();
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
        dropInbox();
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

    // The relay's protocol level (plain http + level 2: requests are signed, the key stays on the phone)
    // and its clock (signed requests carry the relay's time, whatever this phone's clock says).
    // The time counts only with time_sig, the relay's proof over our nonce (Config::acceptRelayTime).
    function checkHealth(done) {
        request("GET", "/health?n=" + config.healthNonce(), null, function (status, data) {
            if (status === 200 && data && data.ok) {
                config.setRelayProto(data.proto || 1);
                if (data.time)
                    config.acceptRelayTime(data.time, data.time_sig || "");
            }
            if (done) done(status, data);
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
        var epoch = linkEpoch;
        request("GET", "/chats", null, function (status, data) {
            // Asked before an unlink or an account switch: those chats must not come back.
            if (status === 200 && data && epoch === linkEpoch) {
                chatModel.clear();
                archivedModel.clear();
                localArchivedModel.clear();
                var all = data.chats.concat(data.archived || []);  // an older relay sends no "archived"
                for (var i = 0; i < all.length; i++)
                    upsertChat(all[i]);
                saveChats();
                chatsUpdated();
                chatsLoaded();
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
        keep(localArchivedModel, 40, false);  // placed back by isLocalArchived on load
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
        moveOutbox("outbox:" + from + tag, "outbox:" + config.relayUrl + "#" + config.accountTag);
        config.moveDone();
    }

    // Unsent messages are joined, not replaced: typing the old name in again later leaves a queue
    // under both. Safe to repeat after a move cut short.
    function moveOutbox(from, to) {
        var queue = Store.getJson(to, []), moving = Store.getJson(from, []), have = {}, i;
        for (i = 0; i < queue.length; i++)
            have[queue[i].cid] = true;
        for (i = 0; i < moving.length; i++)
            if (!have[moving[i].cid])
                queue.push(moving[i]);
        if (queue.length > 0)
            Store.setJson(to, queue);
        Store.set(from, "");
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
        dropInbox();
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

    // The list holding this chat (main, archived in WhatsApp, or archived on this phone), or null.
    function modelOf(id) {
        return indexIn(chatModel, id) >= 0 ? chatModel
             : indexIn(archivedModel, id) >= 0 ? archivedModel
             : indexIn(localArchivedModel, id) >= 0 ? localArchivedModel : null;
    }

    // Archive a chat on this phone only: it leaves the main list, nothing is sent anywhere,
    // and unarchiving brings the row back where recency puts it.
    function isLocalArchived(id) { return Store.archivedIds().indexOf(id) >= 0; }

    function setLocalArchived(id, on) {
        Store.setArchivedIds(Util.toggleInList(Store.archivedIds(), id, on));
        moveLocalArchived(id);
        localArchiveChanged();
    }

    function moveLocalArchived(id) {
        var source = modelOf(id);
        if (!source)
            return;
        var inLocal = source === localArchivedModel;
        if (inLocal === isLocalArchived(id))
            return;
        // copy the fields before remove(): the map get() hands back does not survive it,
        // and insert() needs a fresh object anyway
        var old = source.get(indexIn(source, id));
        var row = { chatId: old.chatId, name: old.name, initials: old.initials, group: old.group,
                    snippet: old.snippet, snippetMe: old.snippetMe, snippetType: old.snippetType,
                    ts: old.ts, unread: old.unread, muted: old.muted, typing: old.typing, typingUntil: old.typingUntil };
        source.remove(indexIn(source, id));
        var target = inLocal ? chatModel : localArchivedModel;
        var pos = 0;
        while (pos < target.count && target.get(pos).ts > row.ts)
            pos++;
        target.insert(pos, row);
        chatsUpdated();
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
        var target = c.archived ? archivedModel : isLocalArchived(c.id) ? localArchivedModel : chatModel;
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

    // Moves a listed chat to the main or archived list; unlisted chats have no row to move.
    function setArchived(id, archived) {
        var source = modelOf(id);
        var target = archived ? archivedModel : chatModel;
        if (!source || source === target)
            return false;
        var old = source.get(indexIn(source, id));
        var row = { chatId: old.chatId, name: old.name, initials: old.initials, group: old.group,
                    snippet: old.snippet, snippetMe: old.snippetMe, snippetType: old.snippetType, ts: old.ts,
                    unread: old.unread, muted: old.muted, typing: old.typing, typingUntil: old.typingUntil };
        source.remove(indexIn(source, id));
        var pos = 0;
        while (pos < target.count && target.get(pos).ts > row.ts)
            pos++;
        target.insert(pos, row);
        chatsUpdated();
        return true;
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
        dropFromInbox(id);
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
        if (name === "voicePreview") voicePreviewPref = on;
        if (name === "chatsUnreadFirst") unreadFirstPref = on;
    }

    function setNumPref(name, value) {
        Store.setNum(name, value);
        if (name === "quietFrom") quietFrom = value;
        if (name === "quietTo") quietTo = value;
        if (name === "remindEvery") remindEvery = value;
        if (name === "textSize") textBoost = value;
    }

    function quietNow() {
        return Util.inQuietHours(new Date().getHours(), quietFrom, quietTo);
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
        // timeoutMs 0: the long-poll may legitimately hang ~25 s; the watchdog below cuts it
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
        }, null, 0));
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
            if (d.unread === 0)
                dropFromInbox(d.id);  // read on the main phone: nothing to quick-reply to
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

    function notifyText(m) {
        return m.type === "text" || m.type === "other" ? m.body
             : (m.type === "image" ? (m.body !== "" ? "Photo: " + m.body : "Photo")
             : (m.type === "audio" ? "Voice message" : "Sticker"));
    }

    function maybeNotify(m) {
        var c = chatById(m.chat);
        if (c && c.muted)
            return;
        // Archived — in WhatsApp (m.archived, from the relay) or on this phone — stays silent.
        if ((m.archived || isLocalArchived(m.chat)) && !notifyArchived(m))
            return;
        if (platform.active && openChat === m.chat)
            return;
        if (!platform.active && !config.notifications)
            return;
        if (!platform.active)
            addToInbox(m);  // shown in the quick-reply popup when the app comes back
        var now = new Date().getTime();
        if (now - lastNotify < 3000)
            return;  // a burst of messages gives one popup, not ten
        lastNotify = now;
        var title = chatName(m.chat) || "New message";
        if (m.author)
            title = m.author + " @ " + title;
        platform.notify(title, notifyText(m));
        alert();
    }

    // Tone and vibration for a popup, per Settings; quiet hours keep the popup but silence both.
    function alert() {
        if (quietNow())
            return;
        if (config.tone)
            platform.playTone();
        if (config.vibrate)
            platform.vibrate(250);
    }

    // Whether a new message in an archived chat gets a popup. Archived chats are the ones put out of
    // sight, so they stay silent, as in WhatsApp — except an @mention, which still interrupts.
    // `m` is the message: m.chat, m.author, m.body, m.mentions_me (set by the relay).
    function notifyArchived(m) {
        return !!m.mentions_me;
    }

    // ---------------------------------------------------------------- quick reply and reminders (W7)
    ListModel { id: inboxModel }
    property alias inbox: inboxModel

    function addToInbox(m) {
        for (var i = 0; i < inboxModel.count; i++)
            if (inboxModel.get(i).msgId === m.id)
                return;
        if (inboxModel.count === 0) {
            firstNotifyAt = new Date().getTime();
            remindersSent = 0;
        }
        inboxModel.append({ msgId: m.id, chat: m.chat, name: chatName(m.chat) || "New message",
                            author: m.author || "", text: notifyText(m), ts: m.ts });
        while (inboxModel.count > 20)
            inboxModel.remove(0);
    }

    function dropFromInbox(chatId) {
        for (var i = inboxModel.count - 1; i >= 0; i--)
            if (inboxModel.get(i).chat === chatId)
                inboxModel.remove(i);
        if (inboxModel.count === 0)
            firstNotifyAt = 0;
    }

    // The chats these came from are gone (not linked, or another account): no quick reply or
    // reminder may point at them.
    function dropInbox() {
        quickReply.close();
        inboxModel.clear();
        firstNotifyAt = 0;
    }

    Timer {  // reminders about unread messages while in the background (off unless set in Settings)
        interval: 30000
        repeat: true
        running: app.remindEvery > 0 && inboxModel.count > 0 && !platform.active
        onTriggered: {
            if (!Util.reminderDue(new Date().getTime(), app.firstNotifyAt, app.remindersSent, app.remindEvery, 3))
                return;
            app.remindersSent++;
            var n = inboxModel.count;
            platform.notify(n === 1 ? "1 unread message" : n + " unread messages", inboxModel.get(n - 1).name);
            app.alert();
        }
    }

    QuickReply {
        id: quickReply
        objectName: "quickReply"
        items: inboxModel
        onOpenChat: {
            app.dropFromInbox(chatId);
            app.openChatFromAnywhere(chatId);
        }
    }

    function openChatFromAnywhere(chatId) {
        if (!chatById(chatId))
            return;
        while (pageStack.depth > 1)
            pageStack.pop(null, true);
        var list = pageStack.currentPage;
        if (list && list.objectName === "chatListPage")
            list.openChat(chatId, null);
    }

    Connections {
        target: platform
        onActiveChanged: {
            if (platform.active) {
                app.reconnect();
                if (app.openChat !== "") app.markRead(app.openChat);
                if (inboxModel.count > 0)
                    quickReply.show();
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
        if (id === "preview")
            return;  // the composer's own recording: ChatPage.playPreview plays it from the file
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

    // Videos and documents: saved to the memory card by `downloads`, then opened in the phone's own player
    // or viewer. One at a time; tapping the same card again while it loads cancels it.
    function openMedia(id, kind, name) {
        var have = downloads.saved(id);
        if (have !== "") {
            if (!downloads.open(have))
                statusMessage("No app on this phone opens that file");
            return;
        }
        if (downloadId === id) {
            downloads.cancel(id);
            return;
        }
        if (downloadId !== "")
            downloads.cancel(downloadId);
        downloadId = id;
        downloadFraction = 0;
        downloads.fetch(id, kind, name);
    }

    // A received photo, full size (1280 px, without EXIF), into E:\Images\Symchat where the Gallery finds it.
    function saveImage(id) {
        if (saveId !== "")
            return;
        saveId = id;
        downloads.fetch(id, "image", "");
    }

    Connections {
        target: downloads
        onProgress: if (messageId === app.downloadId) app.downloadFraction = fraction
        onReady: {
            if (messageId === app.saveId) {
                app.saveId = "";
                app.statusMessage("Saved in " + downloads.folder("image").replace(/\//g, "\\"));
                return;
            }
            if (messageId !== app.downloadId)
                return;
            app.downloadId = "";
            if (!downloads.canOpen(url))
                app.statusMessage("Saved in " + downloads.folder("file").replace(/\//g, "\\")
                                  + ". Not opened here: files of this kind can install software.");
            else if (!downloads.open(url))
                app.statusMessage("Saved. No app on this phone opens that file.");
        }
        onFailed: {
            if (messageId === app.saveId) {
                app.saveId = "";
                if (reason !== "")
                    app.statusMessage("Not saved: " + reason);
                return;
            }
            if (messageId !== app.downloadId)
                return;
            app.downloadId = "";
            if (reason !== "")
                app.statusMessage(reason);
        }
    }

    Connections {
        target: audioCache
        onReady: if (messageId === app.voiceLoadingId) { app.voiceLoadingId = ""; app.playFile(messageId, url); }
        onFailed: if (messageId === app.voiceLoadingId) { app.voiceLoadingId = ""; app.statusMessage(reason); }
    }

    // The relay showed a certificate this phone has not pinned: ask (new), or warn (changed).
    Connections {
        target: config
        onCertificateEvent: {
            if (config.certProblem === "new")
                trustDialog.open();
            else if (config.certProblem === "changed")
                changedDialog.open();
        }
    }

    QueryDialog {
        id: trustDialog
        titleText: "Trust this server?"
        message: "First connection to " + config.address + ". Its certificate's SHA-256 fingerprint is:\n\n"
                 + config.seenCertText + "\n\nIf the server's owner can read you the same, tap Trust. "
                 + "This phone will then accept only this certificate."
        acceptButtonText: "Trust"
        rejectButtonText: "Not now"
        onAccepted: {
            config.trustSeen();
            if (config.configured)
                app.start();
        }
    }

    QueryDialog {
        id: changedDialog
        titleText: "Server certificate changed"
        message: "The server presented a different certificate from the one this phone trusts. "
                 + "Nothing was sent to it. If its owner did not change it, someone may be listening in.\n\nNew fingerprint:\n"
                 + config.seenCertText + "\n\nTo trust the new one, use Settings > Certificate > Forget."
        acceptButtonText: "OK"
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
