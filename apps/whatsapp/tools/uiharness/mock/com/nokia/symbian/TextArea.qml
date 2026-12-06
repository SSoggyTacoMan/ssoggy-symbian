import QtQuick 2.15
Rectangle {
    id: f
    property alias text: edit.text
    property string placeholderText: ""
    property int inputMethodHints: 0
    property alias wrapMode: edit.wrapMode
    property bool errorHighlight: false
    property bool platformInverted: false
    implicitHeight: edit.contentHeight + 24
    height: implicitHeight; width: 300; radius: 4; color: "#EDEDED"; border.color: "#999"; clip: true
    TextEdit { id: edit; x: 12; y: 12; width: parent.width - 24; font.pixelSize: 20; color: "black"; wrapMode: TextEdit.Wrap }
    Text { x: 12; y: 12; visible: edit.text === ""; text: f.placeholderText; color: "#888"; font.pixelSize: 20 }
    function openSoftwareInputPanel() {} function closeSoftwareInputPanel() {}
}
