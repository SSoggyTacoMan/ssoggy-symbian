import QtQuick 1.1
import com.nokia.symbian 1.1

// The small label at the right of an app row: Get / Update / Installed.
Rectangle {
    id: pill
    property string kind: "available"
    property alias text: label.text

    width: label.paintedWidth + 2 * platformStyle.paddingMedium
    height: label.paintedHeight + platformStyle.paddingSmall * 2
    radius: height / 2
    smooth: true
    color: kind === "update" ? "#2E7D5B"
         : kind === "available" ? "#1E6FD9"
         : kind === "error" ? "#B3261E"
         : Qt.rgba(1, 1, 1, 0.12)

    Text {
        id: label
        anchors.centerIn: parent
        color: pill.kind === "current" || pill.kind === "unknown" || pill.kind === "newer" ? platformStyle.colorNormalLight : "white"
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        font.bold: true
    }
}
