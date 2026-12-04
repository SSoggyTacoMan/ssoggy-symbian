import QtQuick 1.1
import com.nokia.symbian 1.1

// Thin status strip: "Reconnecting...", "Account not linked - tap to link", "Slow down - sending in 4 s".
Rectangle {
    id: root
    property alias text: label.text
    property string kind: "info"   // info | warn | error
    signal clicked

    width: parent ? parent.width : 360
    height: visible ? label.paintedHeight + 2 * platformStyle.paddingMedium : 0
    color: kind === "error" ? "#B3261E" : (kind === "warn" ? "#8A6D00" : "#2F4F5A")

    Text {
        id: label
        anchors {
            left: parent.left; right: parent.right
            verticalCenter: parent.verticalCenter
            leftMargin: platformStyle.paddingLarge; rightMargin: platformStyle.paddingLarge
        }
        color: "white"
        wrapMode: Text.WordWrap
        horizontalAlignment: Text.AlignHCenter
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
    }

    MouseArea {
        anchors.fill: parent
        onClicked: root.clicked()
    }
}
