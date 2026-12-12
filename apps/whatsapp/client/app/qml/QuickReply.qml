import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/Util.js" as Util
import "js/Store.js" as Store

// Quick reply (W7), the nokia-whatsapp idea in Belle clothes: messages that popped up while the app was
// in the background are shown one by one when it comes back, with Reply, Open and Mark read, and
// "2 of 3" arrows between them. A reply goes through the window's outbox like any other message, so it
// shares the send budget, waits out a "slow down" and survives a lost connection.
Rectangle {
    id: sheet
    property variant items                // app.inbox (a ListModel): {msgId, chat, name, author, text, ts}
    property int at: 0
    property variant cur: items && at >= 0 && at < items.count ? items.get(at) : null
    property bool shown: false

    signal openChat(string chatId)

    anchors.fill: parent
    color: Qt.rgba(0, 0, 0, 0.6)
    visible: opacity > 0
    opacity: shown && items && items.count > 0 ? 1 : 0
    Behavior on opacity { enabled: !Store.liteMode();  NumberAnimation { duration: 160 } }
    z: 50

    function show() {
        if (!items || items.count === 0)
            return;
        at = Math.min(at, items.count - 1);
        replyField.text = "";
        shown = true;
    }

    function close() {
        replyField.closeSoftwareInputPanel();
        shown = false;
    }

    function move(step) {
        if (!items || items.count === 0)
            return;
        at = (at + step + items.count) % items.count;
        replyField.text = "";
    }

    // Everything from that chat is read now: those rows leave the list.
    function done(chatId) {
        app.markRead(chatId);
        if (items.count === 0)
            close();
        else
            at = Math.min(at, items.count - 1);
    }

    function reply() {
        var text = replyField.text;
        if (!cur || text.replace(/\s+/g, "") === "")
            return;
        var chatId = cur.chat;
        var cid = Util.clientId();
        app.outbox.add({ cid: cid, chat: chatId, text: text, replyTo: "", quoted: "",
                         ts: Math.round(new Date().getTime() / 1000) });
        replyField.text = "";
        app.statusMessage("Reply to " + cur.name + " queued");
        done(chatId);
    }

    MouseArea { anchors.fill: parent; onClicked: sheet.close() }  // tap outside: close, keep the list

    Rectangle {
        id: card
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: platformStyle.paddingLarge }
        height: inner.height + 2 * platformStyle.paddingLarge
        radius: 8
        color: "#1F2C33"
        MouseArea { anchors.fill: parent }  // taps on the card stay on the card

        Column {
            id: inner
            x: platformStyle.paddingLarge
            y: platformStyle.paddingLarge
            width: parent.width - 2 * platformStyle.paddingLarge
            spacing: platformStyle.paddingMedium

            Item {
                width: parent.width
                height: Math.max(title.height, nav.height)
                Text {
        textFormat: Text.PlainText   // remote string: never let rich text auto-detect
                    id: title
                    anchors { left: parent.left; right: nav.left; rightMargin: 8 }
                    text: sheet.cur ? sheet.cur.name : ""
                    elide: Text.ElideRight
                    color: "white"
                    font.family: platformStyle.fontFamilyRegular
                    font.pixelSize: platformStyle.fontSizeLarge
                    font.bold: true
                }
                Row {
                    id: nav
                    anchors.right: parent.right
                    visible: sheet.items && sheet.items.count > 1
                    spacing: 4
                    Item {
                        width: 40; height: 40
                        Text { anchors.centerIn: parent; text: "◀"; color: app.green; font.pixelSize: 20 }
                        MouseArea { anchors.fill: parent; onClicked: sheet.move(-1) }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: sheet.items ? Util.countLabel(sheet.at, sheet.items.count) : ""
                        color: platformStyle.colorNormalMid
                        font.family: platformStyle.fontFamilyRegular
                        font.pixelSize: platformStyle.fontSizeSmall
                    }
                    Item {
                        width: 40; height: 40
                        Text { anchors.centerIn: parent; text: "▶"; color: app.green; font.pixelSize: 20 }
                        MouseArea { anchors.fill: parent; onClicked: sheet.move(1) }
                    }
                }
            }
            Text {
                width: parent.width
                visible: text !== ""
                textFormat: Text.PlainText   // remote string: never auto-detect rich text
                text: sheet.cur && sheet.cur.author !== "" ? sheet.cur.author + " · " + Util.hhmm(sheet.cur.ts)
                      : (sheet.cur ? Util.hhmm(sheet.cur.ts) : "")
                color: platformStyle.colorNormalMid
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeSmall
            }
            Text {
                width: parent.width
                text: sheet.cur ? sheet.cur.text : ""
                wrapMode: Text.Wrap
                maximumLineCount: 6
                elide: Text.ElideRight
                textFormat: Text.PlainText
                color: "white"
                font.family: platformStyle.fontFamilyRegular
                font.pixelSize: platformStyle.fontSizeMedium
            }
            TextField {
                id: replyField
                objectName: "replyField"
                width: parent.width
                placeholderText: "Reply"
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: platformStyle.paddingMedium
                Button {
                    text: "Reply"
                    width: (inner.width - 2 * platformStyle.paddingMedium) / 3
                    enabled: replyField.text.replace(/\s+/g, "") !== "" && app.accountState === "ready"
                    onClicked: sheet.reply()
                }
                Button {
                    text: "Open"
                    width: (inner.width - 2 * platformStyle.paddingMedium) / 3
                    onClicked: {
                        var id = sheet.cur ? sheet.cur.chat : "";
                        sheet.close();
                        if (id !== "")
                            sheet.openChat(id);
                    }
                }
                Button {
                    text: "Mark read"
                    width: (inner.width - 2 * platformStyle.paddingMedium) / 3
                    onClicked: if (sheet.cur) sheet.done(sheet.cur.chat)
                }
            }
        }
    }
}
