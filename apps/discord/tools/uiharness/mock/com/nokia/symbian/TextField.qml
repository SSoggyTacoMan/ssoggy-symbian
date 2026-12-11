import QtQuick 2.15
Rectangle {
    id: f
    property alias text: input.text
    property alias cursorPosition: input.cursorPosition
    property string placeholderText: ""
    property int inputMethodHints: 0
    property alias echoMode: input.echoMode
    property bool errorHighlight: false
    property alias readOnly: input.readOnly
    property alias maximumLength: input.maximumLength
    property bool platformInverted: false
    property alias font: input.font
    height: 50; width: 300; radius: 4; color: "#EDEDED"; border.color: input.activeFocus ? "#3B78C4" : "#999"
    TextInput { id: input; anchors.fill: parent; anchors.margins: 12; font.pixelSize: 20; color: "black"; clip: true; verticalAlignment: TextInput.AlignVCenter }
    Text { anchors.fill: input; visible: input.text === ""; text: f.placeholderText; color: "#888"; font.pixelSize: input.font.pixelSize; verticalAlignment: Text.AlignVCenter }
    function copy() { input.copy() } function paste() { input.paste() } function selectAll() { input.selectAll() }
    function openSoftwareInputPanel() {} function closeSoftwareInputPanel() {}
}
