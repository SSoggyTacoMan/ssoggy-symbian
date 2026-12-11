// One line above a list shown from an older copy (quality plan S5):
// "Can't reach relay: showing what was saved at 14:02". Empty text hides it.
import QtQuick 1.1
import com.nokia.symbian 1.1

Item {
    id: root
    property string text: ""
    width: parent ? parent.width : 360
    height: text !== "" ? label.paintedHeight + 2 * platformStyle.paddingSmall : 0
    visible: text !== ""

    Text {
        id: label
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: platformStyle.paddingLarge
        anchors.rightMargin: platformStyle.paddingLarge
        anchors.verticalCenter: parent.verticalCenter
        wrapMode: Text.WordWrap
        color: skin.saved
        font.family: platformStyle.fontFamilyRegular
        font.pixelSize: platformStyle.fontSizeSmall
        text: root.text
    }
}
