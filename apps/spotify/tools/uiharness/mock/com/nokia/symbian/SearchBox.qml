import QtQuick 2.15
// SearchBox: one text field with a clear button (Belle's search bar).
Rectangle {
    id: b
    property alias searchText: input.text
    property string placeHolderText: ""
    property bool platformInverted: false
    property bool backButton: false
    signal clearClicked
    signal backClicked
    height: 56; color: platformInverted ? "#E4E4E4" : "#1A1A1A"
    TextInput { id: input; anchors.left: parent.left; anchors.right: clear.left; anchors.margins: 12; anchors.verticalCenter: parent.verticalCenter; color: b.platformInverted ? "#121212" : "white"; font.pixelSize: 20
        Text { visible: input.text === ""; text: b.placeHolderText; color: "#888"; font.pixelSize: 20 } }
    Text { id: clear; anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: "✕"; color: "#aaa"; font.pixelSize: 20
        MouseArea { anchors.fill: parent; onClicked: { input.text = ""; b.clearClicked() } } }
}
