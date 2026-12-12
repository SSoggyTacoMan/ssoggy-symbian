import QtQuick 1.1
import "js/Store.js" as Store
import "js/Util.js" as Util
import "js/OutboxLive.js" as OutboxLive

// Everything the phone sends (text, voice notes, photos) goes through this one queue, owned by the
// window rather than by a chat page. It is saved on the phone, so a message typed and sent survives
// leaving the chat, a lost connection, WhatsApp reconnecting and even closing the app. One send at a
// time, paced to the relay's limits; a refusal that "wait" fixes is retried, never dropped.
Item {
    id: box

    // [{cid, chat, text, replyTo, quoted, kind ("" | "voice" | "photo"), path, ts, tries}]
    property variant items: []
    property string inflight: ""          // client_id of the send in flight, "" when idle
    property int backoff: 0               // ms before the next try after a network error
    property string why: ""               // "", "slow", "cooldown", "paused", "offline", "unlinked": what holds the queue
    property int retryIn: 0               // seconds until the next try, for the "sending in" banner
    property variant nextAt: 0   // ms; variant, qreal is float32 on ARM
    property variant lastProgressAt: 0   // ms
    property string storeKey: ""
    property int serial: 0                // tells a late answer from the current try's
    property int maxTries: 6              // server errors (5xx) only; waiting and offline never give up

    signal failed(string chat, string cid, string reason)

    function now() { return new Date().getTime(); }

    // ---------------------------------------------------------------- queue
    function open(key) {
        storeKey = key;
        items = Store.getJson(key, []);
        inflight = "";
        backoff = 0;
        why = "";
        schedule(500);
    }

    function close() {
        storeKey = "";
        items = [];
        inflight = "";
        why = "";
        pumpTimer.stop();
    }

    function clear() {
        if (storeKey !== "")
            Store.set(storeKey, "");
        items = [];
        inflight = "";
        why = "";
    }

    function save() {
        if (storeKey !== "")
            Store.setJson(storeKey, items);
    }

    function add(item) {
        item.tries = 0;
        item.number = app.numberTag;  // the relay refuses it if another number is linked by then
        if (!item.kind) item.kind = "";
        items = items.concat([item]);  // variant arrays are copies: reassign
        save();
        schedule(0);
    }

    function indexOf(cid) {
        var list = items;
        for (var i = 0; i < list.length; i++)
            if (list[i].cid === cid)
                return i;
        return -1;
    }

    function has(cid) {
        return indexOf(cid) >= 0;
    }

    function drop(cid) {
        var list = items, out = [];
        for (var i = 0; i < list.length; i++)
            if (list[i].cid !== cid)
                out.push(list[i]);
        items = out;
        save();
    }

    // Queued messages of one chat, oldest first: a chat page shows them as pending bubbles.
    function forChat(chat) {
        var list = items, out = [];
        for (var i = 0; i < list.length; i++)
            if (list[i].chat === chat)
                out.push(list[i]);
        return out;
    }

    function countFor(chat) {
        return forChat(chat).length;
    }

    // ---------------------------------------------------------------- pump
    function schedule(ms) {
        nextAt = now() + Math.max(0, ms);
        retryIn = ms >= 1000 ? Math.ceil(ms / 1000) : 0;
        pumpTimer.interval = Math.max(50, ms);
        pumpTimer.restart();
        ticker.running = ms >= 1000;
    }

    function pump() {
        if (inflight !== "" || items.length === 0 || storeKey === "") {
            if (items.length === 0) why = "";
            return;
        }
        if (!config.configured)
            return;
        var wait = app.sendWaitMs();
        if (wait > 0) {
            schedule(wait);
            return;
        }
        var it = items[0];
        inflight = it.cid;
        lastProgressAt = now();
        app.lastSendAt = now();
        watchdog.restart();
        if (it.kind === "voice" || it.kind === "photo") {
            var whyNot = uploader.send(it.kind, it.path, it.chat, it.cid, it.text || "", it.number || "");
            if (whyNot !== "")
                finish(it.cid, -1, { error: whyNot });
            return;
        }
        var body = { chat: it.chat, text: it.text, client_id: it.cid };
        if (it.replyTo)
            body.reply_to = it.replyTo;
        if (it.number)
            body.number = it.number;
        var cid = it.cid, mine = ++serial;
        OutboxLive.set(app.request("POST", "/messages", body, function (status, data) {
            if (box.inflight === cid && box.serial === mine)
                box.finish(cid, status, data);
        }));
    }

    function bumpTries(cid) {
        var list = items, n = 0;
        for (var i = 0; i < list.length; i++) {
            if (list[i].cid === cid) {
                list[i].tries = (list[i].tries || 0) + 1;
                n = list[i].tries;
            }
        }
        items = list;
        save();
        return n;
    }

    function finish(cid, status, data) {
        watchdog.stop();
        inflight = "";
        var i = indexOf(cid);
        if (i < 0) {  // cleared meanwhile (unlink)
            schedule(0);
            return;
        }
        var it = items[i];
        if ((status === 200 || status === 202) && data && data.id) {
            drop(cid);
            backoff = 0;
            why = "";
            if (it.path)
                data.localPath = it.path;  // our own photo stays on screen without a reload flash
            app.messageEvent(data);
            schedule(0);
            return;
        }
        if (status === 429) {
            var seconds = (data && data.retry_after) || 5;
            app.blockSends(seconds);
            why = data && (data.reason === "cooldown" || data.reason === "paused") ? data.reason : "slow";
            schedule(seconds * 1000 + 300);  // a little past the wait: coming back early is a strike
            return;
        }
        if (status === 409 && data && data.error === "account not linked") {
            // WhatsApp is reconnecting on the server: hold the queue, don't fail the message
            why = "unlinked";
            backoff = Math.min(Math.max(backoff * 2, 4000), 30000);
            schedule(backoff);
            return;
        }
        if (status === 0 || status === 408 || status >= 500) {
            if (status >= 500 && bumpTries(cid) >= maxTries) {
                giveUp(it, Util.friendlyError(status, data));
                return;
            }
            why = status === 0 ? "offline" : "slow";
            backoff = Math.min(Math.max(backoff * 2, 3000), 60000);
            schedule(backoff);
            return;
        }
        giveUp(it, Util.friendlyError(status, data));  // 400/403/404/413/415: trying again won't help
    }

    function giveUp(it, reason) {
        drop(it.cid);
        why = "";
        failed(it.chat, it.cid, reason);
        app.statusMessage("Not sent: " + reason);
        schedule(0);
    }

    // When the connection comes back, don't sit out the rest of a long backoff.
    function nudge() {
        if (inflight === "" && items.length > 0 && (why === "offline" || why === "unlinked")) {
            backoff = 0;
            schedule(app.sendWaitMs());
        }
    }

    Timer {
        id: pumpTimer
        onTriggered: box.pump()
    }

    Timer {  // drives the "sending in N s" countdown
        id: ticker
        interval: 1000
        repeat: true
        onTriggered: {
            box.retryIn = Math.max(0, Math.ceil((box.nextAt - box.now()) / 1000));
            if (box.retryIn <= 0)
                stop();
        }
    }

    Timer {  // a request that stops making progress (request() itself times out at 15 s,
        // this also covers the C++ uploader, which has its own abort): give up and try again
        id: watchdog
        interval: 5000
        repeat: true
        onTriggered: {
            if (box.inflight === "") {
                stop();
                return;
            }
            var it = box.items[box.indexOf(box.inflight)];
            var media = it && (it.kind === "voice" || it.kind === "photo");
            var quiet = box.now() - box.lastProgressAt;
            if (quiet < (media ? 90000 : 20000))
                return;
            var cid = box.inflight;
            if (media)
                uploader.abort(cid);  // its finished() comes back with status 0
            else {
                box.serial++;  // its answer, if one still comes, is no longer ours
                OutboxLive.abort();
                box.finish(cid, 0, null);  // same client_id next time: the relay won't send it twice
            }  // same client_id next time: the relay won't send it twice
        }
    }

    Connections {
        target: uploader
        onProgress: if (clientId === box.inflight) box.lastProgressAt = box.now()
        onFinished: {
            if (clientId !== box.inflight)
                return;
            var data = null;
            try { data = JSON.parse(body); } catch (e) { data = null; }
            box.finish(clientId, status, data);
        }
    }

    Connections {
        target: app
        onOnlineChanged: if (app.online) box.nudge()
        onAccountStateChanged: if (app.accountState === "ready") box.nudge()
    }
}
