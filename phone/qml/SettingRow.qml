// A row on the You tab: optional glyph, a label with an optional second line, and either a
// Switch (toggle: true) or a chevron. 56 px tall at least, the whole row is the target.
import QtQuick 1.1
import com.nokia.symbian 1.1
import "js/theme.js" as T

Item {
    id: sr
    property string icon: ""
    property string title: ""
    property string detail: ""
    property bool toggle: false
    property bool checked: false
    property bool chevron: !toggle
    property bool danger: false
    signal clicked
    signal toggled(bool on)

    width: parent ? parent.width : 360
    height: Math.max(T.touch, col.height + 20)

    Rectangle { anchors.fill: parent; color: mouse.pressed ? T.pressed : "transparent" }
    Image {
        id: glyph
        visible: sr.icon !== ""
        x: T.pad + 2; anchors.verticalCenter: parent.verticalCenter
        width: 22; height: 22
        sourceSize.width: 22; sourceSize.height: 22
        source: sr.icon
        smooth: true
    }
    Column {
        id: col
        anchors.left: parent.left; anchors.leftMargin: sr.icon !== "" ? T.pad + 38 : T.pad + 2
        anchors.right: sw.visible ? sw.left : (chev.visible ? chev.left : parent.right)
        anchors.rightMargin: T.pad
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Text {
            width: parent.width
            textFormat: Text.PlainText
            text: sr.title
            elide: Text.ElideRight
            color: sr.danger ? T.red : T.textBright
            font.pixelSize: T.fontNormal - 1
        }
        Text {
            visible: sr.detail !== ""
            width: parent.width
            textFormat: Text.PlainText
            text: sr.detail
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            color: T.text2
            font.pixelSize: T.fontTiny
        }
    }
    Switch {
        platformInverted: T.isLight
        id: sw
        visible: sr.toggle
        anchors.right: parent.right; anchors.rightMargin: T.pad
        anchors.verticalCenter: parent.verticalCenter
        checked: sr.checked
        onClicked: sr.toggled(checked)
    }
    Image {
        id: chev
        visible: sr.chevron && !sr.toggle
        anchors.right: parent.right; anchors.rightMargin: T.pad
        anchors.verticalCenter: parent.verticalCenter
        width: 20; height: 20
        sourceSize.width: 20; sourceSize.height: 20
        source: "images/chevron-next.png"
        smooth: true
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        anchors.rightMargin: sr.toggle ? sw.width + T.pad : 0
        onClicked: {
            if (sr.toggle) sr.toggled(!sr.checked);
            else sr.clicked();
        }
    }
}
