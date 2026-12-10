import QtQuick 2.15
Text {
    property string mode: "normal"
    property string role: "Title"
    property bool platformInverted: false
    color: role === "SubTitle" ? "#A0A0A0" : (role === "Heading" ? "#8FC1FF" : "white")
    font.pixelSize: role === "Title" ? 22 : (role === "Heading" ? 18 : 18)
    font.bold: role === "Heading"
    elide: Text.ElideRight
    verticalAlignment: Text.AlignVCenter
}
