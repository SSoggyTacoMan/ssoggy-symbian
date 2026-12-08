// The message box: [+] rounded field [send]; the field grows to four lines. Slack's shape on Belle: a pill-shaped field on
// the dark bar, a green round send button that lights up when there is something to send.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T
import "js/util.js" as U
import "js/emojis.js" as E

Rectangle {
    id: bar
    property alias field: input
    property alias text: input.text
    property string placeholder: ""
    property bool canAttach: true
    property bool canSend: U.trim(input.text) !== ""
    property bool busy: false
    property string sendLabel: ""          // "Save" while editing: a word, not the arrow
    property variant client                // for @ # : suggestions; none without it
    property variant suggestions: []
    property int tokStart: -1
    default property alias above: extra.children
    signal send
    signal attach
    signal edited

    width: parent ? parent.width : 360
    height: extra.height + strip.height + row.height + 14
    color: T.bg

    Rectangle { width: parent.width; height: 1; color: T.line }

    Column {
        id: extra
        x: T.pad; y: 6
        width: parent.width - 2 * T.pad
    }

    // "@ai" -> people, "#gen" -> channels, ":thu" -> emoji: the word being typed, if it
    // starts with one of those at a word start (so "a@b.c" and "12:30" never match).
    function token() {
        var t = input.text, c = input.cursorPosition, i = c - 1;
        for (; i >= 0; i--) {
            var ch = t.charAt(i);
            if (ch === "@" || ch === "#" || ch === ":") break;
            if (ch === " " || ch === "\n" || ch === "\t") return null;
        }
        if (i < 0) return null;
        if (i > 0 && " \n\t(".indexOf(t.charAt(i - 1)) < 0) return null;
        return { kind: t.charAt(i), start: i, q: t.substring(i + 1, c) };
    }
    function suggest() {
        var tok = client ? token() : null, out = [], k;
        if (tok && tok.kind === "@") {
            var ppl = U.rank(client.people(), tok.q);
            for (k = 0; k < ppl.length && k < 8; k++)
                out.push({ kind: "@", id: ppl[k].id, label: ppl[k].name, insert: "@" + ppl[k].name + " " });
        } else if (tok && tok.kind === "#") {
            var chs = U.rank(client.channelsForMention(), tok.q);
            for (k = 0; k < chs.length && k < 8; k++)
                out.push({ kind: "#", id: chs[k].id, label: chs[k].name, insert: "#" + chs[k].name + " " });
        } else if (tok && tok.kind === ":" && tok.q.length >= 2) {
            var em = E.match(tok.q, client.topEmoji, 8);
            for (k = 0; k < em.length; k++)
                out.push({ kind: ":", id: em[k], label: ":" + em[k] + ":", insert: ":" + em[k] + ": " });
        }
        tokStart = tok ? tok.start : -1;
        suggestions = out;
    }
    function complete(i) {
        var s = suggestions[i], t = input.text, c = input.cursorPosition;
        if (!s || tokStart < 0) return;
        var before = t.substring(0, tokStart);
        input.text = before + s.insert + t.substring(c);
        input.cursorPosition = before.length + s.insert.length;
        suggestions = [];
    }

    // The suggestion strip: one row of chips, scrolled sideways. Not a list delegate, so
    // clip is fine here.
    Flickable {
        id: strip
        y: extra.height + 6
        width: parent.width
        height: bar.suggestions.length > 0 ? 50 : 0
        visible: height > 0
        contentWidth: chips.width + 2 * T.pad
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        clip: true
        Row {
            id: chips
            x: T.pad
            y: 4
            spacing: 6
            Repeater {
                model: bar.suggestions
                Rectangle {
                    height: 42
                    width: chipRow.width + 24
                    radius: 21
                    smooth: true
                    color: chipMouse.pressed ? T.pressed : T.raised
                    border.width: 1
                    border.color: T.lineStrong
                    Row {
                        id: chipRow
                        x: 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 6
                        Avatar {
                            visible: modelData.kind === "@"
                            size: 26
                            uid: modelData.id
                            name: modelData.label
                            corners: "raised"
                            source: modelData.kind === "@" && bar.client ? bar.client.userAvatar(modelData.id, 26) : ""
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Image {
                            visible: modelData.kind === ":"
                            width: 24; height: 24
                            sourceSize.width: 24; sourceSize.height: 24
                            source: modelData.kind === ":" && bar.client ? bar.client.emojiUrl(modelData.id, 24) : ""
                            asynchronous: true
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            visible: modelData.kind === "#"
                            textFormat: Text.PlainText
                            text: "#"
                            color: T.text2
                            font.pixelSize: T.fontSmall + 2
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            textFormat: Text.PlainText
                            text: modelData.kind === ":" ? modelData.id : modelData.label
                            color: T.textBright
                            font.pixelSize: T.fontSmall
                            font.bold: modelData.kind === "@"
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                    MouseArea { id: chipMouse; anchors.fill: parent; onClicked: bar.complete(index) }
                }
            }
        }
    }

    Item {
        id: row
        y: extra.height + strip.height + 8
        width: parent.width
        height: Math.max(48, box.height + 2)

        Rectangle {
            id: attachBtn
            visible: bar.canAttach
            x: 8
            anchors.bottom: parent.bottom; anchors.bottomMargin: 4
            width: 40; height: 40; radius: 20
            smooth: true
            color: attachMouse.pressed ? T.pressed : T.elevated
            Image { anchors.centerIn: parent; width: 24; height: 24; sourceSize.width: 24; sourceSize.height: 24
                    source: "images/plus.png"; smooth: true }
            MouseArea { id: attachMouse; anchors.fill: parent; anchors.margins: -4; onClicked: bar.attach() }
        }

        // One line of the field's font, to cap the field at four lines.
        Text { id: metric; visible: false; text: "Ag"; font.pixelSize: input.font.pixelSize }

        Rectangle {
            id: box
            anchors.left: bar.canAttach ? attachBtn.right : parent.left
            anchors.leftMargin: bar.canAttach ? 8 : T.pad
            anchors.right: sendBtn.left; anchors.rightMargin: 8
            anchors.bottom: parent.bottom; anchors.bottomMargin: 1
            // A pill for one line; grows upward to four lines, then the text scrolls.
            height: Math.max(46, flick.height + 22)
            radius: 23
            smooth: true
            color: T.container
            border.width: 1
            border.color: input.activeFocus ? T.focusLine : T.lineStrong

            Flickable {
                id: flick
                anchors.left: parent.left; anchors.leftMargin: 18
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                height: Math.min(Math.max(input.paintedHeight, metric.paintedHeight), 4 * metric.paintedHeight)
                contentWidth: width
                contentHeight: input.paintedHeight
                flickableDirection: Flickable.VerticalFlick
                interactive: contentHeight > height
                clip: true

                // Keep the cursor's line in view as the text scrolls inside the box.
                function ensureVisible(r) {
                    if (contentY >= r.y) contentY = r.y;
                    else if (contentY + height <= r.y + r.height) contentY = r.y + r.height - height;
                }

                // A bare TextEdit, not TextArea: the platform frame would sit inside the
                // pill. Return is a new line; the send button sends.
                TextEdit {
                    id: input
                    width: flick.width
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    color: T.textBright
                    selectionColor: T.blue
                    selectedTextColor: "white"
                    font.pixelSize: T.fontSmall + 1
                    onTextChanged: { bar.edited(); bar.suggest(); }
                    onCursorPositionChanged: bar.suggest()
                    onCursorRectangleChanged: flick.ensureVisible(cursorRectangle)
                }
            }
            Text {
                anchors.left: flick.left; anchors.right: flick.right
                anchors.verticalCenter: parent.verticalCenter
                visible: input.text === ""
                textFormat: Text.PlainText
                text: bar.placeholder
                elide: Text.ElideRight
                color: T.text3
                font.pixelSize: T.fontSmall + 1
            }
            MouseArea {
                // Extra press area round the text (the pill is taller than one line).
                anchors.fill: parent
                z: -1
                onClicked: { input.forceActiveFocus(); input.openSoftwareInputPanel(); }
            }
        }

        Rectangle {
            id: sendBtn
            anchors.right: parent.right; anchors.rightMargin: 8
            anchors.bottom: parent.bottom; anchors.bottomMargin: 4
            width: bar.sendLabel !== "" ? saveText.paintedWidth + 28 : 40
            height: 40; radius: 20
            smooth: true
            color: !bar.canSend || bar.busy ? T.elevated : (sendMouse.pressed ? T.greenDeep : T.green)
            Image {
                visible: bar.sendLabel === ""
                anchors.centerIn: parent
                width: 22; height: 22; sourceSize.width: 22; sourceSize.height: 22
                source: bar.canSend ? "images/send.png" : "images/send-off.png"
                smooth: true
            }
            Text {
                id: saveText
                visible: bar.sendLabel !== ""
                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: bar.sendLabel
                color: bar.canSend ? "white" : T.text3
                font.pixelSize: T.fontSmall
                font.bold: true
            }
            MouseArea { id: sendMouse; anchors.fill: parent; anchors.margins: -4
                        enabled: bar.canSend && !bar.busy; onClicked: bar.send() }
        }
    }
}
