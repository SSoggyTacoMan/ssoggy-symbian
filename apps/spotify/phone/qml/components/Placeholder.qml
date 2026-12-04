// Loading spinner, error with "Try again", or an empty-list message.
import QtQuick 1.1
import com.nokia.symbian 1.1

Item {
    id: root
    property bool loading: false
    property string error: ""
    property string emptyText: ""
    property bool empty: false
    signal retry()

    width: parent ? parent.width : 360
    height: loading || error !== "" || (empty && emptyText !== "") ? Math.max(column.height + 48, 96) : 0
    visible: height > 0

    BusyIndicator {
        anchors.centerIn: parent
        width: 48
        height: 48
        running: root.loading
        visible: root.loading
    }

    Column {
        id: column
        anchors.centerIn: parent
        width: parent.width - 2 * platformStyle.paddingLarge
        spacing: platformStyle.paddingLarge
        visible: !root.loading

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            color: platformStyle.colorNormalMid
            font.family: platformStyle.fontFamilyRegular
            font.pixelSize: platformStyle.fontSizeMedium
            text: root.error !== "" ? root.error : root.emptyText
        }

        Button {
            anchors.horizontalCenter: parent.horizontalCenter
            visible: root.error !== ""
            text: "Try again"
            onClicked: root.retry()
        }
    }
}
