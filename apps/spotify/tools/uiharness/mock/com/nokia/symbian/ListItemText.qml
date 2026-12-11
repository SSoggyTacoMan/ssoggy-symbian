import QtQuick 2.15
Text {
    property string mode: "normal"
    property string role: "Title"
    property bool platformInverted: false
    color: role === "SubTitle" ? (platformInverted ? "#5A5A5A" : "#A0A0A0")
         : role === "Heading" ? (platformInverted ? "#1F5C99" : "#8FC1FF") : (platformInverted ? "#121212" : "white")
    font.pixelSize: role === "Title" ? 22 : (role === "Heading" ? 18 : 18)
    font.bold: role === "Heading"
    elide: Text.ElideRight
    verticalAlignment: Text.AlignVCenter
}
