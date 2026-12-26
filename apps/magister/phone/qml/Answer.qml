import QtQuick 1.1

// The outcome of a sum: words, and the number they are about.
Box {
    id: answer
    property string text: ""
    property string number: ""
    property string tone: ""        // "ok", "good", "bad" or "pending"
    width: parent ? parent.width : 300
    height: 46
    radius: 9
    color: tone === "bad" ? ui.badFill : (tone === "good" ? ui.goodFill : (tone === "ok" ? ui.accentFill : ui.raised))
    Par {
        x: 12
        width: parent.width - 24 - value.width - 8
        anchors.verticalCenter: parent.verticalCenter
        lines: 2
        text: answer.text
        color: answer.tone === "bad" ? ui.bad : (answer.tone === "good" ? ui.good : ui.text)
        font.pixelSize: ui.small
    }
    Txt {
        id: value
        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
        text: answer.number
        elide: Text.ElideNone
        color: ui.accent
        font.pixelSize: ui.large
        font.bold: true
    }
}
